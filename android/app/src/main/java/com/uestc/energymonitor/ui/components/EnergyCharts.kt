package com.uestc.energymonitor.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.dp
import com.uestc.energymonitor.data.model.DailyUsage
import com.uestc.energymonitor.data.model.Reading
import com.uestc.energymonitor.data.model.RechargeEvent
import com.uestc.energymonitor.ui.theme.LocalScenicPalette
import com.uestc.energymonitor.ui.theme.MintOk
import com.uestc.energymonitor.ui.theme.SoftCoral
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.max
import kotlin.math.min

private val SHORT_DATE_FMT = DateTimeFormatter.ofPattern("MM-dd HH:mm", Locale.US)

@Composable
fun BalanceTrendChart(
    points: List<Reading>,
    recharges: List<RechargeEvent>,
    thresholdYuan: Double,
    showKwh: Boolean,
    modifier: Modifier = Modifier,
) {
    val palette = LocalScenicPalette.current
    val series = points.mapNotNull { pt ->
        val value = if (showKwh) pt.kwh else pt.balance
        if (value == null) null else pt.tsSec to value
    }
    if (series.size < 2) {
        Text(
            text = "记录不足 2 条，持续查询后将自动绘制平滑趋势曲线",
            style = MaterialTheme.typography.bodySmall,
            color = Color.White.copy(alpha = 0.65f),
            modifier = modifier.padding(vertical = 26.dp),
        )
        return
    }

    val unit = if (showKwh) "度" else "元"
    val rawMin = series.minOf { it.second }
    val rawMax = series.maxOf { it.second }
    val minY = if (showKwh) min(rawMin, 0.0) else min(rawMin, thresholdYuan) * 0.9
    val maxY = max(if (showKwh) rawMax else max(rawMax, thresholdYuan), minY + 1.0) * 1.06
    val minX = series.first().first
    val maxX = max(series.last().first, minX + 1L)
    val rechargeTs = recharges.map { it.tsSec }.toSet()

    Column(modifier = modifier.fillMaxWidth()) {
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(
                text = "最高 ${String.format(Locale.US, "%.1f", rawMax)} $unit",
                style = MaterialTheme.typography.labelSmall,
                color = Color.White.copy(alpha = 0.7f),
            )
            if (!showKwh) {
                Text(
                    text = "虚线 · 阈值 ${String.format(Locale.US, "%.1f", thresholdYuan)} 元",
                    style = MaterialTheme.typography.labelSmall,
                    color = SoftCoral,
                )
            }
        }

        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(175.dp)
                .padding(vertical = 10.dp),
        ) {
            val w = size.width
            val h = size.height
            fun toX(ts: Long): Float = ((ts - minX).toDouble() / (maxX - minX).toDouble() * w).toFloat()
            fun toY(v: Double): Float = (h - ((v - minY) / (maxY - minY) * h)).toFloat().coerceIn(5f, h - 5f)

            val dash = PathEffect.dashPathEffect(floatArrayOf(8f, 8f))
            for (i in 0..3) {
                val y = h * i / 3f
                drawLine(Color.White.copy(alpha = 0.12f), Offset(0f, y), Offset(w, y), 1.dp.toPx(), pathEffect = dash)
            }

            if (!showKwh && thresholdYuan in minY..maxY) {
                val ty = toY(thresholdYuan)
                drawLine(
                    color = SoftCoral.copy(alpha = 0.8f),
                    start = Offset(0f, ty),
                    end = Offset(w, ty),
                    strokeWidth = 1.4.dp.toPx(),
                    pathEffect = PathEffect.dashPathEffect(floatArrayOf(12f, 8f)),
                )
            }

            val coords = series.map { (ts, v) -> Offset(toX(ts), toY(v)) }
            val linePath = Path().apply {
                moveTo(coords.first().x, coords.first().y)
                for (i in 1 until coords.size) {
                    val prev = coords[i - 1]
                    val curr = coords[i]
                    val midX = (prev.x + curr.x) / 2f
                    cubicTo(midX, prev.y, midX, curr.y, curr.x, curr.y)
                }
            }
            val fillPath = Path().apply {
                addPath(linePath)
                lineTo(coords.last().x, h)
                lineTo(coords.first().x, h)
                close()
            }

            drawPath(
                path = fillPath,
                brush = Brush.verticalGradient(listOf(Color.White.copy(alpha = 0.24f), Color.Transparent)),
            )
            drawPath(
                path = linePath,
                color = palette.chartStroke,
                style = Stroke(width = 2.6.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round),
            )

            series.forEachIndexed { idx, (ts, _) ->
                if (ts in rechargeTs) {
                    val center = coords[idx]
                    drawCircle(color = MintOk.copy(alpha = 0.26f), radius = 9.dp.toPx(), center = center)
                    drawCircle(color = MintOk, radius = 4.6.dp.toPx(), center = center)
                    drawCircle(color = Color.White, radius = 2.dp.toPx(), center = center)
                }
            }
            val lastPt = coords.last()
            drawCircle(color = Color.White.copy(alpha = 0.28f), radius = 8.dp.toPx(), center = lastPt)
            drawCircle(color = Color.White, radius = 4.dp.toPx(), center = lastPt)
        }

        val startStr = Instant.ofEpochSecond(minX).atZone(ZoneId.systemDefault()).format(SHORT_DATE_FMT)
        val endStr = Instant.ofEpochSecond(series.last().first).atZone(ZoneId.systemDefault()).format(SHORT_DATE_FMT)
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(startStr, style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.6f))
            Text(
                text = "最低 ${String.format(Locale.US, "%.1f", rawMin)} $unit",
                style = MaterialTheme.typography.labelSmall,
                color = Color.White.copy(alpha = 0.6f),
            )
            Text(endStr, style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.6f))
        }
    }
}

@Composable
fun DailyUsageBarChart(
    daily: List<DailyUsage>,
    showKwh: Boolean,
    modifier: Modifier = Modifier,
) {
    val palette = LocalScenicPalette.current
    val recent = daily.takeLast(12)
    val values = recent.map { d -> d.date.takeLast(5) to (if (showKwh) (d.kwh ?: 0.0) else d.yuan) }
    if (values.isEmpty()) {
        Text(
            text = "暂无每日消耗统计数据",
            style = MaterialTheme.typography.bodySmall,
            color = Color.White.copy(alpha = 0.65f),
            modifier = modifier.padding(vertical = 20.dp),
        )
        return
    }
    val unit = if (showKwh) "度" else "元"
    val maxVal = max(values.maxOf { it.second }, 0.1)

    Column(modifier = modifier.fillMaxWidth()) {
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(
                text = "近 ${values.size} 日每日消耗",
                style = MaterialTheme.typography.labelSmall,
                color = Color.White.copy(alpha = 0.7f),
            )
            Text(
                text = "峰值 ${String.format(Locale.US, "%.2f", maxVal)} $unit",
                style = MaterialTheme.typography.labelSmall,
                color = palette.accent,
            )
        }
        Canvas(
            modifier = Modifier
                .fillMaxWidth()
                .height(110.dp)
                .padding(vertical = 10.dp),
        ) {
            val w = size.width
            val h = size.height
            val slot = w / values.size
            val barW = (slot * 0.44f).coerceIn(6.dp.toPx(), 16.dp.toPx())
            val radius = CornerRadius(barW / 2f, barW / 2f)
            values.forEachIndexed { idx, (_, v) ->
                val left = idx * slot + (slot - barW) / 2f
                drawRoundRect(
                    color = Color.White.copy(alpha = 0.10f),
                    topLeft = Offset(left, 0f),
                    size = Size(barW, h),
                    cornerRadius = radius,
                )
                val barH = ((v / maxVal) * h).toFloat().coerceAtLeast(barW)
                drawRoundRect(
                    color = if (idx == values.lastIndex) palette.accent else Color.White.copy(alpha = 0.48f),
                    topLeft = Offset(left, h - barH),
                    size = Size(barW, barH),
                    cornerRadius = radius,
                )
            }
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Text(values.first().first, style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.6f))
            if (values.size >= 3) {
                Text(values[values.size / 2].first, style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.6f))
            }
            Text(values.last().first, style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.6f))
        }
    }
}
