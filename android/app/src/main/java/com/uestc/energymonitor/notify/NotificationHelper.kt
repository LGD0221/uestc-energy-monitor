package com.uestc.energymonitor.notify

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.uestc.energymonitor.R
import com.uestc.energymonitor.ui.LoginWebViewActivity
import com.uestc.energymonitor.ui.MainActivity

class NotificationHelper(private val context: Context) {
    fun ensureChannels() {
        val mgr = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val lowChannel = NotificationChannel(
            CHANNEL_LOW_BALANCE,
            "低余额电费告警",
            NotificationManager.IMPORTANCE_HIGH,
        ).apply {
            description = "寝室电费低于设定阈值时发送高优先级告警通知"
        }
        val expiredChannel = NotificationChannel(
            CHANNEL_SESSION_EXPIRED,
            "登录过期提醒",
            NotificationManager.IMPORTANCE_DEFAULT,
        ).apply {
            description = "统一身份认证会话彻底过期时提醒重新登录"
        }
        mgr.createNotificationChannel(lowChannel)
        mgr.createNotificationChannel(expiredChannel)
    }

    fun hasPermission(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return true
        return ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.POST_NOTIFICATIONS,
        ) == PackageManager.PERMISSION_GRANTED
    }

    fun sendLowBalanceAlert(userId: String, title: String, body: String): Boolean {
        if (!hasPermission()) return false
        ensureChannels()
        val intent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(EXTRA_USER_ID, userId)
        }
        val pi = PendingIntent.getActivity(
            context,
            ("low_$userId").hashCode(),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notif = NotificationCompat.Builder(context, CHANNEL_LOW_BALANCE)
            .setSmallIcon(R.drawable.ic_stat_bolt)
            .setContentTitle(title)
            .setContentText(body.lineSequence().firstOrNull().orEmpty())
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(pi)
            .build()
        NotificationManagerCompat.from(context).notify(("low_$userId").hashCode(), notif)
        return true
    }

    fun sendSessionExpiredAlert(userId: String, userName: String, title: String, body: String): Boolean {
        if (!hasPermission()) return false
        ensureChannels()
        val intent = Intent(context, LoginWebViewActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(LoginWebViewActivity.EXTRA_USER_ID, userId)
            putExtra(LoginWebViewActivity.EXTRA_USER_NAME, userName)
        }
        val pi = PendingIntent.getActivity(
            context,
            ("exp_$userId").hashCode(),
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notif = NotificationCompat.Builder(context, CHANNEL_SESSION_EXPIRED)
            .setSmallIcon(R.drawable.ic_stat_bolt)
            .setContentTitle(title)
            .setContentText("点击立即重新登录以恢复电费监测")
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .setAutoCancel(true)
            .setContentIntent(pi)
            .build()
        NotificationManagerCompat.from(context).notify(("exp_$userId").hashCode(), notif)
        return true
    }

    companion object {
        const val CHANNEL_LOW_BALANCE = "low_balance_alert"
        const val CHANNEL_SESSION_EXPIRED = "session_expired_alert"
        const val EXTRA_USER_ID = "extra_user_id"
    }
}
