package com.uestc.energymonitor.data.storage

import com.uestc.energymonitor.core.network.CookieCodec
import com.uestc.energymonitor.core.network.StoredCookie
import com.uestc.energymonitor.data.model.AppSettings
import com.uestc.energymonitor.data.model.ChannelType
import com.uestc.energymonitor.data.model.LogEntry
import com.uestc.energymonitor.data.model.NotifyChannel
import com.uestc.energymonitor.data.model.UserProfile
import com.uestc.energymonitor.data.model.UserSnapshot
import org.json.JSONArray
import org.json.JSONObject

data class AppData(
    val settings: AppSettings = AppSettings(),
    val users: List<UserProfile> = emptyList(),
    val snapshots: Map<String, UserSnapshot> = emptyMap(),
    val channels: List<NotifyChannel> = emptyList(),
    val cookies: Map<String, List<StoredCookie>> = emptyMap(),
    val logs: List<LogEntry> = emptyList(),
)

object AppStoreCodec {
    fun encode(data: AppData, encrypt: (String) -> String): String {
        val root = JSONObject()
        root.put("settings", JSONObject().apply {
            put("monitorEnabled", data.settings.monitorEnabled)
            put("intervalMinutes", data.settings.intervalMinutes)
            put("thresholdYuan", data.settings.thresholdYuan)
            put("repeatNotifyHours", data.settings.repeatNotifyHours)
            put("quietHoursEnabled", data.settings.quietHoursEnabled)
            put("quietStartMinutes", data.settings.quietStartMinutes)
            put("quietEndMinutes", data.settings.quietEndMinutes)
            put("activeUserId", data.settings.activeUserId)
            put("widgetUserId", data.settings.widgetUserId)
            put("wallpaperPreset", data.settings.wallpaperPreset)
            put("customWallpaperPath", data.settings.customWallpaperPath)
        })

        root.put("users", JSONArray().apply {
            data.users.forEach { u ->
                put(JSONObject().apply {
                    put("id", u.id)
                    put("name", u.name)
                    put("studentId", u.studentId)
                    put("enabled", u.enabled)
                    if (u.thresholdYuan != null) put("thresholdYuan", u.thresholdYuan)
                    put("channelTags", JSONArray(u.channelTags))
                })
            }
        })

        root.put("snapshots", JSONObject().apply {
            data.snapshots.forEach { (uid, s) ->
                put(uid, JSONObject().apply {
                    if (s.balance != null) put("balance", s.balance)
                    if (s.kwh != null) put("kwh", s.kwh)
                    if (s.room != null) put("room", s.room)
                    if (s.meter != null) put("meter", s.meter)
                    put("lastCheckAtSec", s.lastCheckAtSec)
                    put("alertedAtSec", s.alertedAtSec)
                    put("sessionExpired", s.sessionExpired)
                    put("expiredAlertedAtSec", s.expiredAlertedAtSec)
                    put("error", s.error)
                })
            }
        })

        root.put("channels", JSONArray().apply {
            data.channels.forEach { c ->
                put(JSONObject().apply {
                    put("id", c.id)
                    put("tag", c.tag)
                    put("type", c.type.wireValue)
                    put("enabled", c.enabled)
                    put("sendKey", encrypt(c.sendKey))
                    put("token", encrypt(c.token))
                    put("topic", c.topic)
                    put("webhookUrl", encrypt(c.webhookUrl))
                    put("method", c.method)
                    put("headersJson", encrypt(c.headersJson))
                    put("bodyTemplate", c.bodyTemplate)
                })
            }
        })

        root.put("cookies", JSONObject().apply {
            data.cookies.forEach { (uid, list) ->
                if (list.isNotEmpty()) put(uid, encrypt(CookieCodec.encode(list)))
            }
        })

        root.put("logs", JSONArray().apply {
            data.logs.take(120).forEach { entry ->
                put(JSONObject().apply {
                    put("tsSec", entry.tsSec)
                    put("message", entry.message)
                })
            }
        })
        return root.toString()
    }

    fun decode(raw: String, decrypt: (String) -> String): AppData {
        if (raw.isBlank()) return AppData()
        val root = runCatching { JSONObject(raw) }.getOrNull() ?: return AppData()

        val sObj = root.optJSONObject("settings")
        val settings = if (sObj != null) {
            AppSettings(
                monitorEnabled = sObj.optBoolean("monitorEnabled", true),
                intervalMinutes = sObj.optLong("intervalMinutes", 60L).coerceAtLeast(15L),
                thresholdYuan = sObj.optDouble("thresholdYuan", 20.0),
                repeatNotifyHours = sObj.optDouble("repeatNotifyHours", 12.0).coerceAtLeast(0.0),
                quietHoursEnabled = sObj.optBoolean("quietHoursEnabled", true),
                quietStartMinutes = sObj.optInt("quietStartMinutes", 23 * 60 + 30),
                quietEndMinutes = sObj.optInt("quietEndMinutes", 7 * 60 + 30),
                activeUserId = sObj.optString("activeUserId", ""),
                widgetUserId = sObj.optString("widgetUserId", ""),
                wallpaperPreset = sObj.optString("wallpaperPreset", "forest").ifBlank { "forest" },
                customWallpaperPath = sObj.optString("customWallpaperPath", ""),
            )
        } else AppSettings()

        val usersArr = root.optJSONArray("users") ?: JSONArray()
        val users = (0 until usersArr.length()).mapNotNull { i ->
            val u = usersArr.optJSONObject(i) ?: return@mapNotNull null
            val id = u.optString("id").trim()
            val name = u.optString("name").trim()
            if (id.isEmpty() || name.isEmpty()) return@mapNotNull null
            val tagsArr = u.optJSONArray("channelTags") ?: JSONArray()
            val tags = (0 until tagsArr.length()).mapNotNull { t ->
                tagsArr.optString(t).trim().takeIf { it.isNotEmpty() }
            }
            UserProfile(
                id = id,
                name = name,
                studentId = u.optString("studentId", ""),
                enabled = u.optBoolean("enabled", true),
                thresholdYuan = if (u.has("thresholdYuan") && !u.isNull("thresholdYuan")) u.optDouble("thresholdYuan") else null,
                channelTags = tags,
            )
        }

        val snapObj = root.optJSONObject("snapshots") ?: JSONObject()
        val snapshots = LinkedHashMap<String, UserSnapshot>()
        snapObj.keys().forEach { uid ->
            val o = snapObj.optJSONObject(uid) ?: return@forEach
            snapshots[uid] = UserSnapshot(
                balance = if (o.has("balance") && !o.isNull("balance")) o.optDouble("balance") else null,
                kwh = if (o.has("kwh") && !o.isNull("kwh")) o.optDouble("kwh") else null,
                room = o.optString("room", "").ifBlank { null },
                meter = o.optString("meter", "").ifBlank { null },
                lastCheckAtSec = o.optLong("lastCheckAtSec", 0L),
                alertedAtSec = o.optLong("alertedAtSec", 0L),
                sessionExpired = o.optBoolean("sessionExpired", false),
                expiredAlertedAtSec = o.optLong("expiredAlertedAtSec", 0L),
                error = o.optString("error", ""),
            )
        }

        val chArr = root.optJSONArray("channels") ?: JSONArray()
        val channels = (0 until chArr.length()).mapNotNull { i ->
            val c = chArr.optJSONObject(i) ?: return@mapNotNull null
            val id = c.optString("id").trim()
            val tag = c.optString("tag").trim()
            if (id.isEmpty() || tag.isEmpty()) return@mapNotNull null
            NotifyChannel(
                id = id,
                tag = tag,
                type = ChannelType.fromWire(c.optString("type")),
                enabled = c.optBoolean("enabled", true),
                sendKey = decrypt(c.optString("sendKey", "")),
                token = decrypt(c.optString("token", "")),
                topic = c.optString("topic", ""),
                webhookUrl = decrypt(c.optString("webhookUrl", "")),
                method = c.optString("method", "POST"),
                headersJson = decrypt(c.optString("headersJson", "")),
                bodyTemplate = c.optString("bodyTemplate", ""),
            )
        }

        val ckObj = root.optJSONObject("cookies") ?: JSONObject()
        val cookies = LinkedHashMap<String, List<StoredCookie>>()
        ckObj.keys().forEach { uid ->
            val dec = decrypt(ckObj.optString(uid, ""))
            val list = CookieCodec.decode(dec)
            if (list.isNotEmpty()) cookies[uid] = list
        }

        val logsArr = root.optJSONArray("logs") ?: JSONArray()
        val logs = (0 until logsArr.length()).mapNotNull { i ->
            val l = logsArr.optJSONObject(i) ?: return@mapNotNull null
            LogEntry(l.optLong("tsSec", 0L), l.optString("message", ""))
        }

        return AppData(settings, users, snapshots, channels, cookies, logs)
    }
}
