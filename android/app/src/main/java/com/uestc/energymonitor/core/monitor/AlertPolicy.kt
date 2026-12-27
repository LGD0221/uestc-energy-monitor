package com.uestc.energymonitor.core.monitor

import com.uestc.energymonitor.data.model.AppSettings
import com.uestc.energymonitor.data.model.EnergyQueryResult
import com.uestc.energymonitor.data.model.NotifyChannel
import com.uestc.energymonitor.data.model.UserProfile
import java.time.Instant
import java.time.ZoneId
import java.util.Locale

object AlertPolicy {
    fun fmtYuan(value: Double?): String =
        if (value == null) "-" else String.format(Locale.US, "%.2f", value)

    fun effectiveThreshold(settings: AppSettings, user: UserProfile): Double =
        user.thresholdYuan ?: settings.thresholdYuan

    fun isInQuietHours(
        settings: AppSettings,
        nowSec: Long,
        zoneId: ZoneId = ZoneId.systemDefault(),
    ): Boolean {
        if (!settings.quietHoursEnabled) return false
        val start = settings.quietStartMinutes.coerceIn(0, 1439)
        val end = settings.quietEndMinutes.coerceIn(0, 1439)
        if (start == end) return false
        val zdt = Instant.ofEpochSecond(nowSec).atZone(zoneId)
        val currentMin = zdt.hour * 60 + zdt.minute
        return if (start < end) {
            currentMin in start until end
        } else {
            currentMin >= start || currentMin < end
        }
    }

    fun isWithinCooldown(lastAlertedAtSec: Long, nowSec: Long, repeatNotifyHours: Double): Boolean {
        if (lastAlertedAtSec <= 0L || repeatNotifyHours <= 0.0) return false
        val windowSec = (repeatNotifyHours * 3600.0).toLong()
        return (nowSec - lastAlertedAtSec) < windowSec
    }

    fun pickChannels(channels: List<NotifyChannel>, user: UserProfile): List<NotifyChannel> {
        val enabled = channels.filter { it.enabled }
        val tags = user.channelTags.map { it.trim() }.filter { it.isNotEmpty() }.toSet()
        if (tags.isEmpty()) return enabled
        return enabled.filter { it.tag.trim() in tags }
    }

    fun formatLowBalance(
        user: UserProfile,
        result: EnergyQueryResult,
        threshold: Double,
    ): Pair<String, String> {
        val title = "${user.name} 电费不足：剩余 ${fmtYuan(result.balance)} 元"
        val kwhText = result.kwh?.let { "${fmtYuan(it)} 度" } ?: "未知"
        val body = listOf(
            "房间：${result.room ?: "-"}（电表 ${result.meter ?: "-"}）",
            "剩余金额：${fmtYuan(result.balance)} 元",
            "剩余电量：$kwhText",
            "告警阈值：${fmtYuan(threshold)} 元",
            "请尽快充值，欠费会自动断电。",
        ).joinToString("\n")
        return title to body
    }

    fun formatSessionExpired(user: UserProfile, reason: String): Pair<String, String> {
        val title = "${user.name} 登录已过期，请重新登录"
        val acct = if (user.studentId.isNotBlank()) "${user.name}（${user.studentId}）" else user.name
        val body = listOf(
            "账号：$acct",
            "原因：$reason",
            "当前电费监控已暂停获取该寝室余额，点击打开内置登录页重新认证即可恢复。",
        ).joinToString("\n")
        return title to body
    }

    fun formatMinutesOfDay(minutes: Int): String {
        val safe = minutes.coerceIn(0, 1439)
        return String.format(Locale.US, "%02d:%02d", safe / 60, safe % 60)
    }
}
