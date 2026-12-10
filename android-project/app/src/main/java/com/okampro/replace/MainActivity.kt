package com.okampro.replace

import android.os.Bundle
import android.util.Log
import android.view.HapticFeedbackConstants
import android.view.SurfaceHolder
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.okampro.replace.databinding.ActivityMainBinding
import com.okampro.replace.media.H264SurfaceDecoder
import com.okampro.replace.media.SnapshotHelper
import com.okampro.replace.media.VideoFrame
import com.okampro.replace.p2p.CameraSessionConnector
import com.okampro.replace.p2p.P2PClient
import com.okampro.replace.service.P2PConnectionService
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Live monitor for the camera chosen in [DeviceListActivity]: P2P handshake,
 * H.265/H.264 render, telemetry HUD, two-way intercom and snapshot.
 *
 * The camera and its P2P key are read from [AppSession], not from intent
 * extras, so no credential crosses an activity boundary and the screen cannot
 * be driven from outside the app. Secret values are never written to logcat;
 * identifiers are masked.
 */
class MainActivity : AppCompatActivity(), SurfaceHolder.Callback {

    companion object {
        const val TAG = "OKamPro"

        // HUD badge tints.
        private const val COLOR_OK = 0xFF164842.toInt()
        private const val COLOR_WARN = 0xFF52432E.toInt()
        private const val COLOR_BAD = 0xFF51303E.toInt()
        private const val COLOR_IDLE = 0xFF1C2940.toInt()
        private const val COLOR_LIVE = 0xFF51303E.toInt()

        private const val TELEMETRY_INTERVAL_MS = 30_000L
        private const val RECORD_AUDIO_REQUEST = 1001

        /** How long one substream is given to produce a frame before the next. */
        private const val STREAM_WAIT_MS = 8_000L

        /** Short stop timeout: the loop must not spend 5 s waiting on a dead camera. */
        private const val STOP_TIMEOUT_MS = 1_500

        /** Passes over the 2/1/0 substream list before the live view is declared failed. */
        private const val MAX_STREAM_SWEEPS = 2

        /** Pause between passes: the camera needs time to recover from a replay. */
        private const val RETRY_SWEEP_DELAY_MS = 10_000L
    }

    private lateinit var binding: ActivityMainBinding
    private val p2p = AppSession.client

    @Volatile private var decoder: H264SurfaceDecoder? = null
    private val frameChannel = Channel<VideoFrame>(32)
    private val frameGap = AtomicBoolean(false)
    private val acceptingFrames = AtomicBoolean(false)
    private var resumed = false
    private var connectionFailed = false

    /**
     * Set when every substream failed, with a short reason for the screen. It is
     * cleared as soon as a frame arrives, so it never outlives the condition.
     */
    @Volatile private var streamFailure: String? = null
    private var streamJob: Job? = null
    private var telemetryJob: Job? = null
    private val liveFrameCallback: (VideoFrame) -> Unit = ::onVideoFrame
    private val streaming = AtomicBoolean(false)

    /** Frames rendered in the current 1 s window, drained by the HUD ticker. */
    private val framesThisSecond = java.util.concurrent.atomic.AtomicInteger(0)
    private var lastFps = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        Log.i(TAG, "MainActivity.onCreate")
        binding.toolbar.title = AppSession.selectedDevice?.nickname ?: "即時監看"
        binding.toolbar.setNavigationOnClickListener { finish() }
        binding.btnDiagnostics.setOnClickListener {
            val open = binding.diagnosticsPanel.visibility != android.view.View.VISIBLE
            binding.diagnosticsPanel.visibility = if (open) android.view.View.VISIBLE else android.view.View.GONE
            binding.btnDiagnostics.text = if (open) "收合連線診斷" else "連線診斷"
        }
        binding.streamContainer.addOnLayoutChangeListener { v, l, _, r, _, _, _, _, _ ->
            val height = (r - l) * 9 / 16
            if (height > 0 && v.layoutParams.height != height) {
                v.layoutParams = v.layoutParams.apply { this.height = height }
            }
        }
        // Rounded corners on the video surface, set in code rather than with
        // android:clipToOutline in the layout: the method is API 21 but the XML
        // attribute only arrived in API 31, and lint treats an attribute above
        // minSdk as "unused" -- which on API 24-30 is exactly what it was. The
        // corners were square there and nothing said so.
        binding.streamContainer.clipToOutline = true

        binding.surfaceView.holder.addCallback(this)

        binding.btnStop.setOnClickListener { stopStream() }
        binding.btnSnapshot.setOnClickListener { captureSnapshot() }
        binding.btnPlayback.setOnClickListener {
            startActivity(android.content.Intent(this, PlaybackActivity::class.java))
        }
        binding.btnCloudEvents.setOnClickListener {
            startActivity(android.content.Intent(this, CloudEventsActivity::class.java))
        }
        binding.btnSettings.setOnClickListener {
            startActivity(android.content.Intent(this, DeviceSettingsActivity::class.java))
        }
        setUpIntercom()
        renderTalkState(active = false)

        launchFrameConsumer()
        startHudTicker()
        connectSelectedDevice()
    }

    /**
     * Connect to the camera the user picked in [DeviceListActivity].
     *
     * Credentials come from [AppSession] rather than intent extras, so no
     * secret crosses the activity boundary and the screen needs no external
     * injection to start.
     */
    private fun connectSelectedDevice() {
        val device = AppSession.selectedDevice
        if (device == null) {
            log("No camera selected — returning to the device list")
            startActivity(android.content.Intent(this, DeviceListActivity::class.java))
            finish()
            return
        }
        if (p2p.hasSession) {
            // Returning from Playback/Settings, or re-entering from the device
            // list: the P2P session survives, but the video reader, telemetry
            // poll and stream loop all belong to this screen and were torn down
            // with the previous instance — restart them or the HUD sits empty.
            //
            // The session handle can outlive the camera-side session (reboot,
            // factory reset, power cycle): the handle stays non-zero while
            // every writeCgi fails. Probe liveness before reusing and fall
            // through to a fresh connection when the peer is gone.
            lifecycleScope.launch {
                val alive = withTimeoutOrNull(5_000) {
                    p2p.queryCgi("get_params.cgi?", 4_000) != null
                } == true
                if (alive) {
                    Log.i(TAG, "reusing live session for ${device.nickname}")
                    title = device.nickname
                    streaming.set(true)
                    AppSession.liveStreamingEnabled.set(true)
                    renderTalkState(active = false)
                    resumeLiveSession()
                } else {
                    Log.w(TAG, "stale P2P session (probe failed) — reconnecting")
                    p2p.fullClose()
                    title = device.nickname
                    log("Connecting to ${device.nickname}…")
                    runP2PSession(device.uid, device.password)
                }
            }
            return
        }
        title = device.nickname
        log("Connecting to ${device.nickname}…")
        runP2PSession(device.uid, device.password)
    }

    // --- Intercom -------------------------------------------------------------

    /**
     * Push-to-talk on the left button, downstream listen toggled on the right.
     *
     * Talk is press-and-hold rather than a toggle so the mic can never be left
     * open by accident; both directions drive [AudioEngine] independently, so
     * listening is unaffected by talking and vice versa.
     */
    @Suppress("ClickableViewAccessibility")
    private fun setUpIntercom() {
        binding.btnTalk.setOnTouchListener { view, event ->
            when (event.action) {
                android.view.MotionEvent.ACTION_DOWN -> {
                    view.performClick()
                    startTalking()
                    true
                }
                android.view.MotionEvent.ACTION_UP,
                android.view.MotionEvent.ACTION_CANCEL -> {
                    stopTalking()
                    true
                }
                else -> false
            }
        }
        binding.btnListen.setOnClickListener { toggleListen() }
    }

    private fun startTalking() {
        if (!p2p.hasSession) {
            log("talk ignored: no P2P session")
            return
        }
        if (!hasRecordAudioPermission()) {
            requestPermissions(arrayOf(android.Manifest.permission.RECORD_AUDIO), RECORD_AUDIO_REQUEST)
            log("microphone permission requested")
            return
        }
        AppSession.audio.startPushToTalk(p2p.sessionPtr)
        renderTalkState(active = true)
        binding.btnTalk.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
        Log.i(TAG, "PTT down -> mic streaming on channel 3")
    }

    private fun stopTalking() {
        AppSession.audio.stopPushToTalk()
        renderTalkState(active = false)
        binding.btnTalk.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
        Log.i(TAG, "PTT up -> mic muted")
    }

    /**
     * Three visible PTT states: disabled (no session), resting, and live.
     * The live state also pulses, so the mic being open is obvious at a glance
     * even when the phone is held away from the face.
     */
    private fun renderTalkState(active: Boolean) {
        val enabled = p2p.hasSession
        binding.btnTalk.isEnabled = enabled
        binding.btnTalk.alpha = if (enabled) 1f else 0.5f
        binding.btnTalk.text = getString(if (active) R.string.ptt_active else R.string.ptt_idle)
        binding.btnTalk.backgroundTintList = tint(if (active) COLOR_LIVE else getColor(R.color.ci_accent))
        binding.btnTalk.setTextColor(getColor(if (active) R.color.ci_text else R.color.ci_bg))
        if (active) {
            binding.btnTalk.animate().alpha(0.65f).setDuration(450)
                .withEndAction { if (AppSession.audio.isTalking) pulseTalk() }.start()
        } else {
            binding.btnTalk.animate().cancel()
            binding.btnTalk.alpha = if (enabled) 1f else 0.5f
        }
    }

    private fun pulseTalk() {
        binding.btnTalk.animate().alpha(1f).setDuration(450)
            .withEndAction {
                if (AppSession.audio.isTalking) {
                    binding.btnTalk.animate().alpha(0.65f).setDuration(450)
                        .withEndAction { if (AppSession.audio.isTalking) pulseTalk() }.start()
                }
            }.start()
    }

    private fun toggleListen() {
        if (!p2p.hasSession) {
            log("listen ignored: no P2P session")
            return
        }
        if (AppSession.audio.isListening) {
            AppSession.audio.disableListen()
        } else {
            AppSession.audio.enableListen(p2p.sessionPtr)
        }
        val on = AppSession.audio.isListening
        binding.btnListen.text = getString(if (on) R.string.listen_on else R.string.listen_off)
        binding.btnListen.backgroundTintList = tint(if (on) COLOR_OK else getColor(R.color.ci_surface_high))
        binding.btnListen.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
        Log.i(TAG, "listen toggled -> $on")
    }

    private fun hasRecordAudioPermission(): Boolean =
        checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) ==
            android.content.pm.PackageManager.PERMISSION_GRANTED

    override fun onResume() {
        super.onResume()
        resumed = true
        AppSession.liveStreamingEnabled.set(true)
        resumeLiveSession()
    }

    private fun resumeLiveSession() {
        if (!streaming.get() || !p2p.hasSession || !resumed) return
        // Re-select the live channel on *every* entry to this screen. A previous
        // SD-replay session leaves the reader on channel 4, where live records
        // never arrive; startStream() also selects it, but only after the camera
        // acknowledges, and the reader must be on the live channel even when that
        // write fails. Cheap when the channel has not changed.
        p2p.prepareLiveMediaChannel()
        Log.i(
            TAG,
            "live entry: readChannel=${p2p.readChannel} reader=" +
                (if (p2p.isReaderRunning) "running" else "stopped") +
                " replayContextHeld=${p2p.replayContextMaybeOpen}",
        )
        p2p.onVideoFrame = liveFrameCallback
        acceptingFrames.set(true)
        p2p.startVideoReader()
        startTelemetryPolling()
        if (streamJob?.isActive != true) streamJob = lifecycleScope.launch {
            try {
                runStreamLoop()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.e(TAG, "Stream error", e)
                log("Stream unavailable; reopen the camera to retry")
            }
        }
    }

    override fun onPause() {
        resumed = false
        acceptingFrames.set(false)
        AppSession.liveStreamingEnabled.set(false)
        streamJob?.cancel()
        telemetryJob?.cancel()
        while (frameChannel.tryReceive().isSuccess) { /* discard old display frames */ }
        frameGap.set(true)
        super.onPause()
    }

    /**
     * Poll device health for the HUD: once immediately so the badges fill in as
     * soon as the session is up, then every [TELEMETRY_INTERVAL_MS].
     */
    private fun startTelemetryPolling() {
        if (telemetryJob?.isActive == true) return
        telemetryJob = lifecycleScope.launch {
            while (streaming.get()) {
                runCatching {
                    val t = withContext(Dispatchers.IO) { AppSession.telemetry.query() }
                    val battery = t.batteryPercent?.let { "$it%" } ?: "—"
                    val rssi = t.wifiRssi?.let { "$it dBm" } ?: "—"
                    val sd = t.sdFreeMb?.let { "SD ${it}MB free" } ?: "SD —"
                    val line = "battery=$battery  wifi=$rssi  $sd  fw=${t.firmwareVersion ?: "—"}"
                    Log.i(TAG, "telemetry: $line")
                    runOnUiThread {
                        binding.tvTelemetry.text = line
                        renderTelemetryBadges(t)
                    }
                }.onFailure { Log.w(TAG, "telemetry poll failed: ${it.message}") }
                delay(TELEMETRY_INTERVAL_MS)
            }
        }
    }

    // --- P2P session ----------------------------------------------------------

    private fun runP2PSession(uid: String, password: String) {
        lifecycleScope.launch {
            // Wake, resolve, connect and log in live in [CameraSessionConnector]
            // because the SD replay path needs the same sequence: this camera
            // serves one replay per P2P session, so a replay has to be able to
            // open a session that has not replayed yet.
            CameraSessionConnector.establish(p2p, uid, password)
                .onSuccess {
                    streaming.set(true)
                    log("session established — starting stream…")
                    runOnUiThread { renderTalkState(active = false) } // enables the PTT button
                    P2PConnectionService.start(this@MainActivity)
                    resumeLiveSession()
                }
                .onFailure {
                    if (it is CancellationException) throw it
                    connectionFailed = true
                    Log.e(TAG, "Session error", it)
                    log("Session error: ${it.message}")
                }
        }
    }

    /**
     * Try substreams 2 -> 1 -> 0, locking onto the first that produces video.
     * The P2P session is held open throughout; we never tear it down here.
     *
     * A pass that produces nothing is retried once after a pause: the camera is
     * measurably slow to recover after a replay (about 50 s,
     * docs/P2P_SD_PLAYBACK.md §4.2) and the user should not have to reopen the
     * screen to catch it. When even the retry fails, the failure is reported with
     * the channel, the reader state and the last command instead of vanishing
     * into logcat.
     */
    private suspend fun runStreamLoop() {
        var sweep = 0
        while (streaming.get() && AppSession.liveStreamingEnabled.get()) {
            sweep++
            val substream = runSubstreamSweep(sweep)
            if (substream >= 0) {
                streamFailure = null
                Log.i(TAG, "VIDEO FLOWING on substream=$substream")
                log("streaming (substream=$substream)")
                keepAliveLoop(substream)
                return
            }
            if (sweep >= MAX_STREAM_SWEEPS) break
            Log.w(TAG, "no video in sweep #$sweep; retrying in ${RETRY_SWEEP_DELAY_MS}ms. ${p2p.describeState()}")
            reportStreamFailure("相機尚未回傳影像，正在重試…")
            delay(RETRY_SWEEP_DELAY_MS)
        }
        if (streaming.get() && AppSession.liveStreamingEnabled.get()) {
            Log.e(
                TAG,
                "live view FAILED: no video on any substream (2/1/0) after $sweep sweep(s). " +
                    p2p.describeState(),
            )
            reportStreamFailure("相機沒有回應即時影像（substream 2/1/0）")
        }
    }

    /** One pass over 2 -> 1 -> 0. Returns the substream that produced video, or -1. */
    private suspend fun runSubstreamSweep(sweep: Int): Int {
        var attempt = 0
        for (ss in intArrayOf(2, 1, 0)) {
            if (!streaming.get() || !AppSession.liveStreamingEnabled.get()) return -1
            val started = withContext(Dispatchers.IO) { p2p.startStream(ss) }
            Log.i(
                TAG,
                "stream attempt sweep=$sweep #${attempt++}: substream=$ss acked=$started " +
                    "channel=${p2p.readChannel} reader=${if (p2p.isReaderRunning) "running" else "stopped"}",
            )
            if (!started) {
                Log.w(
                    TAG,
                    "camera did not acknowledge the live start for substream=$ss; ${p2p.describeState()}",
                )
            }
            val deadline = System.currentTimeMillis() + STREAM_WAIT_MS
            while (System.currentTimeMillis() < deadline && streaming.get() && AppSession.liveStreamingEnabled.get()) {
                if (p2p.hasRecentFrame(2_500)) return ss
                delay(500)
            }
            Log.w(
                TAG,
                "no video on substream=$ss within ${STREAM_WAIT_MS}ms (acked=$started " +
                    "channel=${p2p.readChannel} lastFrameMs=${p2p.msSinceLastFrame}); trying next",
            )
            withContext(Dispatchers.IO) { p2p.stopStream(STOP_TIMEOUT_MS) }
            delay(1_000)
        }
        return -1
    }

    /** Publish a live-view failure on the screen as well as in the log. */
    private fun reportStreamFailure(reason: String) {
        streamFailure = reason
        log(reason)
        runOnUiThread { renderStreamBadge(lastFps) }
    }

    /**
     * Hold the session open and refresh the stream (no reconnect) if video
     * stalls, using exponential backoff.
     */
    private suspend fun keepAliveLoop(substream: Int) {
        var backoff = 10_000L
        while (streaming.get() && AppSession.liveStreamingEnabled.get()) {
            delay(backoff)
            if (!streaming.get() || !AppSession.liveStreamingEnabled.get()) return
            val flowing = p2p.hasRecentFrame(backoff)
            val mode = withContext(Dispatchers.IO) { p2p.checkMode() }
            Log.i(TAG, "keep-alive: flowing=$flowing mode=${mode?.joinToString(",")} backoff=${backoff}ms")
            if (!flowing) {
                withContext(Dispatchers.IO) { p2p.startStream(substream) }
                Log.w(TAG, "stream refresh substream=$substream (backoff=${backoff}ms)")
                backoff = (backoff * 2).coerceAtMost(60_000)
            } else {
                backoff = 10_000L
            }
        }
        Log.i(TAG, "keep-alive loop exiting (liveStreamingEnabled=${AppSession.liveStreamingEnabled.get()})")
    }

    private fun captureSnapshot() {
        SnapshotHelper.capture(this, binding.surfaceView) { name ->
            log(if (name != null) "snapshot saved: $name" else "snapshot failed")
            runOnUiThread { showSnapshotBadge(name) }
        }
    }

    /** Brief on-stream confirmation so a capture is visible without a toast. */
    private fun showSnapshotBadge(name: String?) {
        val badge = binding.tvSnapshotBadge
        badge.text = if (name != null) "畫面已儲存到相簿" else "截圖失敗，請重試"
        badge.backgroundTintList = tint(if (name != null) COLOR_OK else COLOR_BAD)
        badge.visibility = android.view.View.VISIBLE
        badge.removeCallbacks(hideSnapshotBadge)
        badge.postDelayed(hideSnapshotBadge, 2_500)
    }

    private val hideSnapshotBadge = Runnable {
        binding.tvSnapshotBadge.visibility = android.view.View.GONE
    }

    private fun stopStream() {
        if (!streaming.getAndSet(false)) return
        acceptingFrames.set(false)
        streamJob?.cancel()
        telemetryJob?.cancel()
        AppSession.audio.stop()
        P2PConnectionService.stop(this)
        lifecycleScope.launch {
            withContext(Dispatchers.IO) { p2p.fullClose() }
            log("disconnected")
            finish()
        }
    }

    // --- Video pipeline -------------------------------------------------------

    @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
    private fun launchFrameConsumer() {
        val decoderThread = Dispatchers.IO.limitedParallelism(1)
        lifecycleScope.launch(decoderThread) {
            for (frame in frameChannel) {
                if (!acceptingFrames.get()) continue
                val activeDecoder = decoder ?: continue
                if (frameGap.getAndSet(false)) activeDecoder.resetAfterGap()
                activeDecoder.feed(frame)
            }
        }
    }

    private fun onVideoFrame(frame: VideoFrame) {
        if (streaming.get() && acceptingFrames.get() && frame.isVideo) {
            // Media is arriving again: whatever the last failure said is stale.
            if (streamFailure != null) streamFailure = null
            if (frameChannel.trySend(frame).isFailure) {
                while (frameChannel.tryReceive().isSuccess) { /* bounded backlog */ }
                frameGap.set(true)
            }
            framesThisSecond.incrementAndGet()
        }
    }

    // --- Telemetry HUD --------------------------------------------------------

    /**
     * Repaint the overlay badges.
     *
     * Runs on a 1 s tick so the FPS window closes at a known cadence; the
     * telemetry values it renders refresh on their own slower schedule.
     */
    private fun startHudTicker() {
        lifecycleScope.launch {
            while (true) {
                delay(1_000)
                val fps = framesThisSecond.getAndSet(0)
                if (streaming.get()) lastFps = fps
                renderStreamBadge(if (streaming.get()) lastFps else 0)
            }
        }
    }

    private fun renderStreamBadge(fps: Int) {
        val d = decoder
        val rendered = d?.lastRenderedAtMs ?: 0L
        val displaying = streaming.get() && rendered > 0 && android.os.SystemClock.elapsedRealtime() - rendered < 3500
        val failure = streamFailure
        binding.badgeStream.text = when {
            displaying -> "即時 · ${d?.videoWidth}×${d?.videoHeight}"
            connectionFailed -> "連線失敗"
            failure != null -> "沒有影像"
            streaming.get() -> "等待影像"
            else -> "尚未連線"
        }
        binding.badgeStream.backgroundTintList = tint(
            when {
                displaying -> COLOR_OK
                failure != null || connectionFailed -> COLOR_BAD
                else -> COLOR_IDLE
            },
        )
        binding.tvConnection.text = when {
            displaying -> "正在顯示相機畫面"
            connectionFailed -> "無法連接相機 · 請返回相機列表重試"
            failure != null -> "$failure · 請確認相機電源與網路"
            p2p.hasSession -> "相機已連線 · 等待畫面更新"
            else -> "正在連接相機 · 請稍候"
        }
        binding.streamPlaceholder.visibility = if (displaying) android.view.View.GONE else android.view.View.VISIBLE
        binding.tvStreamHint.text = when {
            connectionFailed -> "相機暫時無法連線"
            failure != null -> failure
            p2p.hasSession -> "等待相機畫面"
            else -> "正在連接相機"
        }
        binding.btnSnapshot.isEnabled = displaying
    }

    /** Battery colour-codes by level; SD warns when absent or nearly full. */
    private fun renderTelemetryBadges(t: com.okampro.replace.telemetry.DeviceTelemetry) {
        val pct = t.batteryPercent
        val bolt = if (t.charging == true) " · 充電中" else ""
        binding.badgeBattery.text = pct?.let { "電量 $it%$bolt" } ?: "電量 —"
        binding.badgeBattery.backgroundTintList = tint(
            when {
                pct == null -> COLOR_IDLE
                pct > 50 -> COLOR_OK
                pct > 20 -> COLOR_WARN
                else -> COLOR_BAD
            },
        )

        val freeMb = t.sdFreeMb
        val totalMb = t.sdTotalMb
        binding.badgeSd.text = when {
            totalMb == null || totalMb <= 0L -> "未取得 SD 資訊"
            freeMb == null -> "SD ${formatSize(totalMb)}"
            else -> "可用 ${formatSize(freeMb)}"
        }
        val usedFraction = t.sdUsedFraction
        binding.badgeSd.backgroundTintList = tint(
            when {
                totalMb == null || totalMb <= 0L -> COLOR_BAD
                usedFraction != null && usedFraction > 0.95f -> COLOR_WARN
                else -> COLOR_OK
            },
        )

        binding.badgeFirmware.text = t.firmwareVersion?.let { "fw $it" } ?: "fw --"
    }

    private fun formatSize(mb: Long): String =
        if (mb >= 1024) "%.1f GB".format(mb / 1024.0) else "$mb MB"

    private fun tint(color: Int) = android.content.res.ColorStateList.valueOf(color)

    // --- SurfaceHolder.Callback ----------------------------------------------

    override fun surfaceCreated(holder: SurfaceHolder) {
        Log.i(TAG, "surfaceCreated")
        decoder = H264SurfaceDecoder(holder.surface, ::log).also { it.start() }
        if (acceptingFrames.get()) p2p.onVideoFrame = liveFrameCallback
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) = Unit

    override fun surfaceDestroyed(holder: SurfaceHolder) {
        // Do NOT clear p2p.onVideoFrame here: surface destruction fires after
        // PlaybackActivity.onResume and would drop the playback routing.
        decoder?.close()
        decoder = null
    }

    // --- Logging --------------------------------------------------------------

    private fun log(message: String) {
        Log.d(TAG, message)
        runOnUiThread {
            val existing = binding.tvStatus.text?.toString().orEmpty()
            val lines = (existing + "\n" + message).lines().takeLast(12)
            binding.tvStatus.text = lines.joinToString("\n")
        }
    }

    override fun onDestroy() {
        Log.i(TAG, "onDestroy (keeping session alive for other activities)")
        acceptingFrames.set(false)
        streaming.set(false)
        frameChannel.close()
        decoder?.close()
        decoder = null
        // A newer Activity may already own the shared callback. Do not clear
        // its routing or send a late stop command that interrupts its stream.
        if (p2p.onVideoFrame === liveFrameCallback) p2p.onVideoFrame = null
        super.onDestroy()
    }
}
