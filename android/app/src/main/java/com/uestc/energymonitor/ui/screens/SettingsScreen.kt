package com.uestc.energymonitor.ui.screens

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.uestc.energymonitor.core.monitor.AlertPolicy
import com.uestc.energymonitor.data.model.AppSettings
import com.uestc.energymonitor.data.model.UserProfile
import com.uestc.energymonitor.data.storage.AppData
import com.uestc.energymonitor.ui.components.GlassCard
import com.uestc.energymonitor.ui.components.GlassGhostButton
import com.uestc.energymonitor.ui.components.GlassPrimaryButton
import com.uestc.energymonitor.ui.components.GlassSelectableChip
import com.uestc.energymonitor.ui.theme.BUILTIN_SCENES
import com.uestc.energymonitor.ui.theme.LocalScenicPalette
import com.uestc.energymonitor.ui.theme.MintOk
import com.uestc.energymonitor.ui.theme.WarmAmber
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val INTERVAL_OPTIONS = listOf(15L to "15分", 30L to "30分", 60L to "1小时", 120L to "2小时", 240L to "4小时", 360L to "6小时")
private val QUIET_PRESETS = listOf(
    Triple("23:30–07:30", 23 * 60 + 30, 7 * 60 + 30),
    Triple("23:00–08:00", 23 * 60, 8 * 60),
    Triple("00:00–07:00", 0, 7 * 60),
)
private val LOG_TIME_FMT = DateTimeFormatter.ofPattern("MM-dd HH:mm:ss", Locale.US)

@Composable
fun SettingsScreen(
    data: AppData,
    isIgnoringBatteryOpt: Boolean,
    onUpdateSettings: ((AppSettings) -> AppSettings) -> Unit,
    onSelectWallpaper: (String) -> Unit,
    onPickCustomWallpaper: () -> Unit,
    onSaveUser: (UserProfile) -> Unit,
    onDeleteUser: (String) -> Unit,
    onRequestBatteryOptWhitelist: () -> Unit,
    onOpenAppSystemSettings: () -> Unit,
) {
    val palette = LocalScenicPalette.current
    val settings = data.settings
    var thresholdInput by remember(settings.thresholdYuan) { mutableStateOf(settings.thresholdYuan.toString()) }
    var repeatInput by remember(settings.repeatNotifyHours) { mutableStateOf(settings.repeatNotifyHours.toString()) }
    var editingUser by remember { mutableStateOf<UserProfile?>(null) }
    var showAddUser by remember { mutableStateOf(false) }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("氛围壁纸", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, color = Color.White)
                    Text(
                        text = if (settings.wallpaperPreset == "custom") "已用相册壁纸 · 重新选取" else "相册自选 ▸",
                        style = MaterialTheme.typography.labelMedium,
                        color = palette.accent,
                        modifier = Modifier.clickable(onClick = onPickCustomWallpaper),
                    )
                }
                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    BUILTIN_SCENES.forEach { scene ->
                        val selected = settings.wallpaperPreset == scene.key
                        val tileShape = RoundedCornerShape(16.dp)
                        Box(
                            modifier = Modifier
                                .weight(1f)
                                .height(84.dp)
                                .clip(tileShape)
                                .border(
                                    width = if (selected) 2.dp else 0.8.dp,
                                    color = if (selected) Color.White else Color.White.copy(alpha = 0.22f),
                                    shape = tileShape,
                                )
                                .clickable { onSelectWallpaper(scene.key) },
                        ) {
                            Image(
                                painter = painterResource(id = scene.drawableRes),
                                contentDescription = scene.label,
                                contentScale = ContentScale.Crop,
                                modifier = Modifier.fillMaxSize(),
                            )
                            Box(
                                modifier = Modifier
                                    .fillMaxSize()
                                    .background(Color.Black.copy(alpha = if (selected) 0.18f else 0.36f)),
                                contentAlignment = Alignment.BottomCenter,
                            ) {
                                Text(
                                    text = scene.label,
                                    style = MaterialTheme.typography.labelSmall,
                                    fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                                    color = Color.White,
                                    modifier = Modifier.padding(bottom = 7.dp),
                                )
                            }
                        }
                    }
                }
            }
        }

        item {
            GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("后台静默监测", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, color = Color.White)
                        Text(
                            text = "WorkManager 联网自动检测 · 不在状态栏常驻",
                            style = MaterialTheme.typography.labelSmall,
                            color = Color.White.copy(alpha = 0.62f),
                        )
                    }
                    Switch(
                        checked = settings.monitorEnabled,
                        onCheckedChange = { enabled -> onUpdateSettings { it.copy(monitorEnabled = enabled) } },
                    )
                }
                Spacer(Modifier.height(10.dp))
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(INTERVAL_OPTIONS) { (mins, label) ->
                        GlassSelectableChip(
                            label = label,
                            selected = settings.intervalMinutes == mins,
                            onClick = { onUpdateSettings { it.copy(intervalMinutes = mins) } },
                        )
                    }
                }
            }
        }

        item {
            GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                Text("阈值冷却与夜间免打扰", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, color = Color.White)
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = thresholdInput,
                        onValueChange = { thresholdInput = it },
                        label = { Text("默认阈值 (元)") },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                    )
                    OutlinedTextField(
                        value = repeatInput,
                        onValueChange = { repeatInput = it },
                        label = { Text("冷却间隔 (小时)") },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                    )
                }
                Spacer(Modifier.height(10.dp))
                GlassPrimaryButton(
                    onClick = {
                        val th = thresholdInput.trim().toDoubleOrNull()?.coerceAtLeast(0.0) ?: settings.thresholdYuan
                        val rep = repeatInput.trim().toDoubleOrNull()?.coerceAtLeast(0.0) ?: settings.repeatNotifyHours
                        onUpdateSettings { it.copy(thresholdYuan = th, repeatNotifyHours = rep) }
                    },
                ) { Text("保存阈值设置", style = MaterialTheme.typography.labelLarge) }

                Spacer(Modifier.height(14.dp))
                HorizontalDivider(color = Color.White.copy(alpha = 0.14f))
                Spacer(Modifier.height(10.dp))

                Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text("夜间免打扰", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, color = Color.White)
                        Text(
                            text = "${AlertPolicy.formatMinutesOfDay(settings.quietStartMinutes)} – ${AlertPolicy.formatMinutesOfDay(settings.quietEndMinutes)}",
                            style = MaterialTheme.typography.labelSmall,
                            color = Color.White.copy(alpha = 0.62f),
                        )
                    }
                    Switch(
                        checked = settings.quietHoursEnabled,
                        onCheckedChange = { on -> onUpdateSettings { it.copy(quietHoursEnabled = on) } },
                    )
                }
                if (settings.quietHoursEnabled) {
                    Spacer(Modifier.height(8.dp))
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(QUIET_PRESETS) { (label, startMin, endMin) ->
                            GlassSelectableChip(
                                label = label,
                                selected = settings.quietStartMinutes == startMin && settings.quietEndMinutes == endMin,
                                onClick = {
                                    onUpdateSettings { it.copy(quietStartMinutes = startMin, quietEndMinutes = endMin) }
                                },
                            )
                        }
                    }
                }
            }
        }

        item {
            GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                Text("桌面小组件展示寝室", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, color = Color.White)
                Spacer(Modifier.height(10.dp))
                LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(data.users, key = { "w_${it.id}" }) { u ->
                        GlassSelectableChip(
                            label = u.name,
                            selected = settings.widgetUserId == u.id,
                            onClick = { onUpdateSettings { it.copy(widgetUserId = u.id) } },
                        )
                    }
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "长按手机桌面空白处 → 小组件 → 搜索「成电电费监控」添加，底图与当前壁纸同步。",
                    style = MaterialTheme.typography.labelSmall,
                    color = Color.White.copy(alpha = 0.6f),
                )
            }
        }

        item {
            GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("多寝室账号管理", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, color = Color.White)
                    Text(
                        text = "+ 新增",
                        style = MaterialTheme.typography.labelLarge,
                        color = palette.accent,
                        modifier = Modifier.clickable { showAddUser = true },
                    )
                }
                Spacer(Modifier.height(8.dp))
                data.users.forEachIndexed { idx, u ->
                    if (idx > 0) HorizontalDivider(color = Color.White.copy(alpha = 0.14f))
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 5.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(u.name, style = MaterialTheme.typography.bodyMedium, color = Color.White)
                            val sub = buildString {
                                append(if (u.enabled) "已启用" else "已停用")
                                u.thresholdYuan?.let { append(" · 阈值 ${AlertPolicy.fmtYuan(it)} 元") }
                                if (u.channelTags.isNotEmpty()) append(" · 渠道 ${u.channelTags.joinToString("/")}")
                            }
                            Text(sub, style = MaterialTheme.typography.labelSmall, color = Color.White.copy(alpha = 0.6f))
                        }
                        IconButton(onClick = { editingUser = u }) {
                            Icon(Icons.Default.Edit, contentDescription = "编辑", tint = Color.White.copy(alpha = 0.85f))
                        }
                        if (data.users.size > 1) {
                            IconButton(onClick = { onDeleteUser(u.id) }) {
                                Icon(Icons.Default.Delete, contentDescription = "删除", tint = Color.White.copy(alpha = 0.7f))
                            }
                        }
                    }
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
                    Text("后台防杀自检", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, color = Color.White)
                    Text(
                        text = if (isIgnoringBatteryOpt) "已放行" else "建议开启",
                        style = MaterialTheme.typography.labelMedium,
                        color = if (isIgnoringBatteryOpt) MintOk else WarmAmber,
                    )
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    text = if (isIgnoringBatteryOpt) {
                        "已加入电池优化白名单；建议在系统「应用启动管理」中同时允许自启动与后台活动。"
                    } else {
                        "国产系统休眠后可能延迟后台检测，建议关闭电池优化并在应用详情中允许后台活动。"
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = Color.White.copy(alpha = 0.68f),
                )
                Spacer(Modifier.height(12.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (!isIgnoringBatteryOpt) {
                        GlassPrimaryButton(onClick = onRequestBatteryOptWhitelist, modifier = Modifier.weight(1f)) {
                            Text("关闭电池优化", style = MaterialTheme.typography.labelLarge)
                        }
                    }
                    GlassGhostButton(onClick = onOpenAppSystemSettings, modifier = Modifier.weight(1f)) {
                        Text("应用详情设置", style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
        }

        item {
            GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                Text("最近运行日志", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, color = Color.White)
                Spacer(Modifier.height(8.dp))
                if (data.logs.isEmpty()) {
                    Text("暂无运行日志", style = MaterialTheme.typography.bodySmall, color = Color.White.copy(alpha = 0.6f))
                } else {
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        data.logs.take(20).forEach { entry ->
                            val t = Instant.ofEpochSecond(entry.tsSec).atZone(ZoneId.systemDefault()).format(LOG_TIME_FMT)
                            Text(
                                text = "[$t] ${entry.message}",
                                style = MaterialTheme.typography.labelSmall,
                                color = Color.White.copy(alpha = 0.68f),
                            )
                        }
                    }
                }
            }
        }
    }

    if (showAddUser) {
        UserEditorDialog(null, { showAddUser = false }) { u ->
            onSaveUser(u); showAddUser = false
        }
    }
    editingUser?.let { target ->
        UserEditorDialog(target, { editingUser = null }) { u ->
            onSaveUser(u); editingUser = null
        }
    }
}
