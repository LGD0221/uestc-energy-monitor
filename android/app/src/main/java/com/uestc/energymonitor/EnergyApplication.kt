package com.uestc.energymonitor

import android.app.Application
import com.uestc.energymonitor.core.monitor.MonitorCoordinator
import com.uestc.energymonitor.data.storage.AppStore
import com.uestc.energymonitor.data.storage.HistoryDb
import com.uestc.energymonitor.notify.NotificationHelper
import com.uestc.energymonitor.widget.EnergyWidgetProvider
import com.uestc.energymonitor.worker.MonitorScheduler

class EnergyApplication : Application() {
    lateinit var store: AppStore
        private set
    lateinit var historyDb: HistoryDb
        private set
    lateinit var notifications: NotificationHelper
        private set
    lateinit var coordinator: MonitorCoordinator
        private set

    override fun onCreate() {
        super.onCreate()
        store = AppStore(this)
        historyDb = HistoryDb(this)
        notifications = NotificationHelper(this).also { it.ensureChannels() }
        coordinator = MonitorCoordinator(
            store = store,
            historyDb = historyDb,
            notifications = notifications,
            onWidgetRefresh = { EnergyWidgetProvider.refreshAll(this) },
        )
        MonitorScheduler.syncSchedule(this, store.current.settings)
        EnergyWidgetProvider.refreshAll(this)
    }
}
