package com.uestc.energymonitor.ui

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings as AndroidSettings
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ShowChart
import androidx.compose.material.icons.filled.Bolt
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import androidx.lifecycle.lifecycleScope
import com.uestc.energymonitor.EnergyApplication
import com.uestc.energymonitor.core.monitor.AlertPolicy
import com.uestc.energymonitor.data.model.UserProfile
import com.uestc.energymonitor.data.model.UserSnapshot
import com.uestc.energymonitor.notify.NotificationHelper
import com.uestc.energymonitor.ui.components.GlassPill
import com.uestc.energymonitor.ui.components.ScenicBackdrop
import com.uestc.energymonitor.ui.screens.ChannelsScreen
import com.uestc.energymonitor.ui.screens.OverviewScreen
import com.uestc.energymonitor.ui.screens.SettingsScreen
import com.uestc.energymonitor.ui.screens.TrendsScreen
import com.uestc.energymonitor.ui.screens.UserEditorDialog
import com.uestc.energymonitor.ui.theme.LocalScenicPalette
import com.uestc.energymonitor.ui.theme.MintOk
import com.uestc.energymonitor.ui.theme.SoftCoral
import com.uestc.energymonitor.ui.theme.UestcEnergyTheme
import com.uestc.energymonitor.ui.theme.WarmAmber
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val viewModel: MainViewModel by viewModels()
    private val hasNotifPermState = mutableStateOf(true)
    private val batteryOptIgnoredState = mutableStateOf(false)

    private val loginLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        if (result.resultCode == RESULT_OK) {
            val uid = result.data?.getStringExtra(LoginWebViewActivity.EXTRA_USER_ID).orEmpty()
            if (uid.isNotBlank()) {
                viewModel.selectUser(uid)
                viewModel.refreshUser(uid)
            }
        }
    }

    private val notifPermLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { refreshSystemStates() }

    private val photoPickerLauncher = registerForActivityResult(
        ActivityResultContracts.PickVisualMedia()
    ) { uri ->
        if (uri != null) viewModel.importCustomWallpaper(uri)
    }

    private fun refreshSystemStates() {
        val app = application as EnergyApplication
        hasNotifPermState.value = app.notifications.hasPermission()
        val pm = getSystemService(POWER_SERVICE) as PowerManager
        batteryOptIgnoredState.value = pm.isIgnoringBatteryOptimizations(packageName)
    }

    private fun openLogin(user: UserProfile) {
        val intent = Intent(this, LoginWebViewActivity::class.java).apply {
            putExtra(LoginWebViewActivity.EXTRA_USER_ID, user.id)
            putExtra(LoginWebViewActivity.EXTRA_USER_NAME, user.name)
        }
        loginLauncher.launch(intent)
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            notifPermLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else openAppSystemSettings()
    }

    @SuppressLint("BatteryLife")
    private fun requestBatteryOptWhitelist() {
        runCatching {
            val intent = Intent(AndroidSettings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                data = Uri.parse("package:$packageName")
            }
            startActivity(intent)
        }.onFailure { openAppSystemSettings() }
    }

    private fun openAppSystemSettings() {
        val intent = Intent(AndroidSettings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
            data = Uri.parse("package:$packageName")
        }
        startActivity(intent)
    }

    private fun pickCustomWallpaper() {
        photoPickerLauncher.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    }

    private fun shareCsvExport() {
        lifecycleScope.launch {
            val file = viewModel.buildCsvExportFile() ?: return@launch
            val uri = FileProvider.getUriForFile(this@MainActivity, "$packageName.fileprovider", file)
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = "text/csv"
                putExtra(Intent.EXTRA_STREAM, uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(Intent.createChooser(intent, "导出电费历史 CSV"))
        }
    }

    override fun onResume() {
        super.onResume()
        refreshSystemStates()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        val uid = intent.getStringExtra(NotificationHelper.EXTRA_USER_ID).orEmpty()
        if (uid.isNotBlank()) viewModel.selectUser(uid)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        refreshSystemStates()
        val initialUid = intent.getStringExtra(NotificationHelper.EXTRA_USER_ID).orEmpty()
        if (initialUid.isNotBlank()) viewModel.selectUser(initialUid)

        setContent {
            val data by viewModel.appData.collectAsState()
            UestcEnergyTheme(wallpaperPreset = data.settings.wallpaperPreset) {
                val palette = LocalScenicPalette.current
                val analysis by viewModel.analysis.collectAsState()
                val selectedRange by viewModel.selectedRange.collectAsState()
                val showKwh by viewModel.showKwh.collectAsState()
                val busyUserIds by viewModel.busyUserIds.collectAsState()
                val hasNotifPerm by hasNotifPermState
                val batteryIgnored by batteryOptIgnoredState
                val snackbarHostState = remember { SnackbarHostState() }
                val scope = rememberCoroutineScope()
                var currentTab by remember { mutableIntStateOf(0) }
                var showQuickAddUser by remember { mutableStateOf(false) }

                LaunchedEffect(Unit) {
                    viewModel.messages.collect { msg ->
                        scope.launch { snackbarHostState.showSnackbar(msg) }
                    }
                }

                val activeUser = data.users.firstOrNull { it.id == data.settings.activeUserId }
                    ?: data.users.firstOrNull()
                val activeSnap = activeUser?.let { data.snapshots[it.id] } ?: UserSnapshot()
                val threshold = activeUser?.let { AlertPolicy.effectiveThreshold(data.settings, it) }
                    ?: data.settings.thresholdYuan
                val headerDot = when {
                    activeSnap.sessionExpired -> WarmAmber
                    activeSnap.balance != null && activeSnap.balance < threshold -> SoftCoral
                    else -> MintOk
                }

                Box(modifier = Modifier.fillMaxSize()) {
                    ScenicBackdrop(
                        wallpaperPreset = data.settings.wallpaperPreset,
                        customWallpaperPath = data.settings.customWallpaperPath,
                    )

                    Scaffold(
                        containerColor = Color.Transparent,
                        snackbarHost = { SnackbarHost(snackbarHostState) },
                        topBar = {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .statusBarsPadding()
                                    .padding(horizontal = 20.dp, vertical = 12.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                GlassPill(
                                    onClick = if (currentTab == 0 && data.users.size > 1) {
                                        {
                                            val idx = data.users.indexOfFirst { it.id == activeUser?.id }
                                            val next = data.users[(idx + 1) % data.users.size]
                                            viewModel.selectUser(next.id)
                                        }
                                    } else if (currentTab == 0) {
                                        { showQuickAddUser = true }
                                    } else null,
                                ) {
                                    if (currentTab == 0) {
                                        Box(
                                            modifier = Modifier
                                                .size(7.dp)
                                                .clip(CircleShape)
                                                .background(headerDot),
                                        )
                                        Spacer(Modifier.width(8.dp))
                                    }
                                    val titleText = when (currentTab) {
                                        0 -> (activeUser?.name ?: "我的寝室") + if (data.users.size > 1) " ▾" else " +"
                                        1 -> "用电趋势"
                                        2 -> "提醒方式"
                                        else -> "偏好设置"
                                    }
                                    Text(
                                        text = titleText,
                                        style = MaterialTheme.typography.labelLarge,
                                        fontWeight = FontWeight.Medium,
                                        color = Color.White,
                                    )
                                }

                                GlassPill(onClick = viewModel::cycleWallpaper) {
                                    Text(
                                        text = "换壁纸 ✦",
                                        style = MaterialTheme.typography.labelMedium,
                                        color = Color.White.copy(alpha = 0.92f),
                                    )
                                }
                            }
                        },
                        bottomBar = {
                            Column(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .background(palette.navBg)
                                    .navigationBarsPadding(),
                            ) {
                                HorizontalDivider(color = Color.White.copy(alpha = 0.12f))
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .padding(vertical = 8.dp, horizontal = 8.dp),
                                ) {
                                    FrostedNavItem("电费", Icons.Default.Bolt, currentTab == 0, Modifier.weight(1f)) { currentTab = 0 }
                                    FrostedNavItem("趋势", Icons.AutoMirrored.Filled.ShowChart, currentTab == 1, Modifier.weight(1f)) { currentTab = 1 }
                                    FrostedNavItem("提醒", Icons.Default.Notifications, currentTab == 2, Modifier.weight(1f)) { currentTab = 2 }
                                    FrostedNavItem("设置", Icons.Default.Settings, currentTab == 3, Modifier.weight(1f)) { currentTab = 3 }
                                }
                            }
                        },
                    ) { padding ->
                        Box(modifier = Modifier.padding(padding)) {
                            when (currentTab) {
                                0 -> OverviewScreen(
                                    data = data,
                                    analysis = analysis,
                                    busyUserIds = busyUserIds,
                                    onSelectUser = viewModel::selectUser,
                                    onRefreshUser = viewModel::refreshUser,
                                    onRefreshAll = viewModel::refreshAll,
                                    onOpenLogin = ::openLogin,
                                    onQuickAddUser = { showQuickAddUser = true },
                                )
                                1 -> TrendsScreen(
                                    userName = activeUser?.name ?: "我的寝室",
                                    analysis = analysis,
                                    selectedRange = selectedRange,
                                    showKwh = showKwh,
                                    onSelectRange = viewModel::setRange,
                                    onToggleShowKwh = viewModel::setShowKwh,
                                    onExportCsv = ::shareCsvExport,
                                )
                                2 -> ChannelsScreen(
                                    hasNotificationPermission = hasNotifPerm,
                                    channels = data.channels,
                                    onRequestNotificationPermission = ::requestNotificationPermission,
                                    onSendLocalTest = viewModel::sendLocalTestNotification,
                                    onSaveChannel = viewModel::saveChannel,
                                    onDeleteChannel = viewModel::deleteChannel,
                                    onTestChannel = viewModel::testChannel,
                                )
                                else -> SettingsScreen(
                                    data = data,
                                    isIgnoringBatteryOpt = batteryIgnored,
                                    onUpdateSettings = viewModel::updateSettings,
                                    onSelectWallpaper = viewModel::selectWallpaper,
                                    onPickCustomWallpaper = ::pickCustomWallpaper,
                                    onSaveUser = viewModel::saveUser,
                                    onDeleteUser = viewModel::deleteUser,
                                    onRequestBatteryOptWhitelist = ::requestBatteryOptWhitelist,
                                    onOpenAppSystemSettings = ::openAppSystemSettings,
                                )
                            }
                        }
                    }

                    if (showQuickAddUser) {
                        UserEditorDialog(null, { showQuickAddUser = false }) { user ->
                            viewModel.saveUser(user)
                            viewModel.selectUser(user.id)
                            showQuickAddUser = false
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun FrostedNavItem(
    label: String,
    icon: ImageVector,
    selected: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val tint = if (selected) Color.White else Color.White.copy(alpha = 0.48f)
    Column(
        modifier = modifier
            .clickable(onClick = onClick)
            .padding(vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(3.dp),
    ) {
        Icon(icon, contentDescription = label, tint = tint, modifier = Modifier.size(21.dp))
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = tint,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
        )
    }
}
