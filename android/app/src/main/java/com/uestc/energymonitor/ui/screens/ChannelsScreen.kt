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
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.uestc.energymonitor.data.model.ChannelType
import com.uestc.energymonitor.data.model.NotifyChannel
import com.uestc.energymonitor.ui.components.GlassCard
import com.uestc.energymonitor.ui.components.GlassGhostButton
import com.uestc.energymonitor.ui.components.GlassPrimaryButton
import com.uestc.energymonitor.ui.theme.LocalScenicPalette
import com.uestc.energymonitor.ui.theme.MintOk
import com.uestc.energymonitor.ui.theme.WarmAmber

@Composable
fun ChannelsScreen(
    hasNotificationPermission: Boolean,
    channels: List<NotifyChannel>,
    onRequestNotificationPermission: () -> Unit,
    onSendLocalTest: () -> Unit,
    onSaveChannel: (NotifyChannel) -> Unit,
    onDeleteChannel: (String) -> Unit,
    onTestChannel: (NotifyChannel) -> Unit,
) {
    val palette = LocalScenicPalette.current
    var editingChannel by remember { mutableStateOf<NotifyChannel?>(null) }
    var showCreateDialog by remember { mutableStateOf(false) }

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
                    Column(modifier = Modifier.weight(1f)) {
                        Text("本机系统通知", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Medium, color = Color.White)
                        Spacer(Modifier.height(3.dp))
                        Text(
                            text = if (hasNotificationPermission) {
                                "低余额与登录过期直接弹窗 · 不在状态栏常驻"
                            } else {
                                "尚未授予通知权限，开启后可接收后台告警"
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = Color.White.copy(alpha = 0.65f),
                        )
                    }
                    Text(
                        text = if (hasNotificationPermission) "已授权" else "需开启",
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.Medium,
                        color = if (hasNotificationPermission) MintOk else WarmAmber,
                    )
                }
                Spacer(Modifier.height(14.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (!hasNotificationPermission) {
                        GlassPrimaryButton(onClick = onRequestNotificationPermission, modifier = Modifier.weight(1f)) {
                            Text("授予通知权限", style = MaterialTheme.typography.labelLarge)
                        }
                    }
                    GlassGhostButton(onClick = onSendLocalTest, modifier = Modifier.weight(1f)) {
                        Text("发送测试通知", style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
        }

        item {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 4.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column {
                    Text("外部推送渠道（可选）", style = MaterialTheme.typography.titleSmall, color = Color.White)
                    Text(
                        text = "同步提醒室友微信/宿舍群（Keystore 加密保存）",
                        style = MaterialTheme.typography.labelSmall,
                        color = Color.White.copy(alpha = 0.6f),
                    )
                }
                Text(
                    text = "+ 添加",
                    style = MaterialTheme.typography.labelLarge,
                    color = palette.accent,
                    modifier = Modifier.clickable { showCreateDialog = true },
                )
            }
        }

        if (channels.isEmpty()) {
            item {
                GlassCard(cornerRadius = 22.dp, padding = 16.dp) {
                    Text(
                        text = "暂未添加外部推送渠道。仅需本机弹窗提醒时无需配置；如需同步通知室友，可点右上角「+ 添加」配置 PushPlus、Server酱、企业微信机器人或 Webhook。",
                        style = MaterialTheme.typography.bodySmall,
                        color = Color.White.copy(alpha = 0.7f),
                    )
                }
            }
        } else {
            item {
                GlassCard(cornerRadius = 22.dp, padding = 14.dp) {
                    channels.forEachIndexed { idx, ch ->
                        if (idx > 0) HorizontalDivider(color = Color.White.copy(alpha = 0.14f))
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(ch.tag, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, color = Color.White)
                                Text(
                                    text = ch.type.label + if (ch.topic.isNotBlank()) " · 群组 ${ch.topic}" else "",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = Color.White.copy(alpha = 0.6f),
                                )
                            }
                            IconButton(onClick = { onTestChannel(ch) }) {
                                Icon(Icons.AutoMirrored.Filled.Send, contentDescription = "测试推送", tint = Color.White.copy(alpha = 0.85f))
                            }
                            IconButton(onClick = { editingChannel = ch }) {
                                Icon(Icons.Default.Edit, contentDescription = "编辑", tint = Color.White.copy(alpha = 0.85f))
                            }
                            IconButton(onClick = { onDeleteChannel(ch.id) }) {
                                Icon(Icons.Default.Delete, contentDescription = "删除", tint = Color.White.copy(alpha = 0.7f))
                            }
                            Switch(
                                checked = ch.enabled,
                                onCheckedChange = { onSaveChannel(ch.copy(enabled = it)) },
                            )
                        }
                    }
                }
            }
        }
    }

    if (showCreateDialog) {
        ChannelEditorDialog(null, { showCreateDialog = false }) { ch ->
            onSaveChannel(ch); showCreateDialog = false
        }
    }
    editingChannel?.let { target ->
        ChannelEditorDialog(target, { editingChannel = null }) { ch ->
            onSaveChannel(ch); editingChannel = null
        }
    }
}

@Composable
private fun ChannelEditorDialog(
    initial: NotifyChannel?,
    onDismiss: () -> Unit,
    onConfirm: (NotifyChannel) -> Unit,
) {
    var tag by remember { mutableStateOf(initial?.tag ?: "") }
    var type by remember { mutableStateOf(initial?.type ?: ChannelType.PUSHPLUS) }
    var sendKey by remember { mutableStateOf(initial?.sendKey ?: "") }
    var token by remember { mutableStateOf(initial?.token ?: "") }
    var topic by remember { mutableStateOf(initial?.topic ?: "") }
    var webhookUrl by remember { mutableStateOf(initial?.webhookUrl ?: "") }
    var method by remember { mutableStateOf(initial?.method ?: "POST") }
    var headersJson by remember { mutableStateOf(initial?.headersJson ?: "") }
    var bodyTemplate by remember { mutableStateOf(initial?.bodyTemplate ?: "") }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (initial == null) "添加外部推送渠道" else "编辑推送渠道") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    items(ChannelType.entries) { candidate ->
                        FilterChip(
                            selected = type == candidate,
                            onClick = { type = candidate },
                            label = { Text(candidate.label) },
                        )
                    }
                }
                OutlinedTextField(
                    value = tag,
                    onValueChange = { tag = it },
                    label = { Text("渠道标签（如：宿舍群）") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                when (type) {
                    ChannelType.SERVERCHAN -> OutlinedTextField(
                        value = sendKey,
                        onValueChange = { sendKey = it },
                        label = { Text("SendKey（SCT... 或 sctp...t）") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    ChannelType.PUSHPLUS -> {
                        OutlinedTextField(
                            value = token,
                            onValueChange = { token = it },
                            label = { Text("PushPlus Token") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth(),
                        )
                        OutlinedTextField(
                            value = topic,
                            onValueChange = { topic = it },
                            label = { Text("群组编码 topic（可选）") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                    ChannelType.WECOM -> OutlinedTextField(
                        value = webhookUrl,
                        onValueChange = { webhookUrl = it },
                        label = { Text("企业微信 Webhook URL 或 key") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    ChannelType.WEBHOOK -> {
                        OutlinedTextField(
                            value = webhookUrl,
                            onValueChange = { webhookUrl = it },
                            label = { Text("Webhook URL（http/https）") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FilterChip(selected = method == "POST", onClick = { method = "POST" }, label = { Text("POST") })
                            FilterChip(selected = method == "PUT", onClick = { method = "PUT" }, label = { Text("PUT") })
                        }
                        OutlinedTextField(
                            value = headersJson,
                            onValueChange = { headersJson = it },
                            label = { Text("自定义请求头 JSON（可选）") },
                            modifier = Modifier.fillMaxWidth(),
                        )
                        OutlinedTextField(
                            value = bodyTemplate,
                            onValueChange = { bodyTemplate = it },
                            label = { Text("Body 模板（可选，支持 {title}/{body}）") },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
            }
        },
        confirmButton = {
            Button(
                enabled = tag.trim().isNotEmpty(),
                onClick = {
                    val base = initial ?: NotifyChannel(tag = tag.trim(), type = type)
                    onConfirm(
                        base.copy(
                            tag = tag.trim(),
                            type = type,
                            sendKey = sendKey.trim(),
                            token = token.trim(),
                            topic = topic.trim(),
                            webhookUrl = webhookUrl.trim(),
                            method = method,
                            headersJson = headersJson.trim(),
                            bodyTemplate = bodyTemplate.trim(),
                        )
                    )
                },
            ) { Text("保存") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("取消") } },
    )
}
