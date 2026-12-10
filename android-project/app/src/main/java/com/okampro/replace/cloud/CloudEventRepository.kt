package com.okampro.replace.cloud

import android.content.Context
import android.util.Log
import com.okampro.replace.AppSession
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class CloudEvent(
    val epochSec: Long,
    val did: String,
    val type: String,
    val action: String,
    val coverUrl: String,
    val payloadCover: String?,
    val raw: JSONObject,
)

data class CloudDaySummary(
    val date: String,
    val count: Int,
)

/**
 * 雲端門鈴快照（事件）與每日摘要。
 *
 * 實測定案流程（docs/CLOUD_PHOTO_DOWNLOAD.md §8.11）：
 *   登入(api.eye4.cn) → gateway token(api-gateway-2.eye4cloud.com /user/login/auto)
 *   → /deviceEventMsg/summary/findByTimeZone/user
 *   → /deviceEventMsg/log/findByTimeZone  (POST {did,date,timeZone:"Asia/Taipei"})
 *
 * 雲端只有 640×360 縮圖快照（`cover`）；更高解析度原圖在相機 SD 卡（P2P），不在雲端。
 */
class CloudEventRepository(
    private val gatewayOrigin: String? = null,
    private val api: Eye4Api = Eye4Api(gatewayOrigin = gatewayOrigin),
) {
    constructor(context: Context) : this(
        gatewayOrigin = null,
        api = Eye4Api(context.applicationContext),
    )

    companion object {
        const val TAG = "CloudEvents"
        private val JSON = "application/json; charset=utf-8".toMediaType()
    }

    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .addInterceptor { chain ->
            chain.proceed(chain.request().newBuilder().header("User-Agent", "Dart/3.3 (dart:io)").build())
        }
        .build()

    private fun login(username: String, password: String): Eye4Api.Session =
        api.login(username, password).also { AppSession.cloudSession = it }

    private fun authHeaders(session: Eye4Api.Session): Map<String, String> =
        Eye4Api.CLIENT_HEADERS + mapOf(
            "token" to session.gatewayToken,
            "uid" to session.userId,
            "client_uuid" to api.clientUuid,
        )

    private fun gatewayFor(session: Eye4Api.Session): String =
        gatewayOrigin ?: session.gatewayOrigin

    private fun postJson(url: String, headers: Map<String, String>, body: JSONObject): JSONObject? {
        val request = Request.Builder()
            .url(url)
            .header("Accept", "application/json")
            .apply { headers.forEach { (k, v) -> header(k, v) } }
            .post(body.toString().toRequestBody(JSON))
            .build()
        client.newCall(request).execute().use { response ->
            val raw = response.body?.string().orEmpty()
            Log.i(TAG, "POST ${request.url} -> http=${response.code} bytes=${raw.length}")
            check(response.isSuccessful) { "Cloud request failed (HTTP ${response.code})" }
            val json = JSONObject(raw)
            check(!json.has("code") || json.optInt("code") in listOf(0, 200)) { "Cloud request rejected" }
            return json
        }
    }

    /** 每日事件數摘要。 */
    suspend fun querySummaries(username: String, password: String): List<CloudDaySummary> =
        withContext(Dispatchers.IO) {
            val session = login(username, password)
            val json = postJson(
                "${gatewayFor(session)}/deviceEventMsg/summary/findByTimeZone/user",
                authHeaders(session),
                JSONObject().put("timeZone", "Asia/Taipei"),
            ) ?: return@withContext emptyList()

            val data = json.optJSONArray("data") ?: return@withContext emptyList()
            val out = mutableListOf<CloudDaySummary>()
            for (i in 0 until data.length()) {
                val item = data.optJSONObject(i) ?: continue
                val summary = item.optJSONArray("summary") ?: continue
                for (j in 0 until summary.length()) {
                    val day = summary.optJSONObject(j) ?: continue
                    val date = day.optString("date")
                    if (date.isNotEmpty()) out += CloudDaySummary(date, day.optInt("count", 0))
                }
            }
            out.sortedByDescending { it.date }
        }

    /** 某天的門鈴快照事件（含 cover 縮圖 URL）。 */
    suspend fun queryEvents(username: String, password: String, did: String, date: String): List<CloudEvent> =
        withContext(Dispatchers.IO) {
            val session = login(username, password)
            val body = JSONObject()
                .put("did", did)
                .put("date", toDash(date))
                .put("timeZone", "Asia/Taipei")
            val json = postJson(
                "${gatewayFor(session)}/deviceEventMsg/log/findByTimeZone",
                authHeaders(session),
                body,
            ) ?: return@withContext emptyList()

            val data = json.optJSONArray("data") ?: return@withContext emptyList()
            val out = mutableListOf<CloudEvent>()
            for (i in 0 until data.length()) {
                val obj = data.optJSONObject(i) ?: continue
                val didValue = obj.optString("uid").ifEmpty { obj.optString("did") }
                val cover = obj.optString("cover")
                var payloadCover: String? = null
                runCatching {
                    val payload = obj.optString("payload")
                    if (payload.isNotEmpty()) {
                        payloadCover = JSONObject(payload).optString("cover").takeIf { it.isNotEmpty() }
                    }
                }
                val epoch = obj.optLong("date", 0L).let { if (it > 1_000_000_000L) it else 0L }
                out += CloudEvent(
                    epochSec = epoch,
                    did = didValue,
                    type = obj.optString("type"),
                    action = obj.optString("action"),
                    coverUrl = cover,
                    payloadCover = payloadCover,
                    raw = obj,
                )
            }
            out
        }

    private fun toDash(date: String): String {
        if (date.contains("-")) return date
        if (date.length == 8) return "${date.substring(0, 4)}-${date.substring(4, 6)}-${date.substring(6, 8)}"
        return date
    }
}
