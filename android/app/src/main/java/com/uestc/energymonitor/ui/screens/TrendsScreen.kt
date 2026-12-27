package com.uestc.energymonitor.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.uestc.energymonitor.core.monitor.AlertPolicy
import com.uestc.energymonitor.data.model.HistoryAnalysis
import com.uestc.energymonitor.data.model.HistoryRange
import com.uestc.energymonitor.ui.components.BalanceTrendChart
import com.uestc.energymonitor.ui.components.DailyUsageBarChart
import com.uestc.energymonitor.ui.components.GlassCard
import com.uestc.energymonitor.ui.components.GlassPill
import com.uestc.energymonitor.ui.components.GlassSelectableChip
import com.uestc.energymonitor.ui.theme.LocalScenicPalette
import com.uestc.energymonitor.ui.theme.MintOk
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val FMT_RECHARGE = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm", Locale.US)

@Composable
fun TrendsScreen(
    userName: String,
    analysis: HistoryAnalysis?,
    selectedRange: HistoryRange,
    showKwh: Boolean,
    onSelectRange: (HistoryRange) -> Unit,
    onToggleShowKwh: (Boolean) -> Unit,
    onExportCsv: () -> Unit,
) {
    val palette = LocalScenicPalette.current
    val summary = analysis?.summary

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    HistoryRange.entries.forEach { range ->
                        GlassSelectableChip(
                            label = range.label,
                            selected = range == selectedRange,
                            onClick = { onSelectRange(range) },
                        )
                    }
                }
                GlassPill(onClick = { onToggleShowKwh(!showKwh) }) {
                    Text(
                        text = if (showKwh) "电量 · 度 ⇄" else "余额 · 元 ⇄",
                        style = MaterialTheme.typography.labelMedium,
                        color = Color.White,
                    )
                }
            }
        }

        item {
            GlassCard(cornerRadius = 22.dp, padding = 18.dp) {
                Row(modifier = Modifier.fillMaxWidth()) {
                    TrendMetricCell(
                        label = "近7日日均",
                        value = if (showKwh) {
                            summary?.avgDailyKwh?.let { "${AlertPolicy.fmtYuan(it)} 度" } ?: "--"
                        } else {
                            summary?.avgDailyYuan?.let { "${AlertPolicy.fmtYuan(it)} 元" } ?: "--"
                        },
                        modifier = Modifier.weight(1f),
                    )
                    TrendMetricCell(
                        label = "预计可用",
                        value = summary?.estimatedDaysLeft?.let { "${String.format(Locale.US, "%.1f", it)} 天" } ?: "--",
                        modifier = Modifier.weight(1f),
                    )
                }
                Spacer(Modifier.height(14.dp))
                HorizontalDivider(color = Color.White.copy(alpha = 0.14f))
                Spacer(Modifier.height(14.dp))
                Row(modifier = Modifier.fillMaxWidth()) {
                    TrendMetricCell(
                        label = "距阈值提醒",
                        value = summary?.daysToThreshold?.let { "${String.format(Locale.US, "%.1f", it)} 天" } ?: "--",
                        modifier = Modifier.weight(1f),
                    )
                    TrendMetricCell(
                        label = "记录 / 充值",
                        value = "${summary?.totalPoints ?: 0} 条 · ${summary?.rechargeCount ?: 0} 次",
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }

        item {
            GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = if (showKwh) "$userName · 电量曲线" else "$userName · 余额趋势",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.Medium,
                        color = Color.White,
                    )
                    Text(
                        text = "导出 CSV ↗",
                        style = MaterialTheme.typography.labelMedium,
                        color = palette.accent,
                        modifier = Modifier.clickable(onClick = onExportCsv),
                    )
                }
                Spacer(Modifier.height(10.dp))
                BalanceTrendChart(
                    points = analysis?.points.orEmpty(),
                    recharges = analysis?.recharges.orEmpty(),
                    thresholdYuan = analysis?.thresholdYuan ?: 20.0,
                    showKwh = showKwh,
                )
            }
        }

        item {
            GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                Text(
                    text = "每日消耗统计（已自动剔除充值跳变）",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Medium,
                    color = Color.White,
                )
                Spacer(Modifier.height(8.dp))
                DailyUsageBarChart(
                    daily = analysis?.daily.orEmpty(),
                    showKwh = showKwh,
                )
            }
        }

        val recharges = analysis?.recharges.orEmpty().reversed()
        if (recharges.isNotEmpty()) {
            item {
                GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                    Text("自动识别的充值记录", style = MaterialTheme.typography.titleSmall, color = Color.White)
                    Spacer(Modifier.height(10.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        recharges.take(10).forEach { r ->
                            val ts = Instant.ofEpochSecond(r.tsSec).atZone(ZoneId.systemDefault()).format(FMT_RECHARGE)
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(ts, style = MaterialTheme.typography.bodySmall, color = Color.White.copy(alpha = 0.65f))
                                Text(
                                    text = "+${AlertPolicy.fmtYuan(r.deltaYuan)} 元（${AlertPolicy.fmtYuan(r.prevBalance)} → ${AlertPolicy.fmtYuan(r.newBalance)}）",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MintOk,
                                    fontWeight = FontWeight.Medium,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun TrendMetricCell(label: String, value: String, modifier: Modifier = Modifier) {
    Column(modifier = modifier) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.60f))
        Spacer(Modifier.height(4.dp))
        Text(value, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = Color.White)
    }
}
