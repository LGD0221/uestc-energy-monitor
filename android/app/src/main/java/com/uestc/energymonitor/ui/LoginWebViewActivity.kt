package com.uestc.energymonitor.ui

import android.annotation.SuppressLint
import android.content.Intent
import android.os.Bundle
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.DesktopWindows
import androidx.compose.material.icons.filled.PhoneAndroid
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.viewinterop.AndroidView
import com.uestc.energymonitor.EnergyApplication
import com.uestc.energymonitor.core.network.StoredCookie
import com.uestc.energymonitor.core.network.UestcAuth
import com.uestc.energymonitor.ui.theme.UestcEnergyTheme
import kotlinx.coroutines.delay

class LoginWebViewActivity : ComponentActivity() {
    private var captured = false

    private fun harvestUestcCookies(): List<StoredCookie> {
        val cm = CookieManager.getInstance()
        cm.flush()
        val probes = listOf(
            UestcAuth.PORTAL_HOME to "online.uestc.edu.cn",
            UestcAuth.PORTAL to "online.uestc.edu.cn",
            UestcAuth.CAS_LOGIN_PROBE to "idas.uestc.edu.cn",
            UestcAuth.CAS_BASE to "idas.uestc.edu.cn",
        )
        val merged = LinkedHashMap<String, StoredCookie>()
        for ((url, domain) in probes) {
            for (c in UestcAuth.parseRawCookieHeader(cm.getCookie(url), domain)) {
                merged["${c.domain.lowercase()}|${c.name}"] = c
            }
        }
        return merged.values.toList()
    }

    private fun tryCompleteCapture(userId: String, userName: String): Boolean {
        if (captured) return true
        val cookies = harvestUestcCookies()
        val ready = cookies.any { it.name == UestcAuth.PORTAL_COOKIE && it.value.isNotEmpty() }
        if (!ready) return false
        captured = true
        val app = application as EnergyApplication
        app.store.saveCookies(userId, cookies)
        app.store.appendLog("[$userName] 已通过内置网页登录捕获会话（${cookies.size} 条 Cookie）")
        setResult(RESULT_OK, Intent().putExtra(EXTRA_USER_ID, userId))
        finish()
        return true
    }

    private fun injectCaptchaViewportFix(view: WebView?) {
        // 仅修正成电移动版滑块弹窗在 WebView 中的视口居中定位，不改动滑块画布像素尺寸与任何验证逻辑
        val js = """
            (function() {
              if (document.getElementById('uestc-energy-captcha-layout-fix')) return;
              var style = document.createElement('style');
              style.id = 'uestc-energy-captcha-layout-fix';
              style.textContent = [
                '.slidercaptcha-fluid { position: fixed !important; top: 50% !important; left: 50% !important; bottom: auto !important; right: auto !important; transform: translate(-50%, -50%) !important; -webkit-transform: translate(-50%, -50%) !important; margin: 0 !important; z-index: 9999 !important; }',
                '.slidercaptcha { left: 0 !important; top: 0 !important; margin: 0 auto !important; }',
                '.input_box { position: relative !important; }',
                '.background_bj_gray { position: fixed !important; inset: 0 !important; width: 100vw !important; height: 100vh !important; }'
              ].join('\n');
              (document.head || document.documentElement).appendChild(style);
            })();
        """.trimIndent()
        view?.evaluateJavascript(js, null)
    }

    @OptIn(ExperimentalMaterial3Api::class)
    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        super.onCreate(savedInstanceState)
        val userId = intent.getStringExtra(EXTRA_USER_ID).orEmpty()
        val userName = intent.getStringExtra(EXTRA_USER_NAME).orEmpty().ifBlank { "寝室账号" }
        if (userId.isBlank()) {
            finish()
            return
        }

        val app = application as EnergyApplication
        val preset = app.store.current.settings.wallpaperPreset

        setContent {
            UestcEnergyTheme(wallpaperPreset = preset) {
                var progress by remember { mutableIntStateOf(0) }
                var desktopMode by remember { mutableStateOf(false) }
                var statusHint by remember { mutableStateOf("请完成统一身份认证，进入「云中成电」后自动返回") }
                var webViewRef by remember { mutableStateOf<WebView?>(null) }
                var defaultMobileUa by remember { mutableStateOf(UestcAuth.USER_AGENT) }

                LaunchedEffect(Unit) {
                    while (!captured) {
                        delay(1000L)
                        val cookies = harvestUestcCookies()
                        if (cookies.any { it.name == UestcAuth.PORTAL_COOKIE && it.value.isNotEmpty() }) {
                            statusHint = "检测到登录凭证，正在保存…"
                            delay(500L)
                            tryCompleteCapture(userId, userName)
                        }
                    }
                }

                Scaffold(
                    topBar = {
                        TopAppBar(
                            title = {
                                Column {
                                    Text("登录：$userName", style = MaterialTheme.typography.titleMedium)
                                    Text(statusHint, style = MaterialTheme.typography.labelSmall)
                                }
                            },
                            navigationIcon = {
                                IconButton(onClick = { finish() }) {
                                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回")
                                }
                            },
                            actions = {
                                IconButton(onClick = {
                                    desktopMode = !desktopMode
                                    webViewRef?.let { wv ->
                                        wv.settings.userAgentString = if (desktopMode) DESKTOP_UA else defaultMobileUa
                                        wv.settings.loadWithOverviewMode = desktopMode
                                        wv.loadUrl(UestcAuth.serviceUrl())
                                    }
                                    statusHint = if (desktopMode) "已切换电脑版页面（双指可缩放）" else "已切换手机版页面"
                                }) {
                                    Icon(
                                        imageVector = if (desktopMode) Icons.Default.PhoneAndroid else Icons.Default.DesktopWindows,
                                        contentDescription = "切换电脑版/手机版",
                                    )
                                }
                                IconButton(onClick = { webViewRef?.reload() }) {
                                    Icon(Icons.Default.Refresh, contentDescription = "刷新")
                                }
                                IconButton(onClick = {
                                    if (!tryCompleteCapture(userId, userName)) {
                                        statusHint = "暂未检测到门户会话 Cookie，请确认已完成登录"
                                    }
                                }) {
                                    Icon(Icons.Default.Check, contentDescription = "手动提取")
                                }
                            },
                        )
                    }
                ) { padding ->
                    Column(
                        modifier = Modifier
                            .fillMaxSize()
                            .padding(padding)
                            .imePadding(),
                    ) {
                        if (progress in 1..99) {
                            LinearProgressIndicator(
                                progress = { progress / 100f },
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                        AndroidView(
                            modifier = Modifier.fillMaxSize(),
                            factory = { ctx ->
                                WebView(ctx).apply {
                                    webViewRef = this
                                    defaultMobileUa = settings.userAgentString
                                        ?.replace("; wv", "")
                                        ?: UestcAuth.USER_AGENT
                                    settings.javaScriptEnabled = true
                                    settings.domStorageEnabled = true
                                    settings.useWideViewPort = true
                                    settings.loadWithOverviewMode = false
                                    settings.textZoom = 100
                                    settings.setSupportZoom(true)
                                    settings.builtInZoomControls = true
                                    settings.displayZoomControls = false
                                    settings.mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
                                    settings.userAgentString = defaultMobileUa
                                    val cm = CookieManager.getInstance()
                                    cm.setAcceptCookie(true)
                                    cm.setAcceptThirdPartyCookies(this, true)
                                    webChromeClient = object : WebChromeClient() {
                                        override fun onProgressChanged(view: WebView?, newProgress: Int) {
                                            progress = newProgress
                                        }
                                    }
                                    webViewClient = object : WebViewClient() {
                                        override fun shouldOverrideUrlLoading(
                                            view: WebView?,
                                            request: WebResourceRequest?,
                                        ): Boolean = false

                                        override fun onPageFinished(view: WebView?, url: String?) {
                                            super.onPageFinished(view, url)
                                            if (url != null && url.contains("idas.uestc.edu.cn")) {
                                                injectCaptchaViewportFix(view)
                                            }
                                            if (url != null && url.contains("online.uestc.edu.cn")) {
                                                tryCompleteCapture(userId, userName)
                                            }
                                        }
                                    }
                                    // 多账号隔离：每次登录前清空 WebView 全局 Cookie
                                    cm.removeAllCookies {
                                        cm.flush()
                                        loadUrl(UestcAuth.serviceUrl())
                                    }
                                }
                            },
                        )
                    }
                }
            }
        }
    }

    companion object {
        const val EXTRA_USER_ID = "extra_user_id"
        const val EXTRA_USER_NAME = "extra_user_name"
        private const val DESKTOP_UA =
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    }
}
