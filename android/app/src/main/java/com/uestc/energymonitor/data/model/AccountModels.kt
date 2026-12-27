package com.uestc.energymonitor.data.model

import java.util.UUID

enum class ChannelType(val wireValue: String, val label: String) {
    SERVERCHAN("serverchan", "Server酱"),
    PUSHPLUS("pushplus", "PushPlus 推送加"),
    WECOM("wecom", "企业微信机器人"),
    WEBHOOK("webhook", "通用 Webhook");

    companion object {
        fun fromWire(value: String?): ChannelType =
            entries.firstOrNull { it.wireValue.equals(value?.trim(), ignoreCase = true) }
                ?: PUSHPLUS
    }
}

data class UserProfile(
    val id: String = "u_" + UUID.randomUUID().toString().replace("-", "").take(10),
    val name: String,
    val studentId: String = "",
    val enabled: Boolean = true,
    val thresholdYuan: Double? = null,
    val channelTags: List<String> = emptyList(),
)

data class UserSnapshot(
    val balance: Double? = null,
    val kwh: Double? = null,
    val room: String? = null,
    val meter: String? = null,
    val lastCheckAtSec: Long = 0L,
    val alertedAtSec: Long = 0L,
    val sessionExpired: Boolean = false,
    val expiredAlertedAtSec: Long = 0L,
    val error: String = "",
)

data class NotifyChannel(
    val id: String = "ch_" + UUID.randomUUID().toString().replace("-", "").take(8),
    val tag: String,
    val type: ChannelType,
    val enabled: Boolean = true,
    val sendKey: String = "",
    val token: String = "",
    val topic: String = "",
    val webhookUrl: String = "",
    val method: String = "POST",
    val headersJson: String = "",
    val bodyTemplate: String = "",
)

data class AppSettings(
    val monitorEnabled: Boolean = true,
    val intervalMinutes: Long = 60L,
    val thresholdYuan: Double = 20.0,
    val repeatNotifyHours: Double = 12.0,
    val quietHoursEnabled: Boolean = true,
    val quietStartMinutes: Int = 23 * 60 + 30,
    val quietEndMinutes: Int = 7 * 60 + 30,
    val activeUserId: String = "",
    val widgetUserId: String = "",
    val wallpaperPreset: String = "forest",
    val customWallpaperPath: String = "",
)

data class LogEntry(
    val tsSec: Long,
    val message: String,
)
