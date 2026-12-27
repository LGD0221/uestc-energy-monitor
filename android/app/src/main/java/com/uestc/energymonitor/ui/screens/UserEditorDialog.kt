package com.uestc.energymonitor.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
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
import androidx.compose.ui.unit.dp
import com.uestc.energymonitor.data.model.UserProfile

@Composable
fun UserEditorDialog(
    initial: UserProfile?,
    onDismiss: () -> Unit,
    onConfirm: (UserProfile) -> Unit,
) {
    var name by remember { mutableStateOf(initial?.name ?: "") }
    var studentId by remember { mutableStateOf(initial?.studentId ?: "") }
    var thresholdText by remember { mutableStateOf(initial?.thresholdYuan?.toString() ?: "") }
    var tagsText by remember { mutableStateOf(initial?.channelTags?.joinToString(", ") ?: "") }
    var enabled by remember { mutableStateOf(initial?.enabled ?: true) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (initial == null) "添加寝室账号" else "编辑寝室账号") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it },
                    label = { Text("寝室备注名（如：立人楼旁 5栋302）") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = studentId,
                    onValueChange = { studentId = it },
                    label = { Text("学号备注（可选，仅用于展示）") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = thresholdText,
                    onValueChange = { thresholdText = it },
                    label = { Text("专属低余额阈值/元（留空沿用全局）") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = tagsText,
                    onValueChange = { tagsText = it },
                    label = { Text("限定推送渠道标签（逗号分隔，留空推全部）") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("参与后台定时监测")
                    Switch(checked = enabled, onCheckedChange = { enabled = it })
                }
            }
        },
        confirmButton = {
            Button(
                enabled = name.trim().isNotEmpty(),
                onClick = {
                    val base = initial ?: UserProfile(name = name.trim())
                    val customThreshold = thresholdText.trim().toDoubleOrNull()
                    val tags = tagsText.replace("，", ",")
                        .split(",")
                        .map { it.trim() }
                        .filter { it.isNotEmpty() }
                    onConfirm(
                        base.copy(
                            name = name.trim(),
                            studentId = studentId.trim(),
                            thresholdYuan = customThreshold,
                            channelTags = tags,
                            enabled = enabled,
                        )
                    )
                },
            ) { Text("保存") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("取消") } },
    )
}
