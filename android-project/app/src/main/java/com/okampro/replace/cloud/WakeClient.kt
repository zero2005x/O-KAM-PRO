package com.okampro.replace.cloud

import android.util.Base64
import android.util.Log
import com.okampro.replace.BuildConfig
import org.json.JSONObject
import java.io.EOFException
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import kotlin.random.Random

/**
 * Low-power doorbell wake-up via liteos-master.eye4.cn (reconstructed from the
 * vendor FlutterAppSDK `device_wakeup_server.dart`).
 *
 * Protocol: length-prefixed (4-byte big-endian) JSON over TCP. Each request is
 * signed with HMAC-SHA1 over the sorted `key+value` concatenation.
 */
object WakeClient {
    private const val TAG = "WakeClient"
    private const val HOST = "liteos-master.eye4.cn"
    private const val PORT_WIFI = 32320
    private const val PORT_MOBILE = 12320

    // Vendor-SDK wake constants, injected at build time from the gitignored
    // secrets.properties (see its .example for provenance). They are public
    // constants rather than this project's secrets, but keeping them out of the
    // source tree stops this repository from being another distribution point
    // for them and lets a vendor-side rotation be absorbed without a code edit.
    private val ACCESS_KEY: String get() = BuildConfig.WAKE_ACCESS_KEY
    private val SECRET_KEY: String get() = BuildConfig.WAKE_SECRET_KEY

    /** Trigger a wake-up and report the reported device status. */
    fun wake(did: String): String? {
        Log.i(TAG, "wake(did=${did.take(4)}-****)")
        return try {
            runForPort(PORT_WIFI, did) ?: runForPort(PORT_MOBILE, did)
        } catch (e: Exception) {
            Log.w(TAG, "wake failed: ${e.message}")
            null
        }
    }

    private fun runForPort(port: Int, did: String): String? {
        var status: String? = null
        Socket().use { dir ->
            dir.connect(InetSocketAddress(HOST, port), 5000)
            dir.soTimeout = 5000
            send(dir, sign(mapOf("event" to "getDeviceInfo", "did" to did)))
            val nodeInfo = readMessage(dir) ?: return null
            val nodeIp = nodeInfo.optString("node_ip")
            val nodePort = nodeInfo.optInt("node_port")
            if (nodeIp.isBlank() || nodePort == 0) return null
            if (!isPublicNode(nodeIp)) {
                // The wake service only ever hands out public relay nodes. An
                // address inside the phone's own network means the response was
                // tampered with, or the service is misconfigured; either way the
                // right move is to refuse rather than to probe the LAN on behalf
                // of whoever answered.
                Log.w(TAG, "refusing non-public wake node")
                return null
            }

            Socket().use { node ->
                node.connect(InetSocketAddress(nodeIp, nodePort), 5000)
                node.soTimeout = 5000
                send(node, sign(mapOf("event" to "register")))
                send(node, sign(mapOf("event" to "toDevice", "did" to did, "cmd" to "wakeup")))
                send(node, sign(mapOf("event" to "getStatus", "did" to did)))

                val deadline = System.currentTimeMillis() + 10_000
                while (System.currentTimeMillis() < deadline) {
                    val msg = readMessage(node) ?: break
                    val event = msg.optString("event")
                    val s = msg.optString("status")
                        .ifEmpty { msg.optString("deviceStatus") }
                    Log.i(TAG, "wake status event=$event status=$s")
                    if (s.isNotEmpty()) status = s
                    if (event == "online" || s == "activation") break
                }
            }
        }
        return status
    }

    private fun sign(data: Map<String, Any>): JSONObject {
        val payload = JSONObject()
        data.forEach { (k, v) -> payload.put(k, v) }
        payload.put("AccessKey", ACCESS_KEY)
        payload.put("timestamp", System.currentTimeMillis() / 1000)
        payload.put("sign", Random.nextInt(9999))

        val keys = payload.keys().asSequence()
            .filter { it != "signature" }
            .sorted()
            .toList()
        val canonical = keys.joinToString("") { key ->
            val value = payload.get(key).toString()
            key + value
        }
        val mac = Mac.getInstance("HmacSHA1")
        mac.init(SecretKeySpec(SECRET_KEY.toByteArray(Charsets.UTF_8), "HmacSHA1"))
        // android.util.Base64, not java.util.Base64: the latter is API 26 and
        // minSdk here is 24, so on Android 7.0/7.1 this line threw
        // NoClassDefFoundError. `catch (e: Exception)` in wake() does not
        // catch it -- NoClassDefFoundError is an Error -- so the app crashed
        // instead of reporting a failed wake. NO_WRAP is what matches
        // java.util.Base64.getEncoder(): standard alphabet, padding included,
        // no line breaks.
        val signature = Base64.encodeToString(
            mac.doFinal(canonical.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP)
        payload.put("signature", signature)
        return payload
    }

    /**
     * True when [host] is a routable public address.
     *
     * The wake reply carries a `node_ip` that the client then dials. Nothing in
     * the vendor protocol authenticates that field, and the HMAC key that signs
     * the *request* is a public SDK constant, so a tampered reply is not
     * far-fetched. Constraining the destination to public addresses keeps a bad
     * reply from turning the phone into a probe of whatever network it is on
     * (loopback, RFC1918, link-local, CGNAT, IPv6 unique-local).
     */
    private fun isPublicNode(host: String): Boolean {
        val address = try {
            InetAddress.getByName(host)
        } catch (e: Exception) {
            Log.w(TAG, "wake node did not resolve: ${e.javaClass.simpleName}")
            return false
        }
        return !(
            address.isLoopbackAddress ||
                address.isAnyLocalAddress ||
                address.isLinkLocalAddress ||
                address.isSiteLocalAddress ||
                address.isMulticastAddress ||
                isCarrierGradeNat(address) ||
                isUniqueLocalV6(address)
            )
    }

    /** 100.64.0.0/10 — RFC 6598, not covered by isSiteLocalAddress. */
    private fun isCarrierGradeNat(address: InetAddress): Boolean {
        val bytes = address.address
        return bytes.size == 4 &&
            (bytes[0].toInt() and 0xFF) == 100 &&
            (bytes[1].toInt() and 0xFF) in 64..127
    }

    /** fc00::/7 — IPv6 unique-local, not covered by isSiteLocalAddress. */
    private fun isUniqueLocalV6(address: InetAddress): Boolean {
        val bytes = address.address
        return bytes.size == 16 && (bytes[0].toInt() and 0xFE) == 0xFC
    }

    private fun send(socket: Socket, json: JSONObject) {        val body = json.toString().toByteArray(Charsets.UTF_8)
        val out = ByteArray(4 + body.size)
        out[0] = ((body.size shr 24) and 0xFF).toByte()
        out[1] = ((body.size shr 16) and 0xFF).toByte()
        out[2] = ((body.size shr 8) and 0xFF).toByte()
        out[3] = (body.size and 0xFF).toByte()
        System.arraycopy(body, 0, out, 4, body.size)
        socket.getOutputStream().write(out)
        socket.getOutputStream().flush()
    }

    private fun readMessage(socket: Socket): JSONObject? {
        val input = socket.getInputStream()
        val header = ByteArray(4)
        var read = 0
        while (read < 4) {
            val n = input.read(header, read, 4 - read)
            if (n < 0) throw EOFException()
            read += n
        }
        val size = ((header[0].toInt() and 0xFF) shl 24) or
            ((header[1].toInt() and 0xFF) shl 16) or
            ((header[2].toInt() and 0xFF) shl 8) or
            (header[3].toInt() and 0xFF)
        if (size <= 0 || size > 1024 * 1024) return null
        val body = ByteArray(size)
        read = 0
        while (read < size) {
            val n = input.read(body, read, size - read)
            if (n < 0) throw EOFException()
            read += n
        }
        return JSONObject(String(body, Charsets.UTF_8))
    }
}
