package com.uestc.energymonitor.data.storage

import android.content.Context
import com.uestc.energymonitor.core.network.StoredCookie
import com.uestc.energymonitor.data.crypto.SecretCipher
import com.uestc.energymonitor.data.model.AppSettings
import com.uestc.energymonitor.data.model.LogEntry
import com.uestc.energymonitor.data.model.NotifyChannel
import com.uestc.energymonitor.data.model.UserProfile
import com.uestc.energymonitor.data.model.UserSnapshot
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.io.File

class AppStore(context: Context) {
    private val file = File(context.filesDir, "energy_store_v1.json")
    private val lock = Any()
    private val _state = MutableStateFlow(loadInitial())
    val state: StateFlow<AppData> = _state.asStateFlow()

    val current: AppData get() = _state.value

    private fun loadInitial(): AppData {
        val loaded = if (file.exists()) {
            runCatching { AppStoreCodec.decode(file.readText(Charsets.UTF_8), SecretCipher::decrypt) }
                .getOrDefault(AppData())
        } else AppData()
        if (loaded.users.isEmpty()) {
            val defaultUser = UserProfile(name = "我的寝室")
            val seeded = loaded.copy(
                users = listOf(defaultUser),
                settings = loaded.settings.copy(
                    activeUserId = defaultUser.id,
                    widgetUserId = defaultUser.id,
                ),
            )
            persistLocked(seeded)
            return seeded
        }
        val activeId = loaded.settings.activeUserId.takeIf { id -> loaded.users.any { it.id == id } }
            ?: loaded.users.first().id
        val widgetId = loaded.settings.widgetUserId.takeIf { id -> loaded.users.any { it.id == id } }
            ?: activeId
        return if (activeId != loaded.settings.activeUserId || widgetId != loaded.settings.widgetUserId) {
            loaded.copy(settings = loaded.settings.copy(activeUserId = activeId, widgetUserId = widgetId))
        } else loaded
    }

    private fun persistLocked(data: AppData) {
        val tmp = File(file.parentFile, "${file.name}.tmp")
        tmp.writeText(AppStoreCodec.encode(data, SecretCipher::encrypt), Charsets.UTF_8)
        if (!tmp.renameTo(file)) {
            file.writeText(tmp.readText(Charsets.UTF_8), Charsets.UTF_8)
            tmp.delete()
        }
    }

    fun update(transform: (AppData) -> AppData): AppData {
        synchronized(lock) {
            val next = transform(_state.value)
            persistLocked(next)
            _state.value = next
            return next
        }
    }

    fun updateSettings(transform: (AppSettings) -> AppSettings) {
        update { it.copy(settings = transform(it.settings)) }
    }

    fun upsertUser(user: UserProfile) {
        update { data ->
            val exists = data.users.any { it.id == user.id }
            val nextUsers = if (exists) data.users.map { if (it.id == user.id) user else it }
            else data.users + user
            val activeId = data.settings.activeUserId.ifBlank { user.id }
            val widgetId = data.settings.widgetUserId.ifBlank { activeId }
            data.copy(
                users = nextUsers,
                settings = data.settings.copy(activeUserId = activeId, widgetUserId = widgetId),
            )
        }
    }

    fun deleteUser(userId: String) {
        update { data ->
            val nextUsers = data.users.filterNot { it.id == userId }
            val nextSnaps = data.snapshots - userId
            val nextCookies = data.cookies - userId
            val nextActive = data.settings.activeUserId.takeIf { id -> nextUsers.any { it.id == id } }
                ?: nextUsers.firstOrNull()?.id.orEmpty()
            val nextWidget = data.settings.widgetUserId.takeIf { id -> nextUsers.any { it.id == id } }
                ?: nextActive
            data.copy(
                users = nextUsers,
                snapshots = nextSnaps,
                cookies = nextCookies,
                settings = data.settings.copy(activeUserId = nextActive, widgetUserId = nextWidget),
            )
        }
    }

    fun saveCookies(userId: String, cookies: List<StoredCookie>) {
        update { data ->
            val nextCookies = if (cookies.isEmpty()) data.cookies - userId else data.cookies + (userId to cookies)
            val snap = (data.snapshots[userId] ?: UserSnapshot()).copy(
                sessionExpired = false,
                expiredAlertedAtSec = 0L,
                error = "",
            )
            data.copy(cookies = nextCookies, snapshots = data.snapshots + (userId to snap))
        }
    }

    fun updateSnapshot(userId: String, transform: (UserSnapshot) -> UserSnapshot) {
        update { data ->
            val prev = data.snapshots[userId] ?: UserSnapshot()
            data.copy(snapshots = data.snapshots + (userId to transform(prev)))
        }
    }

    fun upsertChannel(channel: NotifyChannel) {
        update { data ->
            val exists = data.channels.any { it.id == channel.id }
            val next = if (exists) data.channels.map { if (it.id == channel.id) channel else it }
            else data.channels + channel
            data.copy(channels = next)
        }
    }

    fun deleteChannel(channelId: String) {
        update { data -> data.copy(channels = data.channels.filterNot { it.id == channelId }) }
    }

    fun appendLog(message: String, tsSec: Long = System.currentTimeMillis() / 1000L) {
        update { data ->
            val nextLogs = (listOf(LogEntry(tsSec, message)) + data.logs).take(120)
            data.copy(logs = nextLogs)
        }
    }
}
