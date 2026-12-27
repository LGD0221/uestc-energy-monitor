package com.uestc.energymonitor.data.storage

import com.uestc.energymonitor.data.model.DailyUsage
import com.uestc.energymonitor.data.model.HistoryAnalysis
import com.uestc.energymonitor.data.model.HistoryRange
import com.uestc.energymonitor.data.model.HistorySummary
import com.uestc.energymonitor.data.model.Reading
import com.uestc.energymonitor.data.model.RechargeEvent
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.max
import kotlin.math.round

object HistoryAnalyzer {
    const val RECHARGE_DELTA_THRESHOLD = 0.5
    private val DAY_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd", Locale.US)
    private val TS_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss", Locale.US)

    data class ConsumptionStats(
        val recharges: List<RechargeEvent>,
        val daily: List<DailyUsage>,
        val totalYuan: Double,
        val totalKwh: Double?,
        val activeDays: Double,
    )

    private fun round2(v: Double): Double = round(v * 100.0) / 100.0
    private fun round1(v: Double): Double = round(v * 10.0) / 10.0

    fun computeConsumption(
        points: List<Reading>,
        zoneId: ZoneId = ZoneId.systemDefault(),
    ): ConsumptionStats {
        val recharges = mutableListOf<RechargeEvent>()
        val dailyYuan = LinkedHashMap<String, Double>()
        val dailyKwh = LinkedHashMap<String, Double>()
        var hasKwhDelta = false
        var totalYuan = 0.0
        var totalKwh = 0.0
        var activeSeconds = 0.0

        for (i in 1 until points.size) {
            val prev = points[i - 1]
            val curr = points[i]
            val dt = curr.tsSec - prev.tsSec
            if (dt <= 0L) continue
            val dBal = curr.balance - prev.balance
            val dKwh = if (curr.kwh != null && prev.kwh != null) curr.kwh - prev.kwh else null

            if (dBal >= RECHARGE_DELTA_THRESHOLD || (dKwh != null && dKwh >= RECHARGE_DELTA_THRESHOLD)) {
                recharges.add(
                    RechargeEvent(
                        tsSec = curr.tsSec,
                        prevBalance = round2(prev.balance),
                        newBalance = round2(curr.balance),
                        deltaYuan = round2(max(0.0, dBal)),
                        deltaKwh = dKwh?.let { round2(max(0.0, it)) },
                    )
                )
                continue
            }

            activeSeconds += dt.toDouble()
            val dayKey = Instant.ofEpochSecond(curr.tsSec).atZone(zoneId).format(DAY_FMT)
            if (dBal < 0.0) {
                val spent = -dBal
                totalYuan += spent
                dailyYuan[dayKey] = (dailyYuan[dayKey] ?: 0.0) + spent
            } else if (dayKey !in dailyYuan) {
                dailyYuan[dayKey] = 0.0
            }

            if (dKwh != null && dKwh < 0.0) {
                val usedKwh = -dKwh
                totalKwh += usedKwh
                dailyKwh[dayKey] = (dailyKwh[dayKey] ?: 0.0) + usedKwh
                hasKwhDelta = true
            }
        }

        val allDays = (dailyYuan.keys + dailyKwh.keys).sorted()
        val dailyList = allDays.map { day ->
            DailyUsage(
                date = day,
                yuan = round2(dailyYuan[day] ?: 0.0),
                kwh = if (hasKwhDelta) round2(dailyKwh[day] ?: 0.0) else null,
            )
        }
        return ConsumptionStats(
            recharges = recharges,
            daily = dailyList,
            totalYuan = totalYuan,
            totalKwh = if (hasKwhDelta) totalKwh else null,
            activeDays = activeSeconds / 86400.0,
        )
    }

    fun analyze(
        userId: String,
        allPoints: List<Reading>,
        thresholdYuan: Double,
        range: HistoryRange,
        nowSec: Long = System.currentTimeMillis() / 1000L,
        zoneId: ZoneId = ZoneId.systemDefault(),
    ): HistoryAnalysis {
        val sortedAll = allPoints.sortedBy { it.tsSec }
        val rangeCutoff = if (range.spanSec > 0L) nowSec - range.spanSec else 0L
        val points = if (rangeCutoff > 0L) sortedAll.filter { it.tsSec >= rangeCutoff } else sortedAll
        val rangeStats = computeConsumption(points, zoneId)

        val cutoff7d = nowSec - HistoryRange.DAY_7.spanSec
        val recent7d = sortedAll.filter { it.tsSec >= cutoff7d }
        val basis = if (recent7d.size >= 2) recent7d else sortedAll
        val basisStats = computeConsumption(basis, zoneId)

        val latest = points.lastOrNull() ?: basis.lastOrNull()
        var avgDailyYuan: Double? = null
        var avgDailyKwh: Double? = null
        var estDaysLeft: Double? = null
        var daysToThreshold: Double? = null

        if (basisStats.activeDays >= (1.0 / 24.0) && basisStats.totalYuan > 0.0) {
            avgDailyYuan = round2(basisStats.totalYuan / basisStats.activeDays)
            if (basisStats.totalKwh != null && basisStats.totalKwh > 0.0) {
                avgDailyKwh = round2(basisStats.totalKwh / basisStats.activeDays)
            }
            if (latest != null && avgDailyYuan > 0.0) {
                estDaysLeft = round1(max(0.0, latest.balance / avgDailyYuan))
                val margin = latest.balance - thresholdYuan
                daysToThreshold = round1(max(0.0, margin / avgDailyYuan))
            }
        }

        return HistoryAnalysis(
            userId = userId,
            range = range,
            thresholdYuan = thresholdYuan,
            points = points,
            recharges = rangeStats.recharges,
            daily = rangeStats.daily,
            summary = HistorySummary(
                currentBalance = latest?.balance,
                currentKwh = latest?.kwh,
                lastCheckAtSec = latest?.tsSec ?: 0L,
                room = latest?.room,
                meter = latest?.meter,
                avgDailyYuan = avgDailyYuan,
                avgDailyKwh = avgDailyKwh,
                estimatedDaysLeft = estDaysLeft,
                daysToThreshold = daysToThreshold,
                totalPoints = points.size,
                rechargeCount = rangeStats.recharges.size,
            ),
        )
    }

    private fun csvEscape(value: String): String {
        return if (value.contains(',') || value.contains('"') || value.contains('\n')) {
            "\"" + value.replace("\"", "\"\"") + "\""
        } else {
            value
        }
    }

    fun exportCsv(
        userLabel: String,
        points: List<Reading>,
        zoneId: ZoneId = ZoneId.systemDefault(),
    ): String {
        val sb = StringBuilder()
        sb.append('\uFEFF')
        sb.append("时间,寝室/账号,余额(元),剩余电量(度),房间,电表\n")
        for (pt in points.sortedBy { it.tsSec }) {
            val ts = Instant.ofEpochSecond(pt.tsSec).atZone(zoneId).format(TS_FMT)
            val bal = String.format(Locale.US, "%.2f", pt.balance)
            val kwh = pt.kwh?.let { String.format(Locale.US, "%.2f", it) } ?: ""
            sb.append(
                listOf(
                    ts,
                    csvEscape(userLabel),
                    bal,
                    kwh,
                    csvEscape(pt.room.orEmpty()),
                    csvEscape(pt.meter.orEmpty()),
                ).joinToString(",")
            ).append('\n')
        }
        return sb.toString()
    }
}
