package com.okampro.replace.cloud

import android.content.Context
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.MediaType.Companion.toMediaType
import org.json.JSONObject
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * Cloud video ("UCS") client — the vendor app's cloud *video* service.
 *
 * Why this is separate from [CloudEventRepository]
 * -----------------------------------------------
 * The event API (`deviceEventMsg/log/findByTimeZoneP` -- the `P` suffix is part
 * of the name, corrected 2026-09-25) returns **only a 640x360 JPEG cover** per
 * event. Verified over 86 events across three days: the payload carries exactly
 * `action, cover, did, electricity, time` and nothing resembling a video.
 * (`fileid` is NOT one of them -- corrected 2026-09-25; it is a request field
 * of /push/fileid, and no cached event payload has it. See
 * docs/CLOUD_VIDEO_UCS_RESEARCH.md 2.1.)
 * The clips the vendor app plays live behind a different
 * service, `/UCS/video/<endpoint>`, on a different host.
 *
 * What is confirmed
 * -----------------
 *  * **Host**: `region.eye4cloud.com`. Of the candidates probed this is the only one
 *    that recognises the routes -- it answers `{"code":10001,"msg":"参数缺失"}`
 *    (missing parameter) rather than `30002 未知路由` or `Invalid Path`. The
 *    others, and the fact that `video.eye4.cn` is an OSS bucket rather than an
 *    API, are recorded in docs/CLOUD_VIDEO_UCS_RESEARCH.md 2.4.
 *  * **Auth**: the ordinary session token works here, passed in the `token`
 *    header. Every other placement (Bearer, `ucs-token`, `access_token`, query
 *    string) is rejected with `鉴权失败`, so this is not a guess.
 *  * **Format**: JSON request bodies. Sending form data gets
 *    `Unexpected token 'd', "did=" + <the 4-char device prefix> ...` is not valid
 *  * **Playback**: HLS. The app carries `/UCS/video/m3u8` and `m3u8File`
 *    alongside `getURL`, which is why the build now includes media3's hls
 *    module rather than only the base player.
 *
 * What is NOT confirmed — read this before debugging anything
 * -----------------------------------------------------------
 * **The request parameters.** Everything tried so far is rejected as incomplete,
 * including one body carrying thirty plausible field names at once. See
 * [UcsParams] for the isolated list, docs/CLOUD_VIDEO_UCS_RESEARCH.md 3 for
 * everything already ruled out, and `research/cloud-ucs/` for the probe scripts.
 *
 * Until a real request is captured from the vendor app, [queryTimeline] and
 * [resolvePlayUrl] will fail with `参数缺失`. That is expected, and it is the
 * only reason this feature cannot be finished yet: the routes, the host
 * and the auth are all established, so the captured request changes [UcsParams]
 * and nothing else.
 */
class CloudVideoRepository(
    private val ucsOrigin: String = UcsParams.ORIGIN,
    private val api: Eye4Api = Eye4Api(),
) {
    constructor(context: Context, ucsOrigin: String = UcsParams.ORIGIN) : this(
        ucsOrigin = ucsOrigin,
        api = Eye4Api(context.applicationContext),
    )

    companion object {
        const val TAG = "CloudVideo"
        private val JSON = "application/json; charset=utf-8".toMediaType()
    }

    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .addInterceptor { chain ->
            chain.proceed(chain.request().newBuilder()
                .header("User-Agent", "Dart/3.3 (dart:io)").build())
        }
        .build()

    private fun authHeaders(session: Eye4Api.Session): Map<String, String> =
        Eye4Api.CLIENT_HEADERS + mapOf(
            "token" to session.gatewayToken,
            "uid" to session.userId,
            "client_uuid" to api.clientUuid,
        )

    private fun postJson(url: String, headers: Map<String, String>,
                         body: JSONObject): JSONObject {
        val request = Request.Builder()
            .url(url)
            .header("Accept", "application/json")
            .apply { headers.forEach { (k, v) -> header(k, v) } }
            .post(body.toString().toRequestBody(JSON))
            .build()
        client.newCall(request).execute().use { response ->
            val raw = response.body?.string().orEmpty()
            Log.i(TAG, "POST ${request.url} -> http=${response.code} bytes=${raw.length}")
            check(response.isSuccessful) { "UCS request failed (HTTP ${response.code})" }
            val json = JSONObject(raw)
            val code = json.optInt("code", -1)
            // 10001 is the "parameters missing" the whole feature is waiting on.
            // Surfacing it by name beats a generic failure, because it is the
            // difference between "the capture has not happened yet" and a bug.
            if (code == 10001) {
                throw UcsParamsMissingException(
                    "UCS rejected the request as incomplete (code 10001). The " +
                        "parameter names in UcsParams are still unconfirmed -- " +
                        "capture the vendor app's request first.")
            }
            check(code in listOf(0, 200)) { "UCS rejected the request (code $code)" }
            return json
        }
    }

    /** One day's cloud video clips for a device. */
    suspend fun queryTimeline(username: String, password: String,
                              did: String, date: String): List<CloudVideoClip> =
        withContext(Dispatchers.IO) {
            val session = api.login(username, password)
            val json = postJson(
                "$ucsOrigin${UcsParams.PATH_TIMELINES}",
                authHeaders(session),
                UcsParams.timelineBody(did, date),
            )
            parseClips(json)
        }

    /** A playable URL for one clip. The vendor separates this from the timeline,
     *  which is the usual shape when the URL is signed and short-lived. */
    suspend fun resolvePlayUrl(username: String, password: String,
                               did: String, clip: CloudVideoClip): String? =
        withContext(Dispatchers.IO) {
            val session = api.login(username, password)
            val json = postJson(
                "$ucsOrigin${UcsParams.PATH_GET_URL}",
                authHeaders(session),
                UcsParams.playUrlBody(did, clip),
            )
            json.optJSONObject("data")?.let { d ->
                sequenceOf("videoUrl", "url", "m3u8Url", "playUrl")
                    .map { d.optString(it) }
                    .firstOrNull { it.isNotEmpty() }
            }
        }

    /** Download a clip to [dest]. Returns the byte count. */
    fun download(url: String, dest: File): Long {
        val request = Request.Builder().url(url).build()
        client.newCall(request).execute().use { response ->
            check(response.isSuccessful) { "download failed (HTTP ${response.code})" }
            val body = response.body ?: error("download had no body")
            dest.parentFile?.mkdirs()
            dest.outputStream().use { out -> body.byteStream().copyTo(out) }
            return dest.length()
        }
    }

    private fun parseClips(json: JSONObject): List<CloudVideoClip> {
        // The response shape is unconfirmed too, so accept the obvious nestings
        // rather than committing to one: `data` as an array, or `data.list`.
        val data = json.optJSONObject("data")
        val array = json.optJSONArray("data")
            ?: data?.optJSONArray("list")
            ?: data?.optJSONArray("rows")
            ?: return emptyList()
        val out = mutableListOf<CloudVideoClip>()
        for (i in 0 until array.length()) {
            val o = array.optJSONObject(i) ?: continue
            out += CloudVideoClip(
                fileId = o.optString("fileId").ifEmpty { o.optString("fileid") },
                startTime = o.optLong("startTime", o.optLong("time", 0L)),
                durationSeconds = o.optInt("duration", o.optInt("videoDuration", 0)),
                coverUrl = o.optString("cover").ifEmpty { o.optString("coverUrl") },
            )
        }
        return out.sortedByDescending { it.startTime }
    }
}

/** One cloud video clip. */
data class CloudVideoClip(
    val fileId: String,
    val startTime: Long,
    val durationSeconds: Int,
    val coverUrl: String,
) {
    val hasDuration: Boolean get() = durationSeconds > 0
}

/** Raised when UCS answers 10001 -- the parameter names are not yet confirmed. */
class UcsParamsMissingException(message: String) : IllegalStateException(message)

/**
 * **The one unverified part of the cloud video feature.**
 *
 * `region.eye4cloud.com` accepts our session token and recognises every path
 * below -- it answers `10001 参数缺失` (missing parameter) rather than
 * `30002 未知路由`. So the host, the route, the auth header and the JSON body
 * format are all established. Only the field *names* are not.
 *
 * Already ruled out (tried individually and all at once, in JSON, query and
 * form): `did`, `uid`, `vuid`, `deviceId`, `device_id`, `date`, `day`, `time`,
 * `startTime`, `endTime`, `start_time`, `end_time`, `beginTime`, `channel`,
 * `chn`, `channelId`, `timeZone`, `tz`, `zone`, `page`, `pageNum`, `pageSize`,
 * `index`, `count`, `type`, `videoType`, `streamType`, `language`.
 *
 * The names below are the best candidates from the vendor app's strings. When
 * the captured request arrives, **this object is the only thing that changes** --
 * everything else in [CloudVideoRepository] works off it.
 */
object UcsParams {
    /** The only host of seven that recognises the routes. */
    const val ORIGIN = "https://region.eye4cloud.com"

    const val PATH_TIMELINE_SUMMARY = "/UCS/video/summaryl"
    const val PATH_TIMELINES = "/UCS/video/timelines"
    const val PATH_GET_URL = "/UCS/video/getURL"
    const val PATH_M3U8 = "/UCS/video/m3u8"

    /** Candidate field names. UNCONFIRMED. */
    private const val F_DEVICE = "did"
    private const val F_DATE = "date"
    private const val F_FILE = "fileId"
    private const val F_CHANNEL = "channel"
    private const val F_TIMEZONE = "timeZone"

    fun timelineBody(did: String, date: String): JSONObject = JSONObject()
        .put(F_DEVICE, did)
        .put(F_DATE, date)
        .put(F_CHANNEL, 0)
        .put(F_TIMEZONE, "Asia/Taipei")

    fun summaryBody(did: String, date: String): JSONObject = JSONObject()
        .put(F_DEVICE, did)
        .put(F_DATE, date)
        .put(F_TIMEZONE, "Asia/Taipei")

    fun playUrlBody(did: String, clip: CloudVideoClip): JSONObject = JSONObject()
        .put(F_DEVICE, did)
        .put(F_FILE, clip.fileId)
}
