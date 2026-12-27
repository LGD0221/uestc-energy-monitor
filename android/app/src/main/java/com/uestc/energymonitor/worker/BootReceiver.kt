package com.uestc.energymonitor.worker

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.uestc.energymonitor.EnergyApplication
import com.uestc.energymonitor.widget.EnergyWidgetProvider

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val action = intent?.action ?: return
        if (action == Intent.ACTION_BOOT_COMPLETED || action == Intent.ACTION_MY_PACKAGE_REPLACED) {
            val app = context.applicationContext as? EnergyApplication ?: return
            MonitorScheduler.syncSchedule(context, app.store.current.settings)
            EnergyWidgetProvider.refreshAll(context)
        }
    }
}
