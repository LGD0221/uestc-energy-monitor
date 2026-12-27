package com.uestc.energymonitor.core.monitor

import com.uestc.energymonitor.core.network.ExternalNotifier
import com.uestc.energymonitor.core.network.InMemoryCookieJar
import com.uestc.energymonitor.core.network.SessionExpiredException
import com.uestc.energymonitor.core.network.UestcAuth
import com.uestc.energymonitor.core.network.UestcEnergyApi
import com.uestc.energymonitor.data.model.EnergyQueryResult
import com.uestc.energymonitor.data.model.UserProfile
import com.uestc.energymonitor.data.model.UserSnapshot
import com.uestc.energymonitor.data.storage.AppStore
import com.uestc.energymonitor.data.storage.HistoryDb
import com.uestc.energymonitor.notify.NotificationHelper
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

data class CheckOutcome(
    val userId: String,
    val ok: Boolean,
    val balance: Double? = null,
    val kwh: Double? = null,
    val sessionExpired: Boolean = false,
    val error: String = "",
    val notifiedCount: Int = 0,
)

class MonitorCoordinator(
    private val store: AppStore,
    private val historyDb: HistoryDb,
    private val notifications: NotificationHelper,
    private val onWidgetRefresh: () -> Unit,
) {
    suspend fun checkAll(isManual: Boolean = false): List<CheckOutcome> = withContext(Dispatchers.IO) {
        val users = store.current.users.filter { it.enabled }
        if (users.isEmpty()) {
            store.appendLog("没有启用的寝室账号")
            return@withContext emptyList()
        }
        val results = users.map { checkUserInternal(it, isManual) }
        onWidgetRefresh()
        results
    }

    suspend fun checkUser(userId: String, isManual: Boolean = true): CheckOutcome =
        withContext(Dispatchers.IO) {
            val user = store.current.users.firstOrNull { it.id == userId }
                ?: return@withContext CheckOutcome(userId, ok = false, error = "找不到该寝室账号")
            val outcome = checkUserInternal(user, isManual)
            onWidgetRefresh()
            outcome
        }

    private fun queryWithSilentRenew(user: UserProfile): EnergyQueryResult {
        val savedCookies = store.current.cookies[user.id].orEmpty()
        if (savedCookies.isEmpty()) {
            throw SessionExpiredException("尚未登录，请点击「网页登录」")
        }
        val jar = InMemoryCookieJar(savedCookies)
        val client = UestcAuth.newHttpClient(jar)

        if (!UestcAuth.portalReady(jar)) {
            store.appendLog("[${user.name}] 缺少门户 Cookie，尝试纯 Cookie 静默续期…")
            if (!UestcAuth.refreshPortal(client, jar)) {
                store.saveCookies(user.id, emptyList())
                throw SessionExpiredException("登录会话已过期，请点击「网页登录」重新登录")
            }
            store.saveCookies(user.id, jar.snapshot())
            store.appendLog("[${user.name}] 静默续期成功")
        }

        return try {
            val res = UestcEnergyApi.query(client)
            store.saveCookies(user.id, jar.snapshot())
            res
        } catch (_: SessionExpiredException) {
            store.appendLog("[${user.name}] 门户会话失效，尝试纯 Cookie 静默续期…")
            if (!UestcAuth.refreshPortal(client, jar)) {
                store.saveCookies(user.id, emptyList())
                throw SessionExpiredException("登录会话已过期，请点击「网页登录」重新登录")
            }
            store.saveCookies(user.id, jar.snapshot())
            store.appendLog("[${user.name}] 静默续期成功，重新查询电费")
            try {
                val res = UestcEnergyApi.query(client)
                store.saveCookies(user.id, jar.snapshot())
                res
            } catch (retryExpired: SessionExpiredException) {
                store.saveCookies(user.id, emptyList())
                throw SessionExpiredException("登录会话已过期，请点击「网页登录」重新登录")
            }
        }
    }

    private fun dispatchExternal(user: UserProfile, title: String, body: String): Int {
        val channels = AlertPolicy.pickChannels(store.current.channels, user)
        var sent = 0
        for (ch in channels) {
            val res = ExternalNotifier.send(ch, title, body)
            val status = if (res.ok) "成功" else "失败(${res.detail})"
            store.appendLog("[${user.name}] 推送 ${ch.tag}(${ch.type.label})：$status")
            if (res.ok) sent++
        }
        return sent
    }

    private fun checkUserInternal(user: UserProfile, isManual: Boolean): CheckOutcome {
        val nowSec = System.currentTimeMillis() / 1000L
        val settings = store.current.settings
        val prevSnap = store.current.snapshots[user.id] ?: UserSnapshot()
        val threshold = AlertPolicy.effectiveThreshold(settings, user)
        val quiet = !isManual && AlertPolicy.isInQuietHours(settings, nowSec)

        val result = try {
            queryWithSilentRenew(user)
        } catch (exp: SessionExpiredException) {
            val err = exp.message ?: "登录已过期"
            store.updateSnapshot(user.id) {
                it.copy(sessionExpired = true, error = err, lastCheckAtSec = nowSec)
            }
            store.appendLog("[${user.name}] $err")
            var sent = 0
            val hadPriorSession = prevSnap.balance != null || prevSnap.lastCheckAtSec > 0L
            val cooling = AlertPolicy.isWithinCooldown(prevSnap.expiredAlertedAtSec, nowSec, settings.repeatNotifyHours)
            if (hadPriorSession && !cooling && !quiet) {
                val (title, body) = AlertPolicy.formatSessionExpired(user, err)
                if (notifications.sendSessionExpiredAlert(user.id, user.name, title, body)) sent++
                sent += dispatchExternal(user, title, body)
                if (sent > 0) {
                    store.updateSnapshot(user.id) { it.copy(expiredAlertedAtSec = nowSec) }
                }
            }
            return CheckOutcome(user.id, ok = false, sessionExpired = true, error = err, notifiedCount = sent)
        } catch (exc: Exception) {
            val err = exc.message ?: exc.javaClass.simpleName
            store.updateSnapshot(user.id) { it.copy(error = err, lastCheckAtSec = nowSec) }
            store.appendLog("[${user.name}] 查询失败：$err")
            return CheckOutcome(user.id, ok = false, error = err)
        }

        store.updateSnapshot(user.id) {
            it.copy(
                balance = result.balance,
                kwh = result.kwh,
                room = result.room,
                meter = result.meter,
                lastCheckAtSec = nowSec,
                sessionExpired = false,
                expiredAlertedAtSec = 0L,
                error = "",
            )
        }
        runCatching {
            historyDb.record(user.id, result.balance, result.kwh, result.room, result.meter, nowSec)
        }.onFailure { exc ->
            store.appendLog("[${user.name}] 写入历史失败：${exc.message}")
        }

        store.appendLog(
            "[${user.name}] 余额 ${AlertPolicy.fmtYuan(result.balance)} 元，" +
                "电量 ${AlertPolicy.fmtYuan(result.kwh)} 度（阈值 ${AlertPolicy.fmtYuan(threshold)} 元）"
        )

        if (result.balance >= threshold) {
            store.updateSnapshot(user.id) { it.copy(alertedAtSec = 0L) }
            return CheckOutcome(user.id, ok = true, balance = result.balance, kwh = result.kwh)
        }

        if (AlertPolicy.isWithinCooldown(prevSnap.alertedAtSec, nowSec, settings.repeatNotifyHours)) {
            store.appendLog("[${user.name}] 仍在告警冷却窗口内，本轮不重复通知")
            return CheckOutcome(user.id, ok = true, balance = result.balance, kwh = result.kwh)
        }
        if (quiet) {
            store.appendLog("[${user.name}] 当前处于夜间免打扰时段，暂缓推送告警")
            return CheckOutcome(user.id, ok = true, balance = result.balance, kwh = result.kwh)
        }

        val (title, body) = AlertPolicy.formatLowBalance(user, result, threshold)
        var sent = 0
        if (notifications.sendLowBalanceAlert(user.id, title, body)) sent++
        sent += dispatchExternal(user, title, body)
        if (sent > 0) {
            store.updateSnapshot(user.id) { it.copy(alertedAtSec = nowSec) }
        }
        return CheckOutcome(user.id, ok = true, balance = result.balance, kwh = result.kwh, notifiedCount = sent)
    }
}
