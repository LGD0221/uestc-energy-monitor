package com.uestc.energymonitor.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.uestc.energymonitor.core.monitor.AlertPolicy
import com.uestc.energymonitor.data.model.HistoryAnalysis
import com.uestc.energymonitor.data.model.UserProfile
import com.uestc.energymonitor.data.model.UserSnapshot
import com.uestc.energymonitor.data.storage.AppData
import com.uestc.energymonitor.ui.components.GlassCard
import com.uestc.energymonitor.ui.components.GlassGhostButton
import com.uestc.energymonitor.ui.components.GlassPill
import com.uestc.energymonitor.ui.components.GlassPrimaryButton
import com.uestc.energymonitor.ui.theme.LocalScenicPalette
import com.uestc.energymonitor.ui.theme.LowBalanceText
import com.uestc.energymonitor.ui.theme.MintOk
import com.uestc.energymonitor.ui.theme.SoftCoral
import com.uestc.energymonitor.ui.theme.WarmAmber
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val FMT_TIME = DateTimeFormatter.ofPattern("MM-dd HH:mm", Locale.US)

private fun fmtCheckTime(tsSec: Long): String =
    if (tsSec <= 0L) "尚未查询"
    else Instant.ofEpochSecond(tsSec).atZone(ZoneId.systemDefault()).format(FMT_TIME)

@Composable
fun OverviewScreen(
    data: AppData,
    analysis: HistoryAnalysis?,
    busyUserIds: Set<String>,
    onSelectUser: (String) -> Unit,
    onRefreshUser: (String) -> Unit,
    onRefreshAll: () -> Unit,
    onOpenLogin: (UserProfile) -> Unit,
    onQuickAddUser: () -> Unit,
) {
    val palette = LocalScenicPalette.current
    val activeUser = data.users.firstOrNull { it.id == data.settings.activeUserId }
        ?: data.users.firstOrNull()
    val snap = activeUser?.let { data.snapshots[it.id] } ?: UserSnapshot()
    val hasCookie = activeUser != null && !data.cookies[activeUser.id].isNullOrEmpty()
    val threshold = activeUser?.let { AlertPolicy.effectiveThreshold(data.settings, it) }
        ?: data.settings.thresholdYuan
    val isLow = snap.balance != null && snap.balance < threshold
    val isBusy = activeUser != null && activeUser.id in busyUserIds

    val dotColor = when {
        snap.sessionExpired -> WarmAmber
        !hasCookie -> Color.White.copy(alpha = 0.55f)
        isLow -> SoftCoral
        else -> MintOk
    }
    val statusText = buildString {
        when {
            snap.sessionExpired -> append("登录已过期 · 请重新认证")
            !hasCookie -> append("尚未登录 · 点击下方网页登录")
            isLow -> append("余额低于阈值 ${AlertPolicy.fmtYuan(threshold)} 元")
            else -> append("监测正常")
        }
        snap.room?.let { append(" · 房间 $it") }
        snap.kwh?.let { append(" · 余 ${String.format(Locale.US, "%.1f", it)} 度") }
    }

    val (intPart, decPart) = if (snap.balance != null) {
        val parts = String.format(Locale.US, "%.2f", snap.balance).split(".")
        parts[0] to ".${parts.getOrElse(1) { "00" }}"
    } else "--" to ""

    val barFraction = when {
        snap.balance == null -> 0.05f
        threshold <= 0.0 -> 0.8f
        else -> (snap.balance / (threshold * 4.0)).toFloat().coerceIn(0.06f, 1.0f)
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.SpaceBetween,
    ) {
        // Upper open scenic space — balance floats cleanly over the mist
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 36.dp, bottom = 36.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                text = "剩余寝室电费",
                style = MaterialTheme.typography.labelMedium,
                letterSpacing = 2.sp,
                color = Color.White.copy(alpha = 0.72f),
            )
            Spacer(Modifier.height(10.dp))
            Row(verticalAlignment = Alignment.Bottom) {
                val numColor = if (isLow) LowBalanceText else Color.White
                Text(
                    text = intPart,
                    fontSize = 66.sp,
                    lineHeight = 68.sp,
                    fontWeight = FontWeight.Light,
                    color = numColor,
                )
                if (decPart.isNotEmpty()) {
                    Text(
                        text = decPart,
                        fontSize = 30.sp,
                        fontWeight = FontWeight.Light,
                        color = numColor.copy(alpha = 0.72f),
                        modifier = Modifier.padding(bottom = 8.dp),
                    )
                }
                Spacer(Modifier.width(5.dp))
                Text(
                    text = "元",
                    style = MaterialTheme.typography.titleMedium,
                    color = Color.White.copy(alpha = 0.78f),
                    modifier = Modifier.padding(bottom = 11.dp),
                )
            }
            Spacer(Modifier.height(14.dp))
            GlassPill {
                Box(
                    modifier = Modifier
                        .size(7.dp)
                        .clip(CircleShape)
                        .background(dotColor),
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    text = statusText,
                    style = MaterialTheme.typography.labelMedium,
                    color = Color.White.copy(alpha = 0.92f),
                )
            }
        }

        // Lower frosted glass controls — harmonized with the scenic wallpaper
        Column(
            modifier = Modifier.fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            GlassCard(cornerRadius = 24.dp, padding = 16.dp) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = "电量余量",
                        style = MaterialTheme.typography.labelSmall,
                        color = Color.White.copy(alpha = 0.72f),
                    )
                    Text(
                        text = "阈值 ${AlertPolicy.fmtYuan(threshold)} 元 · ${fmtCheckTime(snap.lastCheckAtSec)}",
                        style = MaterialTheme.typography.labelSmall,
                        color = Color.White.copy(alpha = 0.72f),
                    )
                }
                Spacer(Modifier.height(8.dp))
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(5.dp)
                        .clip(CircleShape)
                        .background(Color.White.copy(alpha = 0.16f)),
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth(barFraction)
                            .height(5.dp)
                            .clip(CircleShape)
                            .background(if (isLow) SoftCoral else palette.accent),
                    )
                }
                Spacer(Modifier.height(14.dp))
                HorizontalDivider(color = Color.White.copy(alpha = 0.14f))
                Spacer(Modifier.height(12.dp))
                Row(modifier = Modifier.fillMaxWidth()) {
                    GlassStatColumn(
                        label = "近7日日均",
                        value = analysis?.summary?.avgDailyYuan?.let { "${AlertPolicy.fmtYuan(it)} 元" } ?: "--",
                        modifier = Modifier.weight(1f),
                    )
                    GlassStatColumn(
                        label = "预计可用",
                        value = analysis?.summary?.estimatedDaysLeft?.let { "${String.format(Locale.US, "%.1f", it)} 天" } ?: "--",
                        modifier = Modifier.weight(1f),
                    )
                    GlassStatColumn(
                        label = "定时监测",
                        value = if (data.settings.monitorEnabled) "${data.settings.intervalMinutes} 分钟" else "已暂停",
                        modifier = Modifier.weight(1f),
                    )
                }

                if (snap.error.isNotBlank()) {
                    Spacer(Modifier.height(12.dp))
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(14.dp))
                            .background(Color.Black.copy(alpha = 0.28f))
                            .padding(horizontal = 12.dp, vertical = 9.dp),
                    ) {
                        Text(
                            text = snap.error,
                            style = MaterialTheme.typography.bodySmall,
                            color = WarmAmber,
                        )
                    }
                }
            }

            if (activeUser != null) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    GlassPrimaryButton(
                        onClick = { onRefreshUser(activeUser.id) },
                        enabled = !isBusy,
                        modifier = Modifier.weight(1f),
                    ) {
                        if (isBusy) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(16.dp),
                                strokeWidth = 2.dp,
                                color = palette.primaryBtnFg,
                            )
                            Spacer(Modifier.width(8.dp))
                        }
                        Text(
                            text = if (isBusy) "正在查询…" else "立即查询",
                            style = MaterialTheme.typography.labelLarge,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    GlassGhostButton(
                        onClick = { onOpenLogin(activeUser) },
                        modifier = Modifier.weight(1f),
                    ) {
                        Text(
                            text = if (hasCookie && !snap.sessionExpired) "重新登录" else "网页登录",
                            style = MaterialTheme.typography.labelLarge,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                }
            }

            if (data.users.size > 1) {
                GlassCard(cornerRadius = 22.dp, padding = 14.dp) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("全部寝室", style = MaterialTheme.typography.labelMedium, color = Color.White.copy(alpha = 0.72f))
                        Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                            Text(
                                text = "全部刷新",
                                style = MaterialTheme.typography.labelMedium,
                                color = palette.accent,
                                modifier = Modifier.clickable(onClick = onRefreshAll),
                            )
                            Text(
                                text = "+ 添加",
                                style = MaterialTheme.typography.labelMedium,
                                color = Color.White.copy(alpha = 0.85f),
                                modifier = Modifier.clickable(onClick = onQuickAddUser),
                            )
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    data.users.forEachIndexed { idx, u ->
                        if (idx > 0) HorizontalDivider(color = Color.White.copy(alpha = 0.12f))
                        val uSnap = data.snapshots[u.id] ?: UserSnapshot()
                        val uTh = AlertPolicy.effectiveThreshold(data.settings, u)
                        val uLow = uSnap.balance != null && uSnap.balance < uTh
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onSelectUser(u.id) }
                                .padding(vertical = 9.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column {
                                Text(
                                    text = u.name,
                                    style = MaterialTheme.typography.bodyMedium,
                                    fontWeight = if (u.id == activeUser?.id) FontWeight.SemiBold else FontWeight.Normal,
                                    color = Color.White,
                                )
                                Text(
                                    text = uSnap.room?.let { "房间 $it · ${fmtCheckTime(uSnap.lastCheckAtSec)}" }
                                        ?: fmtCheckTime(uSnap.lastCheckAtSec),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = Color.White.copy(alpha = 0.58f),
                                )
                            }
                            Text(
                                text = uSnap.balance?.let { "${AlertPolicy.fmtYuan(it)} 元" } ?: "--",
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.SemiBold,
                                color = when {
                                    uSnap.sessionExpired -> WarmAmber
                                    uLow -> SoftCoral
                                    else -> Color.White
                                },
                            )
                        }
                    }
                }
            }
            Spacer(Modifier.height(4.dp))
        }
    }
}

@Composable
private fun GlassStatColumn(label: String, value: String, modifier: Modifier = Modifier) {
    Column(modifier = modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.60f))
        Spacer(Modifier.height(4.dp))
        Text(value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold, color = Color.White)
    }
}
