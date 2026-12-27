package com.uestc.energymonitor.core.network

import com.uestc.energymonitor.data.model.EnergyQueryResult
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject

class SessionExpiredException(message: String) : Exception(message)
open class QueryException(message: String) : Exception(message)
class TransientQueryException(message: String) : QueryException(message)

object UestcEnergyApi {
    const val BEDROOM_URL = "https://online.uestc.edu.cn/site/bedroom"
    private const val REFERER = "https://online.uestc.edu.cn/page/"
    private val MONEY_KEYS = listOf(
        "syje", "剩余金额", "余额", "balance", "ye", "money", "amount", "remain", "surplus"
    )
    private val KWH_KEYS = listOf("sydl", "剩余电量", "余量", "kwh")

    internal fun collectNumbers(
        obj: JSONObject,
        prefix: String = "",
        out: MutableList<Triple<String, String, Double>> = mutableListOf(),
    ): List<Triple<String, String, Double>> {
        val keys = obj.keys()
        while (keys.hasNext()) {
            val key = keys.next()
            val value = obj.opt(key) ?: continue
            val path = if (prefix.isEmpty()) key else "$prefix.$key"
            when (value) {
                is JSONObject -> collectNumbers(value, path, out)
                is Number -> out.add(Triple(path, key, value.toDouble()))
                is String -> {
                    val trimmed = value.trim()
                    val num = trimmed.toDoubleOrNull()
                    if (num != null && trimmed.replace(".", "").removePrefix("-").all { it.isDigit() }) {
                        out.add(Triple(path, key, num))
                    }
                }
            }
        }
        return out
    }

    internal fun pick(data: JSONObject, keys: List<String>): Pair<String?, Double?> {
        val numbers = collectNumbers(data)
        for (key in keys) {
            for ((path, name, value) in numbers) {
                if (name.equals(key, ignoreCase = true)) return path to value
            }
        }
        for (key in keys) {
            for ((path, name, value) in numbers) {
                if (name.lowercase().contains(key.lowercase())) return path to value
            }
        }
        return null to null
    }

    internal fun unwrap(payload: Any?): JSONObject? {
        if (payload is JSONObject) return payload
        if (payload is String) {
            val start = payload.indexOf('{')
            val end = payload.lastIndexOf('}')
            if (start in 0 until end) {
                return runCatching { JSONObject(payload.substring(start, end + 1)) }.getOrNull()
            }
        }
        return null
    }

    internal fun businessMessage(payload: Any?): String {
        if (payload !is String) return ""
        val message = payload.trim()
        if (message.isEmpty() || message.startsWith("http://") || message.startsWith("https://")) {
            return ""
        }
        if ('{' in message && '}' in message) return ""
        if ("住宿信息不存在" in message) {
            throw TransientQueryException(
                "$message。请先登录“云中成电”首页确认寝室电费卡片是否可见；若官网同样不显示，请向学校核对住宿绑定"
            )
        }
        if (message == "失败") {
            throw TransientQueryException(
                "学校电表接口返回“失败”。请登录“云中成电”确认右上角个人卡片是否能显示寝室电费（部分研究生公寓或未同步映射的宿舍可能暂不支持）"
            )
        }
        return message
    }

    private fun buildRequest(url: String): Request =
        Request.Builder()
            .url(url)
            .header("User-Agent", UestcAuth.USER_AGENT)
            .header("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.8")
            .header("Referer", REFERER)
            .header("Accept", "application/json, text/plain, */*")
            .get()
            .build()

    private fun once(client: OkHttpClient, bedroomUrl: String): Pair<JSONObject?, String> {
        val (statusCode, rawBody) = client.newCall(buildRequest(bedroomUrl)).execute().use { resp ->
            resp.code to (resp.body?.string() ?: "")
        }
        val body = runCatching { JSONObject(rawBody) }.getOrNull()
            ?: throw QueryException("电费接口返回非 JSON（HTTP $statusCode）")
        val code = body.optInt("e", 0)
        if (code == 401) throw SessionExpiredException("登录已过期")
        if (code != 0) throw QueryException("电费接口失败：${body.optString("m")}")

        val rawData = body.opt("d")
        val data = unwrap(rawData)
        if (data == null) {
            if (rawData is String) {
                val msg = rawData.trim()
                if (msg.startsWith("http://") || msg.startsWith("https://")) {
                    return null to msg
                }
                val biz = businessMessage(rawData)
                if (biz.isNotEmpty()) throw QueryException(biz)
            }
            throw QueryException("无法解析电费响应")
        }
        val hasMoney = pick(data, MONEY_KEYS).second != null || pick(data, KWH_KEYS).second != null
        if (hasMoney) return data to ""
        val signed = data.optString("url", "").trim()
        if (signed.isNotEmpty()) return null to signed
        throw QueryException("电费接口未返回余额字段")
    }

    fun query(
        client: OkHttpClient,
        retryWindowSeconds: Double = 60.0,
        bedroomUrl: String = BEDROOM_URL,
        sleeper: (Long) -> Unit = { Thread.sleep(it) },
    ): EnergyQueryResult {
        var data: JSONObject? = null
        var signed = ""
        var source = "direct"
        var transientErr: TransientQueryException? = null
        var attempts = 0
        var retryDelayMs = 2000L
        val deadlineMs = System.currentTimeMillis() + (retryWindowSeconds.coerceAtLeast(1.0) * 1000).toLong()

        while (System.currentTimeMillis() < deadlineMs) {
            attempts++
            try {
                val (d, s) = once(client, bedroomUrl)
                data = d
                signed = s
            } catch (exc: TransientQueryException) {
                transientErr = exc
                val remaining = deadlineMs - System.currentTimeMillis()
                if (remaining <= 0L) break
                sleeper(minOf(retryDelayMs, remaining))
                retryDelayMs = minOf((retryDelayMs * 1.5).toLong(), 15_000L)
                continue
            }
            if (data != null || signed.isNotEmpty()) break
        }

        if (data == null && signed.isNotEmpty()) {
            source = "proxy"
            val proxyJson = runCatching {
                client.newCall(buildRequest(signed)).execute().use { resp ->
                    JSONObject(resp.body?.string() ?: "")
                }
            }.getOrNull()
            var inner: Any? = proxyJson
            if (proxyJson != null && proxyJson.has("d") && proxyJson.has("e")) {
                if (proxyJson.optInt("e", 0) != 0) {
                    throw QueryException("签名代理返回失败：${proxyJson.optString("m")}")
                }
                inner = proxyJson.opt("d")
            }
            val biz = businessMessage(inner)
            if (biz.isNotEmpty()) throw QueryException(biz)
            val unwrapped = unwrap(inner)
            if (unwrapped != null && pick(unwrapped, MONEY_KEYS).second != null) {
                data = unwrapped
            }
        }

        val finalData = data ?: run {
            transientErr?.let { throw QueryException("${it.message}（本轮已重试 $attempts 次）") }
            throw QueryException("电费接口连续返回降级响应，未能取到余额")
        }

        val retcode = finalData.opt("retcode")
        if (retcode != null && retcode !== JSONObject.NULL && retcode.toString() != "0") {
            throw QueryException("电费接口失败：${finalData.optString("msg")}")
        }

        val (path, balance) = pick(finalData, MONEY_KEYS)
        if (balance == null || path == null) throw QueryException("响应里找不到余额字段")
        val (_, kwh) = pick(finalData, KWH_KEYS)
        val room = finalData.optString("fjh").ifBlank { finalData.optString("roomName") }.ifBlank { null }
        val meter = finalData.optString("dffjbh").ifBlank { finalData.optString("roomName") }.ifBlank { null }
        return EnergyQueryResult(
            balance = balance,
            kwh = kwh,
            room = room,
            meter = meter,
            field = path,
            source = source,
        )
    }
}
