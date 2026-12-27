package com.uestc.energymonitor.ui

import android.app.Application
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.uestc.energymonitor.EnergyApplication
import com.uestc.energymonitor.core.monitor.AlertPolicy
import com.uestc.energymonitor.core.network.ExternalNotifier
import com.uestc.energymonitor.data.model.AppSettings
import com.uestc.energymonitor.data.model.HistoryAnalysis
import com.uestc.energymonitor.data.model.HistoryRange
import com.uestc.energymonitor.data.model.NotifyChannel
import com.uestc.energymonitor.data.model.UserProfile
import com.uestc.energymonitor.data.storage.AppData
import com.uestc.energymonitor.data.storage.HistoryAnalyzer
import com.uestc.energymonitor.widget.EnergyWidgetProvider
import com.uestc.energymonitor.worker.MonitorScheduler
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val app = application as EnergyApplication
    private val store = app.store
    private val historyDb = app.historyDb
    private val coordinator = app.coordinator

    val appData: StateFlow<AppData> = store.state

    private val _selectedRange = MutableStateFlow(HistoryRange.DAY_7)
    val selectedRange: StateFlow<HistoryRange> = _selectedRange.asStateFlow()

    private val _showKwh = MutableStateFlow(false)
    val showKwh: StateFlow<Boolean> = _showKwh.asStateFlow()

    private val _busyUserIds = MutableStateFlow<Set<String>>(emptySet())
    val busyUserIds: StateFlow<Set<String>> = _busyUserIds.asStateFlow()

    private val _messages = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val messages: SharedFlow<String> = _messages.asSharedFlow()

    val analysis: StateFlow<HistoryAnalysis?> = combine(appData, _selectedRange) { data, range ->
        val user = data.users.firstOrNull { it.id == data.settings.activeUserId }
            ?: data.users.firstOrNull()
            ?: return@combine null
        val points = historyDb.queryAll(user.id)
        val threshold = AlertPolicy.effectiveThreshold(data.settings, user)
        HistoryAnalyzer.analyze(user.id, points, threshold, range)
    }.flowOn(Dispatchers.IO).stateIn(viewModelScope, SharingStarted.Eagerly, null)

    fun selectUser(userId: String) {
        store.updateSettings { it.copy(activeUserId = userId) }
    }

    fun setRange(range: HistoryRange) {
        _selectedRange.value = range
    }

    fun setShowKwh(showKwh: Boolean) {
        _showKwh.value = showKwh
    }

    fun refreshUser(userId: String) {
        if (userId in _busyUserIds.value) return
        viewModelScope.launch {
            _busyUserIds.value = _busyUserIds.value + userId
            try {
                val res = coordinator.checkUser(userId, isManual = true)
                if (res.ok) {
                    _messages.tryEmit("查询成功：当前余额 ${AlertPolicy.fmtYuan(res.balance)} 元")
                } else {
                    _messages.tryEmit(res.error.ifBlank { "查询失败" })
                }
            } finally {
                _busyUserIds.value = _busyUserIds.value - userId
            }
        }
    }

    fun refreshAll() {
        val ids = store.current.users.filter { it.enabled }.map { it.id }
        if (ids.isEmpty()) return
        viewModelScope.launch {
            _busyUserIds.value = _busyUserIds.value + ids
            try {
                val list = coordinator.checkAll(isManual = true)
                val okCount = list.count { it.ok }
                _messages.tryEmit("全部刷新完成：$okCount/${list.size} 成功")
            } finally {
                _busyUserIds.value = _busyUserIds.value - ids.toSet()
            }
        }
    }

    fun saveUser(user: UserProfile) {
        store.upsertUser(user)
        EnergyWidgetProvider.refreshAll(app)
        _messages.tryEmit("已保存寝室：${user.name}")
    }

    fun deleteUser(userId: String) {
        if (store.current.users.size <= 1) {
            _messages.tryEmit("至少保留一个寝室账号")
            return
        }
        viewModelScope.launch(Dispatchers.IO) {
            historyDb.deleteForUser(userId)
            store.deleteUser(userId)
            EnergyWidgetProvider.refreshAll(app)
            _messages.tryEmit("已删除寝室账号及历史数据")
        }
    }

    fun saveChannel(channel: NotifyChannel) {
        store.upsertChannel(channel)
        _messages.tryEmit("已保存推送渠道：${channel.tag}")
    }

    fun deleteChannel(channelId: String) {
        store.deleteChannel(channelId)
        _messages.tryEmit("已删除推送渠道")
    }

    fun testChannel(channel: NotifyChannel) {
        viewModelScope.launch(Dispatchers.IO) {
            val res = ExternalNotifier.send(
                channel,
                "成电电费监控 · 测试推送",
                "如果你收到这条消息，说明渠道「${channel.tag}」(${channel.type.label}) 配置正常。",
            )
            store.appendLog("测试推送 ${channel.tag}：${if (res.ok) "成功" else "失败 ${res.detail}"}")
            _messages.tryEmit(if (res.ok) "推送成功：${channel.tag}" else "推送失败：${res.detail}")
        }
    }

    fun sendLocalTestNotification() {
        val ok = app.notifications.sendLowBalanceAlert(
            userId = "test",
            title = "成电电费监控 · 本地通知正常",
            body = "当寝室电费低于阈值或登录过期时，将通过系统通知及时提醒你。",
        )
        _messages.tryEmit(if (ok) "已发送测试通知" else "请先授予系统通知权限")
    }

    fun updateSettings(transform: (AppSettings) -> AppSettings) {
        store.updateSettings(transform)
        val current = store.current.settings
        MonitorScheduler.syncSchedule(app, current)
        EnergyWidgetProvider.refreshAll(app)
    }

    fun selectWallpaper(preset: String) {
        updateSettings { it.copy(wallpaperPreset = preset) }
    }

    fun cycleWallpaper() {
        val presets = listOf("forest", "mountain", "dusk")
        val cur = store.current.settings.wallpaperPreset
        val next = presets[(presets.indexOf(cur) + 1) % presets.size]
        selectWallpaper(next)
        val label = when (next) {
            "mountain" -> "远山青岚"
            "dusk" -> "暮色微光"
            else -> "雾林晨光"
        }
        _messages.tryEmit("已切换氛围壁纸：$label")
    }

    fun importCustomWallpaper(uri: Uri) {
        viewModelScope.launch(Dispatchers.IO) {
            val ok = runCatching {
                val resolver = app.contentResolver
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
                val maxSide = maxOf(bounds.outWidth, bounds.outHeight).coerceAtLeast(1)
                var sample = 1
                while (maxSide / sample > 1600) sample *= 2
                val opts = BitmapFactory.Options().apply { inSampleSize = sample }
                val bmp = resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, opts) }
                    ?: return@runCatching false
                val outFile = File(app.filesDir, "custom_wallpaper.jpg")
                outFile.outputStream().use { bmp.compress(Bitmap.CompressFormat.JPEG, 85, it) }
                bmp.recycle()
                updateSettings {
                    it.copy(
                        wallpaperPreset = "custom",
                        customWallpaperPath = outFile.absolutePath,
                    )
                }
                true
            }.getOrDefault(false)
            _messages.tryEmit(if (ok) "已应用相册自定义背景" else "读取所选图片失败")
        }
    }

    suspend fun buildCsvExportFile(): File? = withContext(Dispatchers.IO) {
        val data = store.current
        val user = data.users.firstOrNull { it.id == data.settings.activeUserId }
            ?: data.users.firstOrNull()
            ?: return@withContext null
        val points = historyDb.queryAll(user.id)
        if (points.isEmpty()) {
            _messages.tryEmit("暂无可导出的历史数据")
            return@withContext null
        }
        val csv = HistoryAnalyzer.exportCsv(user.name, points)
        val dir = File(app.cacheDir, "exports").apply { mkdirs() }
        val safeName = user.name.replace(Regex("[^\\w\\u4e00-\\u9fa5-]"), "_").ifBlank { "energy" }
        val outFile = File(dir, "uestc_energy_${safeName}.csv")
        outFile.writeText(csv, Charsets.UTF_8)
        outFile
    }
}
