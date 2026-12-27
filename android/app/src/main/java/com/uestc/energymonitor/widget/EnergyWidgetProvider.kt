package com.uestc.energymonitor.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.widget.RemoteViews
import com.uestc.energymonitor.EnergyApplication
import com.uestc.energymonitor.R
import com.uestc.energymonitor.core.monitor.AlertPolicy
import com.uestc.energymonitor.data.model.HistoryRange
import com.uestc.energymonitor.data.storage.HistoryAnalyzer
import com.uestc.energymonitor.ui.MainActivity
import com.uestc.energymonitor.worker.MonitorScheduler
import java.util.Locale

class EnergyWidgetProvider : AppWidgetProvider() {

    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray,
    ) {
        for (id in appWidgetIds) {
            updateSingleWidget(context, appWidgetManager, id, refreshing = false)
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        super.onReceive(context, intent)
        if (intent.action == ACTION_REFRESH) {
            val mgr = AppWidgetManager.getInstance(context)
            val ids = mgr.getAppWidgetIds(ComponentName(context, EnergyWidgetProvider::class.java))
            for (id in ids) {
                updateSingleWidget(context, mgr, id, refreshing = true)
            }
            val app = context.applicationContext as? EnergyApplication
            val targetId = app?.store?.current?.settings?.widgetUserId?.takeIf { it.isNotBlank() }
            MonitorScheduler.enqueueImmediateCheck(context, targetId)
        }
    }

    companion object {
        const val ACTION_REFRESH = "com.uestc.energymonitor.ACTION_WIDGET_REFRESH"

        fun refreshAll(context: Context) {
            val mgr = AppWidgetManager.getInstance(context)
            val ids = mgr.getAppWidgetIds(ComponentName(context, EnergyWidgetProvider::class.java))
            if (ids.isEmpty()) return
            for (id in ids) {
                updateSingleWidget(context, mgr, id, refreshing = false)
            }
        }

        private fun updateSingleWidget(
            context: Context,
            mgr: AppWidgetManager,
            widgetId: Int,
            refreshing: Boolean,
        ) {
            val views = RemoteViews(context.packageName, R.layout.widget_energy)
            val app = context.applicationContext as? EnergyApplication
            val data = app?.store?.current
            val user = data?.users?.firstOrNull { it.id == data.settings.widgetUserId }
                ?: data?.users?.firstOrNull { it.id == data.settings.activeUserId }
                ?: data?.users?.firstOrNull()
            val snap = if (data != null && user != null) data.snapshots[user.id] else null
            val threshold = if (data != null && user != null) {
                AlertPolicy.effectiveThreshold(data.settings, user)
            } else 20.0

            val balance = snap?.balance
            val isLow = balance != null && balance < threshold
            val bgRes = when {
                isLow -> R.drawable.widget_card_low
                data?.settings?.wallpaperPreset == "mountain" -> R.drawable.widget_card_mountain
                data?.settings?.wallpaperPreset == "dusk" -> R.drawable.widget_card_dusk
                else -> R.drawable.widget_card_forest
            }
            views.setImageViewResource(R.id.widget_bg_image, bgRes)

            views.setTextViewText(R.id.widget_refresh_btn, if (refreshing) "…" else "↻")
            views.setTextViewText(
                R.id.widget_balance,
                if (balance != null) "${AlertPolicy.fmtYuan(balance)} 元" else "-- 元",
            )
            views.setTextColor(
                R.id.widget_balance,
                if (isLow) Color.parseColor("#FFD4CC") else Color.WHITE,
            )

            val estDays = if (app != null && user != null) {
                runCatching {
                    val points = app.historyDb.queryAll(user.id)
                    HistoryAnalyzer.analyze(user.id, points, threshold, HistoryRange.DAY_7)
                        .summary.estimatedDaysLeft
                }.getOrNull()
            } else null

            val daysText = when {
                snap?.sessionExpired == true -> "登录已过期"
                estDays != null -> "预计可用 ${String.format(Locale.US, "%.1f", estDays)} 天"
                balance != null -> "预计 -- 天（积累数据中）"
                else -> "点击登录查询"
            }
            views.setTextViewText(R.id.widget_days, daysText)

            val openIntent = Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
            }
            val openPi = PendingIntent.getActivity(
                context,
                0,
                openIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            views.setOnClickPendingIntent(R.id.widget_root, openPi)

            val refreshIntent = Intent(context, EnergyWidgetProvider::class.java).apply {
                action = ACTION_REFRESH
            }
            val refreshPi = PendingIntent.getBroadcast(
                context,
                1,
                refreshIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            views.setOnClickPendingIntent(R.id.widget_refresh_btn, refreshPi)
            mgr.updateAppWidget(widgetId, views)
        }
    }
}
