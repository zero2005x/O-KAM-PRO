package com.okampro.replace

import android.os.Bundle
import android.util.Log
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.okampro.replace.cloud.P2PDirectory
import com.okampro.replace.cloud.WakeClient
import com.okampro.replace.p2p.CommandResponse
import com.okampro.replace.p2p.NativeRead
import com.okampro.replace.p2p.P2PClient
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.File
import java.util.Collections

/**
 * Headless CGI probe for firmware research (debug builds only).
 *
 * This lives in the `debug` source set — like [TestHarnessActivity] — so it is
 * never compiled into a release APK. It is exported (see the debug manifest)
 * only so the ADB shell can launch it during research; it must not ship in a
 * production build, because it forwards a caller-supplied CGI straight to the
 * connected camera and dumps whatever comes back.
 *
 * Boots a P2P session exactly like [MainActivity.runP2PSession] (wake →
 * transport id → init string → create/connect/login), then sends ONE CGI from
 * the `cgi` extra (or builds `download.cgi?path=<path>&offset=0&` from the
 * `path` extra) and collects EVERYTHING the camera returns:
 *
 *   1. command responses (commandListener, may arrive in multiple packets);
 *   2. raw channel-0 `client_read` stream (for CGIs that dump file bytes).
 *
 * Collected bytes are appended to filesDir/<save> and the head/tail are
 * logged. Launch:
 *
 *   adb shell am start -n com.okampro.replace/.FwProbeActivity \
 *       --es cgi "get_log.cgi?" --es save probe_out.bin
 *   adb shell am start -n com.okampro.replace/.FwProbeActivity \
 *       --es path "/addfs/lib/libpersonDet_inf.so" --es save persondet.bin
 */
class FwProbeActivity : AppCompatActivity() {

    companion object {
        const val TAG = "FwProbe"

        /**
         * Reduce a caller-supplied `save` value to a bare filename inside
         * filesDir. The activity is exported on debug builds, so an intent
         * could otherwise carry `save=../databases/foo` and escape the app's
         * private dir; stripping every path separator pins the write to
         * filesDir itself.
         */
        private fun sanitizeSaveName(raw: String?): String {
            val base = (raw ?: "probe_out.bin")
                .substringAfterLast('/')
                .substringAfterLast('\\')
            return if (base.isBlank() || base == "." || base == "..") "probe_out.bin" else base
        }
    }

    private val p2p = AppSession.client

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Log.i(TAG, "FwProbeActivity.onCreate")
        val cgiExtra = intent.getStringExtra("cgi")
        val pathExtra = intent.getStringExtra("path")
        val saveName = sanitizeSaveName(intent.getStringExtra("save"))
        val timeoutMs = intent.getIntExtra("timeout_ms", 30_000)
        val drainMs = intent.getIntExtra("drain_ms", 15_000)
        val cgi = cgiExtra
            ?: pathExtra?.let { "download.cgi?path=$it&offset=0&" }
            ?: run {
                Log.e(TAG, "no cgi/path extra provided")
                finish()
                return
            }

        lifecycleScope.launch {
            runCatching {
                val device = AppSession.selectedDevice
                checkNotNull(device) { "no device selected (AppSession empty)" }
                Log.i(TAG, "device=${device.nickname} uid=${device.uid.take(4)}-****")

                val wakeStatus = withContext(Dispatchers.IO) { WakeClient.wake(device.uid) }
                Log.i(TAG, "wake status = $wakeStatus")
                val clientId = withContext(Dispatchers.IO) { P2PDirectory.resolveClientId(device.uid) }
                val init = withContext(Dispatchers.IO) { P2PDirectory.getInitString(clientId) }
                val opened = withContext(Dispatchers.IO) { p2p.open(clientId, device.password) }
                check(opened != 0L) { "create() returned no session" }
                val state = withContext(Dispatchers.IO) { p2p.connect(init) }
                check(state == P2PClient.STATE_ONLINE) { "P2P not online (state=$state)" }
                val loginDeferred = CompletableDeferred<Boolean>()
                p2p.onCommand = { command ->
                    if (command.commandId == P2PClient.LOGIN_RESPONSE) {
                        loginDeferred.complete(parseResult(command) == 0)
                    }
                }
                val loginSent = withContext(Dispatchers.IO) { p2p.login("admin", device.password) }
                val ok = withTimeoutOrNull(30_000) { loginDeferred.await() } ?: false
                check(ok) { "camera rejected login (sent=$loginSent)" }
                Log.i(TAG, "authenticated — probing: $cgi")

                // Collect command responses after login.
                val collected = Collections.synchronizedList(mutableListOf<ByteArray>())
                var commandBytes = 0
                p2p.onCommand = { command ->
                    Log.i(
                        TAG,
                        "cmd=0x%04x len=${command.payload.size} hex=${command.payload.toHex(48)}"
                            .format(command.commandId),
                    )
                    collected += command.payload
                    commandBytes += command.payload.size
                }

                val sent = withContext(Dispatchers.IO) { p2p.writeCgi(cgi, timeoutMs) }
                Log.i(TAG, "writeCgi -> $sent")

                // Drain raw reads across ALL channels (0-7): download.cgi
                // streams its file on a dedicated channel with 0x55BB/0x55AA
                // packet headers; the exact channel is captured here.
                val deadline = System.currentTimeMillis() + drainMs
                val buf = ByteArray(256 * 1024)
                var rawBytes = 0
                var rawReads = 0
                var channel = 0
                while (System.currentTimeMillis() < deadline) {
                    val n = NativeRead.nativeRead(
                        p2p.sessionPtr, channel, buf, buf.size, 700,
                    )
                    when {
                        n > 0 -> {
                            rawReads++
                            rawBytes += n
                            val slab = buf.copyOf(n)
                            if (rawReads <= 8 || slab.contains55Magic()) {
                                Log.i(
                                    TAG,
                                    "raw ch$channel read #$rawReads len=$n hex=${slab.toHex(40)}",
                                )
                            }
                            collected += slab
                        }
                        n == -3 -> channel = (channel + 1) % 8
                        else -> {
                            Log.i(TAG, "raw ch$channel read ended: status=$n")
                            channel = (channel + 1) % 8
                        }
                    }
                }
                Log.i(TAG, "collected commandBytes=$commandBytes rawBytes=$rawBytes reads=$rawReads")

                // Reassemble the download.cgi file stream (0x55BB/0x55AA framing)
                // into a separate file for easy inspection.
                val stream = collected.flatMap { it.toList() }.toByteArray()
                val assembled = assembleDownloadStream(stream)
                if (assembled != null) {
                    val streamOut = File(filesDir, "stream_$saveName")
                    streamOut.writeBytes(assembled)
                    Log.i(TAG, "stream reassembled ${assembled.size} bytes -> ${streamOut.absolutePath}")
                }

                val total = collected.fold(0) { acc, bytes -> acc + bytes.size }
                val out = File(filesDir, saveName)
                out.outputStream().use { stream ->
                    collected.forEach { stream.write(it) }
                }
                Log.i(TAG, "saved $total bytes -> ${out.absolutePath} (${out.length()})")
                if (total > 0) {
                    val first = collected.first()
                    val last = collected.last()
                    Log.i(TAG, "head=${first.toHex(64)}")
                    Log.i(TAG, "tail=${last.copyOfRange(maxOf(0, last.size - 64), last.size).toHex(64)}")
                }
            }.onFailure {
                Log.e(TAG, "probe failed", it)
            }
            runCatching { p2p.fullClose() }
            finish()
        }
    }

    private fun parseResult(command: CommandResponse): Int {
        val body = String(command.payload, Charsets.US_ASCII)
        val m = Regex("result\\s*=\\s*(-?\\d+)").find(body)
        return m?.groupValues?.get(1)?.toIntOrNull() ?: -1
    }

    private fun ByteArray.contains55Magic(): Boolean {
        for (i in 0 until size - 3) {
            if ((this[i] == 0x55.toByte() && this[i + 1] == 0xAA.toByte()) ||
                (this[i] == 0x55.toByte() && this[i + 1] == 0xBB.toByte())
            ) return true
        }
        return false
    }

    /**
     * Reconstruct a download.cgi file stream: 0x20-byte packet headers with
     * magic 0x55BB55BB (start: total chunks + filename) and 0x55AA55AA
     * (data: chunk index + chunk length + payload), little-endian fields.
     */
    private fun assembleDownloadStream(data: ByteArray): ByteArray? {
        val fileBytes = java.io.ByteArrayOutputStream()
        var offset = 0
        var dataPackets = 0
        var totalChunks = 0
        var lastIndex = -1
        while (offset + 0x20 <= data.size) {
            val magic = data.getIntLE(offset)
            val total = data.getIntLE(offset + 4)
            val chunkIndex = data.getIntLE(offset + 12)
            val fieldLen = data.getIntLE(offset + 16)
            offset += 0x20
            when {
                magic == 0x55BB55BB -> {
                    Log.i(TAG, "stream start: total=$total nameLen=$fieldLen")
                    offset += fieldLen.coerceAtMost(data.size - offset)
                }
                magic == 0x55AA55AA && fieldLen in 1..0x100000 -> {
                    val end = (offset + fieldLen).coerceAtMost(data.size)
                    fileBytes.write(data, offset, end - offset)
                    offset = end
                    dataPackets++
                    totalChunks = total
                    lastIndex = chunkIndex
                }
                else -> offset++ // resync
            }
            if (totalChunks > 0 && lastIndex + 1 >= totalChunks && dataPackets > 0) break
        }
        return if (dataPackets > 0) fileBytes.toByteArray() else null
    }

    private fun ByteArray.getIntLE(offset: Int): Int =
        (this[offset].toInt() and 0xFF) or
            ((this[offset + 1].toInt() and 0xFF) shl 8) or
            ((this[offset + 2].toInt() and 0xFF) shl 16) or
            ((this[offset + 3].toInt() and 0xFF) shl 24)

    private fun ByteArray.toHex(limit: Int): String {
        val shown = take(limit).joinToString(" ") { "%02x".format(it.toInt() and 0xFF) }
        return if (size > limit) "$shown …(+${size - limit}B)" else shown
    }
}
