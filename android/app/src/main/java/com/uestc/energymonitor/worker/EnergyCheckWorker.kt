package com.uestc.energymonitor.worker

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.OutOfQuotaPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.uestc.energymonitor.EnergyApplication
import com.uestc.energymonitor.data.model.AppSettings
import java.util.concurrent.TimeUnit

class EnergyCheckWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val app = applicationContext as? EnergyApplication ?: return Result.failure()
        val userId = inputData.getString(KEY_USER_ID)?.trim().orEmpty()
        val isManual = inputData.getBoolean(KEY_MANUAL, false)
        return runCatching {
            if (userId.isNotEmpty()) {
                app.coordinator.checkUser(userId, isManual = isManual)
            } else {
                app.coordinator.checkAll(isManual = isManual)
            }
            Result.success()
        }.getOrElse { exc ->
            app.store.appendLog("后台检查异常：${exc.message ?: exc.javaClass.simpleName}")
            Result.retry()
        }
    }

    companion object {
        const val KEY_USER_ID = "user_id"
        const val KEY_MANUAL = "is_manual"
    }
}

object MonitorScheduler {
    private const val PERIODIC_WORK_NAME = "uestc_energy_periodic_check"
    private const val IMMEDIATE_WORK_NAME = "uestc_energy_immediate_check"

    fun syncSchedule(context: Context, settings: AppSettings) {
        val wm = WorkManager.getInstance(context)
        if (!settings.monitorEnabled) {
            wm.cancelUniqueWork(PERIODIC_WORK_NAME)
            return
        }
        val interval = settings.intervalMinutes.coerceAtLeast(15L)
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()
        val req = PeriodicWorkRequestBuilder<EnergyCheckWorker>(interval, TimeUnit.MINUTES)
            .setConstraints(constraints)
            .build()
        wm.enqueueUniquePeriodicWork(
            PERIODIC_WORK_NAME,
            ExistingPeriodicWorkPolicy.UPDATE,
            req,
        )
    }

    fun enqueueImmediateCheck(context: Context, userId: String? = null) {
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()
        val data = Data.Builder()
            .putString(EnergyCheckWorker.KEY_USER_ID, userId.orEmpty())
            .putBoolean(EnergyCheckWorker.KEY_MANUAL, true)
            .build()
        val req = OneTimeWorkRequestBuilder<EnergyCheckWorker>()
            .setConstraints(constraints)
            .setInputData(data)
            .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(
            IMMEDIATE_WORK_NAME,
            ExistingWorkPolicy.REPLACE,
            req,
        )
    }
}
