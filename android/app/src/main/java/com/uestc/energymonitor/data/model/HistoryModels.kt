package com.uestc.energymonitor.data.model

enum class HistoryRange(val key: String, val label: String, val spanSec: Long) {
    DAY_1("24h", "24h", 24L * 3600L),
    DAY_7("7d", "7天", 7L * 86400L),
    DAY_30("30d", "30天", 30L * 86400L),
    ALL("all", "全部", 0L),
}

data class Reading(
    val tsSec: Long,
    val balance: Double,
    val kwh: Double? = null,
    val room: String? = null,
    val meter: String? = null,
)

data class RechargeEvent(
    val tsSec: Long,
    val prevBalance: Double,
    val newBalance: Double,
    val deltaYuan: Double,
    val deltaKwh: Double? = null,
)

data class DailyUsage(
    val date: String,
    val yuan: Double,
    val kwh: Double? = null,
)

data class HistorySummary(
    val currentBalance: Double? = null,
    val currentKwh: Double? = null,
    val lastCheckAtSec: Long = 0L,
    val room: String? = null,
    val meter: String? = null,
    val avgDailyYuan: Double? = null,
    val avgDailyKwh: Double? = null,
    val estimatedDaysLeft: Double? = null,
    val daysToThreshold: Double? = null,
    val totalPoints: Int = 0,
    val rechargeCount: Int = 0,
)

data class HistoryAnalysis(
    val userId: String,
    val range: HistoryRange,
    val thresholdYuan: Double,
    val points: List<Reading>,
    val recharges: List<RechargeEvent>,
    val daily: List<DailyUsage>,
    val summary: HistorySummary,
)

data class EnergyQueryResult(
    val balance: Double,
    val kwh: Double?,
    val room: String?,
    val meter: String?,
    val field: String,
    val source: String,
)
