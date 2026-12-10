package com.okampro.replace.cloud

import android.content.Context
import android.util.Log
import com.okampro.replace.prefs.AppPreferences
import okhttp3.FormBody
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * Minimal client for the Eye4 cloud account flow.
 *
 * Endpoints (see docs/PROTOCOL.md §2):
 *   1. POST /user/summary              -> resolve numeric user id + regional dbArea
 *   2. GET  /login/token               -> obtain an API session token (MD5 password)
 *   3. POST /user/login/auto           -> exchange API token + client_uuid for gateway
 *                                         token & auth-center JWT (access_token/refresh_token)
 *   4. GET  /PC/device/show            -> enumerate cameras (uid + P2P password)
 *
 * Secrets are never logged. Callers are responsible for their own storage
 * hygiene.
 */
class Eye4Api(
    private val origin: String = "https://api.eye4.cn",
    private val gatewayOrigin: String? = null,
    val clientUuid: String = UUID.randomUUID().toString(),
    private val client: OkHttpClient = defaultClient(),
) {
    constructor(context: Context) : this(
        clientUuid = AppPreferences.clientUuid(context),
    )

    companion object {
        const val TAG = "Eye4Api"
        const val DEFAULT_GATEWAY_ORIGIN = "https://api-gateway-2.eye4cloud.com"
        private val VALID_DB_AREAS = 1..9

        // 實機 MITM 定案的 client 識別標頭（docs/CLOUD_PHOTO_DOWNLOAD.md §8.9）。
        // 真 App 雲端驗證用 token + client_uuid + 這些標頭，沒有 AccessKey/SecretKey。
        val CLIENT_HEADERS = mapOf(
            "client_mark" to "OKAMPRO",
            "oemid" to "VSTC",
            "client_version" to "3.0.35",
            "client_number" to "79",
            "client_type" to "1",
            "country_code" to "158",
        )

        private fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(15, TimeUnit.SECONDS)
            // 官方 App 用 Dart 的 dart:io；帶上相同 UA 以貼近官方請求。
            .addInterceptor { chain ->
                chain.proceed(chain.request().newBuilder().header("User-Agent", "Dart/3.3 (dart:io)").build())
            }
            .build()

        /**
         * Map `/user/summary`'s `dbArea` to its regional gateway origin
         * (`https://api-gateway-{dbArea}.eye4cloud.com`), matching O-KAM Pro's
         * dynamic gateway routing. Falls back to [DEFAULT_GATEWAY_ORIGIN] when
         * `dbArea` is absent or outside 1..9.
         */
        @JvmStatic
        fun gatewayOriginForArea(dbArea: Int?): String =
            if (dbArea != null && dbArea in VALID_DB_AREAS) {
                "https://api-gateway-$dbArea.eye4cloud.com"
            } else {
                DEFAULT_GATEWAY_ORIGIN
            }

        internal fun parseAccountSummary(raw: String): AccountSummary {
            val json = JSONObject(raw)
            val userId = json.opt("userid")
                ?.takeUnless { it == JSONObject.NULL }
                ?.toString()
                ?.trim()
            require(!userId.isNullOrBlank()) { "account summary omitted user id" }
            val dbArea = json.opt("dbArea")
                ?.takeUnless { it == JSONObject.NULL }
                ?.toString()
                ?.trim()
                ?.toIntOrNull()
                ?.takeIf { it in VALID_DB_AREAS }
            return AccountSummary(userId = userId, dbArea = dbArea)
        }

        internal fun parseAutoLoginResponse(
            raw: String,
            targetGatewayOrigin: String,
            nowMs: Long = System.currentTimeMillis(),
        ): GatewayAuth {
            val json = JSONObject(raw)
            if (json.has("code")) {
                val code = json.optInt("code", -1)
                if (code != 200 && code != 0) {
                    val msg = json.optString("msg").ifBlank { "code $code" }
                    throw IllegalStateException("auto-login rejected (code $code: $msg)")
                }
            }
            val data = json.optJSONObject("data")
            val gateway = data?.optString("token").orEmpty()
            require(gateway.isNotBlank()) { "auto-login omitted gateway token" }

            val accessToken = data?.optString("access_token").orEmpty().ifBlank { null }
            val refreshToken = data?.optString("refresh_token").orEmpty().ifBlank { null }
            val tokenType = data?.optString("token_type").orEmpty().ifBlank { null }
            val expiresIn = data?.optLong("expires_in", -1L)?.takeIf { it > 0L }
            val expiresAtMs = expiresIn?.let { nowMs + it * 1000L }

            return GatewayAuth(
                gatewayToken = gateway,
                gatewayOrigin = targetGatewayOrigin,
                accessToken = accessToken,
                refreshToken = refreshToken,
                tokenType = tokenType,
                expiresInSeconds = expiresIn,
                tokenExpiresAtMs = expiresAtMs,
            )
        }
    }

    data class Device(
        val uid: String,
        val nickname: String,
        val password: String,
        val model: String,
        val mode: String,
    )

    /** Result of `POST /user/summary`. */
    data class AccountSummary(
        val userId: String,
        val dbArea: Int?,
    )

    /**
     * Result of `POST /user/login/auto` — carries both the legacy gateway
     * token (`data.token`) and the newer `auth-center` JWT fields
     * (`access_token` / `refresh_token` / `token_type` / `expires_in`).
     */
    data class GatewayAuth(
        val gatewayToken: String,
        val gatewayOrigin: String,
        val accessToken: String? = null,
        val refreshToken: String? = null,
        val tokenType: String? = null,
        val expiresInSeconds: Long? = null,
        val tokenExpiresAtMs: Long? = null,
    )

    /** 完整登入態：numeric userid + api token + gateway token（含可選新版 JWT 欄位）。 */
    data class Session(
        val userId: String,
        val apiToken: String,
        val gatewayToken: String,
        val gatewayOrigin: String = DEFAULT_GATEWAY_ORIGIN,
        val dbArea: Int? = null,
        val accessToken: String? = null,
        val refreshToken: String? = null,
        val tokenType: String? = null,
        val expiresInSeconds: Long? = null,
        val tokenExpiresAtMs: Long? = null,
    )

    private fun md5Hex(value: String): String =
        MessageDigest.getInstance("MD5")
            .digest(value.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }

    /** POST /user/summary — returns the numeric account id and regional dbArea. */
    fun resolveAccountSummary(username: String): AccountSummary {
        val body = FormBody.Builder()
            .add("name", username)
            .add("oemid", "VSTC")
            .build()
        val request = Request.Builder()
            .url("$origin/user/summary")
            .header("Accept", "application/json")
            .header("client_version", "10.0.1")
            .post(body)
            .build()
        client.newCall(request).execute().use { response ->
            if (response.code in 500..599) {
                throw IllegalStateException("account summary server error (http ${response.code})")
            }
            // An unknown account answers 404. Without this check the non-JSON
            // error body would surface as a parse failure rather than as
            // "wrong credentials", and any non-2xx would be indistinguishable
            // from a real reply.
            require(response.isSuccessful) { "account not recognised (http ${response.code})" }
            val summary = parseAccountSummary(response.body?.string().orEmpty())
            Log.i(
                TAG,
                "/user/summary -> userid=${summary.userId.take(3)}*** dbArea=${summary.dbArea ?: "default"}",
            )
            return summary
        }
    }

    /** POST /user/summary — returns the numeric account id. */
    fun resolveUserId(username: String): String = resolveAccountSummary(username).userId

    private fun loginTokenForUserId(userId: String, password: String): String {
        val digest = md5Hex(password)
        val url = "$origin/login/token".toHttpUrlOrNull()!!.newBuilder()
            .addQueryParameter("userid", userId)
            .addQueryParameter("password", digest)
            .addQueryParameter("type", "PC")
            .build()
        val request = Request.Builder()
            .url(url)
            .header("Accept", "application/json")
            .header("client_version", "10.0.1")
            .get()
            .build()
        client.newCall(request).execute().use { response ->
            if (response.code in 500..599) {
                throw IllegalStateException("login server error (http ${response.code})")
            }
            require(response.isSuccessful) { "credentials rejected (http ${response.code})" }
            val json = JSONObject(response.body?.string().orEmpty())
            val token = json.optString("token")
            require(token.isNotBlank()) { "credentials rejected" }
            return token
        }
    }

    /** GET /login/token — returns the session token (not required for P2P). */
    fun loginToken(username: String, password: String): String {
        val summary = resolveAccountSummary(username)
        return loginTokenForUserId(summary.userId, password)
    }

    /**
     * POST /user/login/auto — 用 api token + `client_uuid` 換 gateway token 與新版
     * `auth-center` JWT（`access_token` / `refresh_token`）。
     *
     * 伺服器自新版 `auth-center` 上線後強制要求 `client_uuid` 標頭，未帶會回傳
     * `HTTP 200 {"msg":"参数不正确","code":10001}`。
     */
    fun autoLoginDetailed(
        userId: String,
        apiToken: String,
        targetGatewayOrigin: String = gatewayOrigin ?: DEFAULT_GATEWAY_ORIGIN,
    ): GatewayAuth {
        val body = """{"language":"zh_FT"}"""
            .toRequestBody("application/json; charset=utf-8".toMediaType())
        val request = Request.Builder()
            .url("$targetGatewayOrigin/user/login/auto")
            .header("Accept", "application/json")
            .header("token", apiToken)
            .header("uid", userId)
            .header("client_uuid", clientUuid)
            .header("zone", "Asia/Taipei")
            .header("language", "zh_FT")
            .apply { CLIENT_HEADERS.forEach { (k, v) -> header(k, v) } }
            .post(body)
            .build()
        client.newCall(request).execute().use { response ->
            if (response.code in 500..599) {
                throw IllegalStateException("auto-login server error (http ${response.code})")
            }
            require(response.isSuccessful) { "auto-login refused (http ${response.code})" }
            val auth = parseAutoLoginResponse(response.body?.string().orEmpty(), targetGatewayOrigin)
            Log.i(
                TAG,
                "/user/login/auto -> authenticated host=$targetGatewayOrigin " +
                    "hasAT=${auth.accessToken != null} hasRT=${auth.refreshToken != null}",
            )
            return auth
        }
    }

    /** POST /user/login/auto — 回傳 gateway token（向下相容包裝）。 */
    fun autoLogin(userId: String, apiToken: String): String =
        autoLoginDetailed(userId, apiToken).gatewayToken

    /** 完整登入：resolveAccountSummary → loginToken → 依 dbArea 選 gateway → autoLogin。 */
    fun login(username: String, password: String): Session {
        val summary = resolveAccountSummary(username)
        val apiToken = loginTokenForUserId(summary.userId, password)
        val resolvedGateway = gatewayOrigin ?: gatewayOriginForArea(summary.dbArea)
        val gw = autoLoginDetailed(summary.userId, apiToken, resolvedGateway)
        return Session(
            userId = summary.userId,
            apiToken = apiToken,
            gatewayToken = gw.gatewayToken,
            gatewayOrigin = gw.gatewayOrigin,
            dbArea = summary.dbArea,
            accessToken = gw.accessToken,
            refreshToken = gw.refreshToken,
            tokenType = gw.tokenType,
            expiresInSeconds = gw.expiresInSeconds,
            tokenExpiresAtMs = gw.tokenExpiresAtMs,
        )
    }

    /**
     * GET /PC/device/show — enumerates cameras.
     *
     * The current app returns a richer shape (`did`/`info.password`); this
     * client accepts both the classic flat shape and the nested one so it
     * keeps working whichever endpoint the account is served from.
     */
    fun listDevices(username: String, password: String): List<Device> {
        val userId = resolveUserId(username)
        val digest = md5Hex(password)
        val url = "$origin/PC/device/show".toHttpUrlOrNull()!!.newBuilder()
            .addQueryParameter("userid", userId)
            .addQueryParameter("pwd", digest)
            .build()
        val request = Request.Builder()
            .url(url)
            .header("Accept", "application/json")
            .header("client_version", "10.0.1")
            .get()
            .build()
        client.newCall(request).execute().use { response ->
            val raw = response.body?.string().orEmpty()
            Log.i(TAG, "/PC/device/show -> http=${response.code} bodyBytes=${raw.length}")
            if (response.code in 500..599) {
                throw IllegalStateException("device list server error (http ${response.code})")
            }
            require(response.isSuccessful) { "device list refused (http ${response.code})" }
            val json = JSONArray(raw)
            val result = ArrayList<Device>()
            for (i in 0 until json.length()) {
                val item = json.optJSONObject(i) ?: continue
                val info = item.optJSONObject("info")

                val uid = info?.optString("did").orEmpty()
                    .ifEmpty { item.optString("did").orEmpty() }
                    .ifEmpty { item.optString("uid").orEmpty() }
                val nickname = info?.optString("nickname").orEmpty()
                    .ifEmpty { item.optString("nickname").orEmpty() }
                val devicePassword = info?.optString("password").orEmpty()
                    .ifEmpty { item.optString("password").orEmpty() }
                val model = info?.optString("model").orEmpty()
                val mode = info?.optString("mode").orEmpty()

                if (uid.length in 4..256) {
                    Log.i(TAG, "device: uid=${uid.take(4)}-**** model=$model mode=$mode")
                    result += Device(
                        uid = uid,
                        nickname = nickname.ifEmpty { "camera" },
                        password = devicePassword,
                        model = model,
                        mode = mode,
                    )
                }
            }
            return result
        }
    }
}
