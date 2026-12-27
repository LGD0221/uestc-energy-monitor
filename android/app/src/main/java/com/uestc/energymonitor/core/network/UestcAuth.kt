package com.uestc.energymonitor.core.network

import okhttp3.OkHttpClient
import okhttp3.Request
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

object UestcAuth {
    const val CAS_BASE = "https://idas.uestc.edu.cn"
    const val CAS_LOGIN_PROBE = "$CAS_BASE/authserver/login"
    const val PORTAL = "https://online.uestc.edu.cn"
    const val PORTAL_HOME = "$PORTAL/page/"
    const val CAS_ENTRY = "$PORTAL/common/actionCasLogin"
    const val PORTAL_COOKIE = "cookie_vjuid_portal_login"
    const val USER_AGENT =
        "Mozilla/5.0 (Linux; Android 14; Mobile) AppleWebKit/537.36 " +
            "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"

    fun serviceUrl(redirect: String = PORTAL_HOME): String {
        val encoded = URLEncoder.encode(redirect, "UTF-8")
        return "$CAS_ENTRY?redirect_url=$encoded"
    }

    fun newHttpClient(cookieJar: InMemoryCookieJar): OkHttpClient =
        OkHttpClient.Builder()
            .cookieJar(cookieJar)
            .followRedirects(true)
            .followSslRedirects(true)
            .connectTimeout(20, TimeUnit.SECONDS)
            .readTimeout(25, TimeUnit.SECONDS)
            .writeTimeout(20, TimeUnit.SECONDS)
            .build()

    fun portalReady(jar: InMemoryCookieJar): Boolean = jar.hasCookie(PORTAL_COOKIE)

    /**
     * 清除旧的门户 Cookie，保留 CAS 侧 Cookie（如 CASTGC），请求 /common/actionCasLogin
     * 尝试静默换取新的 cookie_vjuid_portal_login。网络异常原样抛出。
     */
    fun refreshPortal(
        client: OkHttpClient,
        jar: InMemoryCookieJar,
        casEntryUrl: String = serviceUrl(),
    ): Boolean {
        jar.removeByName(PORTAL_COOKIE)
        val req = Request.Builder()
            .url(casEntryUrl)
            .header("User-Agent", USER_AGENT)
            .header("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.8")
            .get()
            .build()
        client.newCall(req).execute().use { resp ->
            resp.body?.string()
        }
        return portalReady(jar)
    }

    /** 将 WebView CookieManager.getCookie(url) 原始字符串解析为 StoredCookie 列表。 */
    fun parseRawCookieHeader(raw: String?, defaultDomain: String): List<StoredCookie> {
        if (raw.isNullOrBlank()) return emptyList()
        return raw.split(";").mapNotNull { part ->
            val idx = part.indexOf('=')
            if (idx <= 0) return@mapNotNull null
            val name = part.substring(0, idx).trim()
            val value = part.substring(idx + 1).trim()
            if (name.isEmpty()) return@mapNotNull null
            val domain = if (name == PORTAL_COOKIE) ".uestc.edu.cn" else defaultDomain
            StoredCookie(name = name, value = value, domain = domain, path = "/", hostOnly = false)
        }
    }
}
