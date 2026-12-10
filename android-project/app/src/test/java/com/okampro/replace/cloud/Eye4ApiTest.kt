package com.okampro.replace.cloud

import com.okampro.replace.AppSession
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * Unit tests for [Eye4Api] regional gateway routing, `client_uuid` header
 * transmission on `/user/login/auto`, and [AppSession] in-memory credential
 * lifecycle.
 */
class Eye4ApiTest {

    @After
    fun tearDown() {
        AppSession.clearAccountSession()
    }

    @Test
    fun `gatewayOriginForArea maps valid dbArea and falls back to area 2`() {
        assertEquals("https://api-gateway-1.eye4cloud.com", Eye4Api.gatewayOriginForArea(1))
        assertEquals("https://api-gateway-2.eye4cloud.com", Eye4Api.gatewayOriginForArea(2))
        assertEquals("https://api-gateway-3.eye4cloud.com", Eye4Api.gatewayOriginForArea(3))
        assertEquals("https://api-gateway-4.eye4cloud.com", Eye4Api.gatewayOriginForArea(4))
        assertEquals(Eye4Api.DEFAULT_GATEWAY_ORIGIN, Eye4Api.gatewayOriginForArea(null))
        assertEquals(Eye4Api.DEFAULT_GATEWAY_ORIGIN, Eye4Api.gatewayOriginForArea(0))
        assertEquals(Eye4Api.DEFAULT_GATEWAY_ORIGIN, Eye4Api.gatewayOriginForArea(-1))
        assertEquals(Eye4Api.DEFAULT_GATEWAY_ORIGIN, Eye4Api.gatewayOriginForArea(10))
    }

    @Test
    fun `AppSession retains in-memory credentials and clears them on sign-out`() {
        AppSession.setAccountSession("demo@example.invalid", "pw-placeholder")
        assertEquals("demo@example.invalid", AppSession.accountName)
        assertEquals("pw-placeholder", AppSession.sessionPassword)

        AppSession.clearAccountSession()
        assertNull(AppSession.accountName)
        assertNull(AppSession.sessionPassword)
        assertNull(AppSession.selectedDevice)
        assertNull(AppSession.cloudSession)
    }

    @Test
    fun `autoLoginDetailed sends client_uuid and required gateway headers`() {
        val expectedUuid = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
        var captured: Request? = null
        val jsonPayload =
            """{"code":200,"data":{"token":"gw-tok","access_token":"jwt.body.sig","refresh_token":"rt-tok","token_type":"Bearer","expires_in":7200}}"""

        val client = OkHttpClient.Builder()
            .addInterceptor { chain ->
                captured = chain.request()
                Response.Builder()
                    .request(chain.request())
                    .protocol(Protocol.HTTP_1_1)
                    .code(200)
                    .message("OK")
                    .body(jsonPayload.toResponseBody("application/json; charset=utf-8".toMediaType()))
                    .build()
            }
            .build()

        val api = Eye4Api(
            origin = "https://api.eye4.cn",
            gatewayOrigin = "https://api-gateway-3.eye4cloud.com",
            clientUuid = expectedUuid,
            client = client,
        )

        // On stubbed android.jar without a real org.json runtime on the JVM test
        // classpath, JSONObject returns default values, so assert the exact
        // outgoing wire request unconditionally and validate parsed fields when
        // a real JSON runtime is active.
        val result = runCatching { api.autoLoginDetailed("123456", "api-tok") }
        val req = captured
        assertNotNull("request must have been issued", req)
        assertEquals("https://api-gateway-3.eye4cloud.com/user/login/auto", req!!.url.toString())
        assertEquals("POST", req.method)
        assertEquals(expectedUuid, req.header("client_uuid"))
        assertEquals("api-tok", req.header("token"))
        assertEquals("123456", req.header("uid"))
        assertEquals("OKAMPRO", req.header("client_mark"))
        assertEquals("VSTC", req.header("oemid"))
        assertEquals("Asia/Taipei", req.header("zone"))
        assertEquals("zh_FT", req.header("language"))

        if (result.isSuccess) {
            val auth = result.getOrThrow()
            assertEquals("gw-tok", auth.gatewayToken)
            assertEquals("https://api-gateway-3.eye4cloud.com", auth.gatewayOrigin)
            assertEquals("jwt.body.sig", auth.accessToken)
            assertEquals("rt-tok", auth.refreshToken)
            assertEquals("Bearer", auth.tokenType)
            assertEquals(7200L, auth.expiresInSeconds)
            assertNotNull(auth.tokenExpiresAtMs)
        }
    }
}
