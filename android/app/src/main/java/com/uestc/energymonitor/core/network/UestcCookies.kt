package com.uestc.energymonitor.core.network

import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import org.json.JSONArray
import org.json.JSONObject

data class StoredCookie(
    val name: String,
    val value: String,
    val domain: String,
    val path: String = "/",
    val hostOnly: Boolean = false,
)

class InMemoryCookieJar(initial: List<StoredCookie> = emptyList()) : CookieJar {
    private val lock = Any()
    private val store = LinkedHashMap<String, StoredCookie>()

    init {
        initial.forEach { put(it) }
    }

    private fun keyOf(name: String, domain: String, path: String): String =
        "${domain.lowercase().trimStart('.')}|$path|$name"

    fun put(cookie: StoredCookie) {
        if (cookie.name.isBlank() || cookie.domain.isBlank()) return
        synchronized(lock) {
            store[keyOf(cookie.name, cookie.domain, cookie.path)] = cookie
        }
    }

    fun snapshot(): List<StoredCookie> = synchronized(lock) { store.values.toList() }

    fun hasCookie(name: String): Boolean = synchronized(lock) {
        store.values.any { it.name == name && it.value.isNotEmpty() }
    }

    fun removeByName(name: String) {
        synchronized(lock) {
            store.entries.removeIf { it.value.name == name }
        }
    }

    override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
        val now = System.currentTimeMillis()
        synchronized(lock) {
            for (c in cookies) {
                val dom = if (c.hostOnly) c.domain else ".${c.domain.trimStart('.')}"
                val k = keyOf(c.name, dom, c.path)
                if (c.expiresAt <= now || c.value.isEmpty()) {
                    store.remove(k)
                } else {
                    store[k] = StoredCookie(
                        name = c.name,
                        value = c.value,
                        domain = dom,
                        path = c.path.ifEmpty { "/" },
                        hostOnly = c.hostOnly,
                    )
                }
            }
        }
    }

    override fun loadForRequest(url: HttpUrl): List<Cookie> {
        val host = url.host.lowercase()
        val reqPath = url.encodedPath.ifEmpty { "/" }
        return synchronized(lock) {
            store.values.mapNotNull { sc ->
                if (!matchesHost(host, sc) || !matchesPath(reqPath, sc.path)) return@mapNotNull null
                val cleanDom = sc.domain.trimStart('.')
                val builder = Cookie.Builder().name(sc.name).value(sc.value).path(sc.path)
                if (sc.hostOnly) builder.hostOnlyDomain(cleanDom) else builder.domain(cleanDom)
                runCatching { builder.build() }.getOrNull()
            }
        }
    }

    private fun matchesHost(host: String, sc: StoredCookie): Boolean {
        val d = sc.domain.lowercase().trimStart('.')
        return if (sc.hostOnly) host == d else (host == d || host.endsWith(".$d"))
    }

    private fun matchesPath(reqPath: String, cookiePath: String): Boolean {
        if (cookiePath == "/" || reqPath == cookiePath) return true
        val prefix = if (cookiePath.endsWith("/")) cookiePath else "$cookiePath/"
        return reqPath.startsWith(prefix)
    }
}

object CookieCodec {
    fun encode(cookies: List<StoredCookie>): String {
        val arr = JSONArray()
        cookies.forEach { c ->
            arr.put(JSONObject().apply {
                put("name", c.name)
                put("value", c.value)
                put("domain", c.domain)
                put("path", c.path)
                put("hostOnly", c.hostOnly)
            })
        }
        return arr.toString()
    }

    fun decode(raw: String): List<StoredCookie> {
        if (raw.isBlank()) return emptyList()
        return runCatching {
            val arr = JSONArray(raw)
            (0 until arr.length()).mapNotNull { idx ->
                val o = arr.optJSONObject(idx) ?: return@mapNotNull null
                val name = o.optString("name").trim()
                val value = o.optString("value")
                val domain = o.optString("domain").trim()
                if (name.isEmpty() || domain.isEmpty()) null
                else StoredCookie(name, value, domain, o.optString("path", "/"), o.optBoolean("hostOnly", false))
            }
        }.getOrDefault(emptyList())
    }
}
