package com.uestc.energymonitor

import com.uestc.energymonitor.core.monitor.AlertPolicy
import com.uestc.energymonitor.core.network.ExternalNotifier
import com.uestc.energymonitor.data.model.AppSettings
import com.uestc.energymonitor.data.model.ChannelType
import com.uestc.energymonitor.data.model.HistoryRange
import com.uestc.energymonitor.data.model.NotifyChannel
import com.uestc.energymonitor.data.model.Reading
import com.uestc.energymonitor.data.model.UserProfile
import com.uestc.energymonitor.data.storage.HistoryAnalyzer
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneOffset
import java.time.ZonedDateTime

class HistoryAndPolicyTest {

    @Test
    fun analyzerDetectsRechargeJumpAndEstimatesDailyUsage() {
        val zone = ZoneOffset.ofHours(8)
        val day0 = ZonedDateTime.of(2026, 12, 20, 8, 0, 0, 0, zone).toEpochSecond()
        val points = listOf(
            Reading(day0, balance = 30.0, kwh = 50.0, room = "5-302"),
            Reading(day0 + 86400L, balance = 24.0, kwh = 40.0, room = "5-302"),
            Reading(day0 + 86400L + 3600L, balance = 124.0, kwh = 200.0, room = "5-302"), // 充值 +100
            Reading(day0 + 2 * 86400L + 3600L, balance = 118.0, kwh = 190.0, room = "5-302"),
        )
        val analysis = HistoryAnalyzer.analyze(
            userId = "u1",
            allPoints = points,
            thresholdYuan = 20.0,
            range = HistoryRange.DAY_7,
            nowSec = day0 + 2 * 86400L + 7200L,
            zoneId = zone,
        )
        assertEquals(1, analysis.recharges.size)
        assertEquals(100.0, analysis.recharges.first().deltaYuan, 0.01)
        assertEquals(6.0, analysis.summary.avgDailyYuan!!, 0.05)
        assertEquals(10.0, analysis.summary.avgDailyKwh!!, 0.05)
        assertEquals(19.7, analysis.summary.estimatedDaysLeft!!, 0.2)
        assertEquals(16.3, analysis.summary.daysToThreshold!!, 0.2)

        val csv = HistoryAnalyzer.exportCsv("5栋302", points, zone)
        assertTrue(csv.startsWith("\uFEFF时间,寝室/账号"))
        assertTrue("124.00" in csv)
    }

    @Test
    fun quietHoursAcrossMidnightAndChannelFilteringWork() {
        val zone = ZoneOffset.ofHours(8)
        val settings = AppSettings(
            quietHoursEnabled = true,
            quietStartMinutes = 23 * 60 + 30,
            quietEndMinutes = 7 * 60 + 30,
        )
        val at2345 = ZonedDateTime.of(2026, 12, 26, 23, 45, 0, 0, zone).toEpochSecond()
        val at0300 = ZonedDateTime.of(2026, 12, 27, 3, 0, 0, 0, zone).toEpochSecond()
        val at1000 = ZonedDateTime.of(2026, 12, 27, 10, 0, 0, 0, zone).toEpochSecond()
        assertTrue(AlertPolicy.isInQuietHours(settings, at2345, zone))
        assertTrue(AlertPolicy.isInQuietHours(settings, at0300, zone))
        assertFalse(AlertPolicy.isInQuietHours(settings, at1000, zone))

        assertTrue(AlertPolicy.isWithinCooldown(1000L, 1000L + 3600L, 12.0))
        assertFalse(AlertPolicy.isWithinCooldown(1000L, 1000L + 13 * 3600L, 12.0))

        val chA = NotifyChannel(tag = "dorm", type = ChannelType.PUSHPLUS, enabled = true, token = "t")
        val chB = NotifyChannel(tag = "self", type = ChannelType.SERVERCHAN, enabled = true, sendKey = "k")
        val user = UserProfile(name = "A", channelTags = listOf("dorm"))
        assertEquals(listOf("dorm"), AlertPolicy.pickChannels(listOf(chA, chB), user).map { it.tag })
    }

    @Test
    fun externalNotifierRoutesUrlsAndSendsWebhook() {
        assertEquals("https://sctapi.ftqq.com/SCT123.send", ExternalNotifier.serverChanUrl("SCT123"))
        assertEquals("https://42.push.ft07.com/send/sctp42tabc.send", ExternalNotifier.serverChanUrl("sctp42tabc"))
        assertEquals(
            "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=mykey",
            ExternalNotifier.weComUrl("mykey"),
        )
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setResponseCode(200).setBody("""{"ok":true}"""))
            val ch = NotifyChannel(
                tag = "hook",
                type = ChannelType.WEBHOOK,
                webhookUrl = server.url("/hook").toString(),
                headersJson = """{"X-Test":"1"}""",
                bodyTemplate = """{"t":"{title}","b":"{body}"}""",
            )
            val res = ExternalNotifier.send(ch, "标题", "正文\n第二行", OkHttpClient())
            assertTrue(res.ok)
            val recorded = server.takeRequest()
            assertEquals("1", recorded.getHeader("X-Test"))
            val body = recorded.body.readUtf8()
            assertTrue("标题" in body && "\\n第二行" in body)
        }
    }
}
