package com.uestc.energymonitor

import com.uestc.energymonitor.core.network.InMemoryCookieJar
import com.uestc.energymonitor.core.network.SessionExpiredException
import com.uestc.energymonitor.core.network.StoredCookie
import com.uestc.energymonitor.core.network.UestcAuth
import com.uestc.energymonitor.core.network.UestcEnergyApi
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class UestcEnergyApiTest {

    @Test
    fun directQueryParsesBalanceKwhRoomAndMeter() {
        MockWebServer().use { server ->
            server.enqueue(
                MockResponse().setBody(
                    """{"e":0,"m":"ok","d":{"syje":"42.65","sydl":"78.30","fjh":"5-302","dffjbh":"M105302"}}"""
                )
            )
            val client = UestcAuth.newHttpClient(InMemoryCookieJar())
            val res = UestcEnergyApi.query(client, retryWindowSeconds = 5.0, bedroomUrl = server.url("/site/bedroom").toString())
            assertEquals(42.65, res.balance, 0.001)
            assertEquals(78.30, res.kwh!!, 0.001)
            assertEquals("5-302", res.room)
            assertEquals("M105302", res.meter)
            assertEquals("direct", res.source)
        }
    }

    @Test
    fun prefixedJsonAndSignedProxyFallbackWork() {
        MockWebServer().use { server ->
            val proxyUrl = server.url("/proxy/balance").toString()
            server.enqueue(MockResponse().setBody("""{"e":0,"d":{"url":"$proxyUrl"}}"""))
            server.enqueue(MockResponse().setBody("""{"e":0,"d":"失败{\"retcode\":0,\"syje\":18.5,\"sydl\":31.2,\"fjh\":\"301\"}"}"""))
            val client = UestcAuth.newHttpClient(InMemoryCookieJar())
            val res = UestcEnergyApi.query(client, retryWindowSeconds = 5.0, bedroomUrl = server.url("/site/bedroom").toString())
            assertEquals(18.5, res.balance, 0.001)
            assertEquals(31.2, res.kwh!!, 0.001)
            assertEquals("proxy", res.source)
        }
    }

    @Test
    fun transientMissingRoomRetriesAndRecovers() {
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setBody("""{"e":0,"d":"住宿信息不存在"}"""))
            server.enqueue(MockResponse().setBody("""{"e":0,"d":"失败"}"""))
            server.enqueue(MockResponse().setBody("""{"e":0,"d":{"syje":66.0,"sydl":100.0}}"""))
            val client = UestcAuth.newHttpClient(InMemoryCookieJar())
            val res = UestcEnergyApi.query(
                client = client,
                retryWindowSeconds = 5.0,
                bedroomUrl = server.url("/site/bedroom").toString(),
                sleeper = {},
            )
            assertEquals(66.0, res.balance, 0.001)
            assertEquals(3, server.requestCount)
        }
    }

    @Test(expected = SessionExpiredException::class)
    fun code401ThrowsSessionExpired() {
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setBody("""{"e":401,"m":"unauthorized"}"""))
            val client = UestcAuth.newHttpClient(InMemoryCookieJar())
            UestcEnergyApi.query(client, retryWindowSeconds = 5.0, bedroomUrl = server.url("/site/bedroom").toString())
        }
    }

    @Test
    fun silentRenewClearsOldPortalCookieAndSavesNewOne() {
        MockWebServer().use { server ->
            val host = server.hostName
            server.enqueue(
                MockResponse()
                    .setResponseCode(200)
                    .addHeader("Set-Cookie", "${UestcAuth.PORTAL_COOKIE}=fresh_token_123; Path=/")
                    .setBody("ok")
            )
            val jar = InMemoryCookieJar(
                listOf(
                    StoredCookie(UestcAuth.PORTAL_COOKIE, "stale_token", host, "/", hostOnly = true),
                    StoredCookie("CASTGC", "tgt_valid", host, "/", hostOnly = true),
                )
            )
            val client = UestcAuth.newHttpClient(jar)
            val ok = UestcAuth.refreshPortal(client, jar, casEntryUrl = server.url("/common/actionCasLogin").toString())
            assertTrue(ok)
            val reqCookie = server.takeRequest().getHeader("Cookie").orEmpty()
            assertTrue("CASTGC=tgt_valid" in reqCookie)
            assertTrue("stale_token" !in reqCookie)
            assertTrue(jar.snapshot().any { it.name == UestcAuth.PORTAL_COOKIE && it.value == "fresh_token_123" })
        }
    }
}
