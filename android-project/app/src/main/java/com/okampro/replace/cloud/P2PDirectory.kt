package com.okampro.replace.cloud

import android.util.Log
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * Resolves the CS2/PPPP service parameter ("init string") for a camera UID.
 *
 * POST https://authentication.eye4.cn/getInitstring
 *   body: {"uid":["<first-4-chars-of-transport-uid>"]}
 *   -> ["<init-string>"]
 *
 * Virtual UIDs (e.g. "<virtual-uid>") must first be resolved to the transport
 * UID via https://vuid.eye4.cn?vuid=<virtual-uid> -> {"uid":"<transport-uid>"}.
 */
object P2PDirectory {
    private const val TAG = "Eye4Api"
    private const val ORIGIN = "https://authentication.eye4.cn"
    private const val VUID_ORIGIN = "https://vuid.eye4.cn"
    private val JSON = "application/json; charset=utf-8".toMediaType()

    private val VIRTUAL_ID_PATTERN = Regex("^[A-Za-z]+\\d{7,}.*[A-Za-z]$")

    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()

    /** Resolve a virtual UID to the transport UID used by the P2P SDK. */
    fun resolveClientId(uid: String): String {
        if (!VIRTUAL_ID_PATTERN.matches(uid)) {
            Log.i(TAG, "uid=${uid.take(4)}-**** is already a transport id (len=${uid.length})")
            return uid
        }
        val url = VUID_ORIGIN.toHttpUrlOrNull()!!.newBuilder()
            .addQueryParameter("vuid", uid)
            .build()
        val request = Request.Builder()
            .url(url)
            .header("Accept", "application/json")
            .get()
            .build()
        client.newCall(request).execute().use { response ->
            val raw = response.body?.string().orEmpty()
            Log.i(TAG, "vuid?http=${response.code} rawLen=${raw.length}")
            val json = JSONObject(raw)
            val clientId = json.optString("uid")
            require(clientId.length in 4..256) { "vuid resolution returned no transport uid" }
            Log.i(TAG, "vuid resolved: ${uid.take(4)}-**** -> ${clientId.take(4)}-**** (len=${clientId.length})")
            return clientId
        }
    }

    fun getInitString(uid: String): String {
        require(uid.length >= 4) { "camera uid is too short" }
        val body = JSONObject()
            .put("uid", JSONArray().put(uid.substring(0, 4)))
            .toString()
        val request = Request.Builder()
            .url("$ORIGIN/getInitstring")
            .header("Accept", "application/json")
            .post(body.toRequestBody(JSON))
            .build()
        client.newCall(request).execute().use { response ->
            val json = JSONArray(response.body?.string().orEmpty())
            val init = json.optString(0)
            require(init.length >= 16) { "P2P directory returned an invalid init string" }
            Log.i(TAG, "getInitstring -> init len=${init.length}")
            return init
        }
    }
}
