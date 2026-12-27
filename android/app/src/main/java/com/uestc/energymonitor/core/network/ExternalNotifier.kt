package com.uestc.energymonitor.core.network

import com.uestc.energymonitor.data.model.ChannelType
import com.uestc.energymonitor.data.model.NotifyChannel
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class NotifyResult(val ok: Boolean, val detail: String)

object ExternalNotifier {
    private val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()
    private val SCTP_REGEX = Regex("^sctp(\\d+)t", RegexOption.IGNORE_CASE)

    private val defaultClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(20, TimeUnit.SECONDS)
            .writeTimeout(15, TimeUnit.SECONDS)
            .build()
    }

    fun send(
        channel: NotifyChannel,
        title: String,
        body: String,
        client: OkHttpClient = defaultClient,
    ): NotifyResult = runCatching {
        when (channel.type) {
            ChannelType.SERVERCHAN -> sendServerChan(channel, title, body, client)
            ChannelType.PUSHPLUS -> sendPushPlus(channel, title, body, client)
            ChannelType.WECOM -> sendWeCom(channel, title, body, client)
            ChannelType.WEBHOOK -> sendWebhook(channel, title, body, client)
        }
    }.getOrElse { exc ->
        NotifyResult(false, exc.message ?: exc.javaClass.simpleName)
    }

    internal fun serverChanUrl(sendKey: String): String {
        val m = SCTP_REGEX.find(sendKey.trim())
        return if (m != null) {
            "https://${m.groupValues[1]}.push.ft07.com/send/${sendKey.trim()}.send"
        } else {
            "https://sctapi.ftqq.com/${sendKey.trim()}.send"
        }
    }

    private fun sendServerChan(
        ch: NotifyChannel,
        title: String,
        body: String,
        client: OkHttpClient,
    ): NotifyResult {
        val key = ch.sendKey.trim()
        if (key.isEmpty()) return NotifyResult(false, "未配置 SendKey")
        val payload = JSONObject().apply {
            put("title", title)
            put("desp", body)
        }.toString()
        val req = Request.Builder()
            .url(serverChanUrl(key))
            .post(payload.toRequestBody(JSON_MEDIA))
            .build()
        return client.newCall(req).execute().use { resp ->
            val text = resp.body?.string() ?: ""
            val json = runCatching { JSONObject(text) }.getOrNull()
            val ok = resp.isSuccessful && (json == null || json.optInt("code", 0) == 0)
            NotifyResult(ok, if (ok) "HTTP ${resp.code}" else "HTTP ${resp.code} ${text.take(120)}")
        }
    }

    private fun sendPushPlus(
        ch: NotifyChannel,
        title: String,
        body: String,
        client: OkHttpClient,
    ): NotifyResult {
        val token = ch.token.trim()
        if (token.isEmpty()) return NotifyResult(false, "未配置 PushPlus Token")
        val payload = JSONObject().apply {
            put("token", token)
            put("title", title)
            put("content", body.replace("\n", "<br>"))
            put("template", "html")
            if (ch.topic.isNotBlank()) put("topic", ch.topic.trim())
        }.toString()
        val req = Request.Builder()
            .url("https://www.pushplus.plus/send")
            .post(payload.toRequestBody(JSON_MEDIA))
            .build()
        return client.newCall(req).execute().use { resp ->
            val text = resp.body?.string() ?: ""
            val json = runCatching { JSONObject(text) }.getOrNull()
            val ok = resp.isSuccessful && (json?.optInt("code", 200) == 200)
            NotifyResult(ok, if (ok) "HTTP ${resp.code}" else "HTTP ${resp.code} ${text.take(120)}")
        }
    }

    internal fun weComUrl(raw: String): String {
        val trimmed = raw.trim()
        return if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
            trimmed
        } else {
            "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=$trimmed"
        }
    }

    private fun sendWeCom(
        ch: NotifyChannel,
        title: String,
        body: String,
        client: OkHttpClient,
    ): NotifyResult {
        val raw = ch.webhookUrl.trim()
        if (raw.isEmpty()) return NotifyResult(false, "未配置企业微信 Webhook 或 key")
        val payload = JSONObject().apply {
            put("msgtype", "text")
            put("text", JSONObject().apply { put("content", "$title\n$body") })
        }.toString()
        val req = Request.Builder()
            .url(weComUrl(raw))
            .post(payload.toRequestBody(JSON_MEDIA))
            .build()
        return client.newCall(req).execute().use { resp ->
            val text = resp.body?.string() ?: ""
            val json = runCatching { JSONObject(text) }.getOrNull()
            val ok = resp.isSuccessful && (json?.optInt("errcode", 0) == 0)
            NotifyResult(ok, if (ok) "HTTP ${resp.code}" else "HTTP ${resp.code} ${text.take(120)}")
        }
    }

    private fun jsonEscape(value: String): String {
        val quoted = JSONObject.quote(value)
        return if (quoted.length >= 2) quoted.substring(1, quoted.length - 1) else value
    }

    private fun sendWebhook(
        ch: NotifyChannel,
        title: String,
        body: String,
        client: OkHttpClient,
    ): NotifyResult {
        val url = ch.webhookUrl.trim()
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            return NotifyResult(false, "Webhook URL 必须以 http:// 或 https:// 开头")
        }
        val payload = if (ch.bodyTemplate.isBlank()) {
            JSONObject().apply {
                put("title", title)
                put("body", body)
                put("content", "$title\n$body")
                put("text", "$title\n$body")
            }.toString()
        } else {
            ch.bodyTemplate
                .replace("{title}", jsonEscape(title))
                .replace("{body}", jsonEscape(body))
        }
        val reqBuilder = Request.Builder().url(url)
        if (ch.headersJson.isNotBlank()) {
            val hObj = runCatching { JSONObject(ch.headersJson) }.getOrNull()
                ?: return NotifyResult(false, "自定义请求头不是合法 JSON 对象")
            val keys = hObj.keys()
            while (keys.hasNext()) {
                val k = keys.next()
                reqBuilder.header(k, hObj.optString(k))
            }
        }
        val reqBody = payload.toRequestBody(JSON_MEDIA)
        if (ch.method.equals("PUT", ignoreCase = true)) {
            reqBuilder.put(reqBody)
        } else {
            reqBuilder.post(reqBody)
        }
        return client.newCall(reqBuilder.build()).execute().use { resp ->
            val text = resp.body?.string() ?: ""
            NotifyResult(
                resp.isSuccessful,
                if (resp.isSuccessful) "HTTP ${resp.code}" else "HTTP ${resp.code} ${text.take(120)}",
            )
        }
    }
}
