package com.okampro.replace

import android.app.DatePickerDialog
import android.content.Intent
import android.os.Bundle
import android.view.View
import kotlinx.coroutines.Job
import kotlinx.coroutines.CancellationException
import java.text.SimpleDateFormat
import java.util.Locale
import android.util.Log
import android.view.SurfaceHolder
import android.view.WindowManager
import android.widget.ArrayAdapter
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.okampro.replace.databinding.ActivityPlaybackBinding
import com.okampro.replace.media.H264SurfaceDecoder
import com.okampro.replace.media.Mp4RecordMuxer
import com.okampro.replace.p2p.CameraSessionConnector
import com.okampro.replace.sdcard.ClipPlaybackMonitor
import com.okampro.replace.sdcard.ClipPlaybackOutcome
import com.okampro.replace.sdcard.SdCardView
import com.okampro.replace.sdcard.SdClipDownloader
import com.okampro.replace.sdcard.SdMediaItem
import com.okampro.replace.sdcard.SdReplayRetry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Calendar
import java.util.concurrent.atomic.AtomicBoolean

/**
 * SD-card media browser + remote playback + download.
 *
 * Both playback and download replay the recording over the P2P SD channel
 * (channel 4) using the documented sequence — `livestream.cgi?streamid=17&`
 * then `livestream.cgi?streamid=4&filename=<bare>&offset=<sec>&download=1&` — and
 * route the replayed HEVC into [H264SurfaceDecoder] and/or [SdClipDownloader].
 * The downloader stitches the result into [Mp4RecordMuxer] and exports the MP4 to
 * DCIM/O-KAM. See docs/P2P_SD_PLAYBACK.md.
 *
 * Headless triggers (for ADB testing):
 *   --es play <file>
 *   --es download <file> [--el size <bytes>] [--ei step <sec>] [--ei budget <sec>]
 */
class PlaybackActivity : AppCompatActivity(), SurfaceHolder.Callback {

    companion object {
        private const val TAG = "Playback"
    }

    private lateinit var binding: ActivityPlaybackBinding
    private var items: List<SdMediaItem> = emptyList()
    private var selectedDate: String? = null
    private var queryJob: Job? = null
    @Volatile private var decoder: H264SurfaceDecoder? = null
    private var muxer: Mp4RecordMuxer? = null
    private var downloader: SdClipDownloader? = null
    private var playingFile: String? = null
    private var playbackMonitorJob: Job? = null
    private val downloading = AtomicBoolean(false)
    private var headlessDownload = false

    /**
     * True once a record has arrived on the replay channel for the clip on
     * screen. Reset when each replay request is sent.
     *
     * Channel 4 specifically, not "the decoder drew something": the live
     * stream is still draining when this screen opens, so a rendered frame is
     * no evidence that the recording arrived — see [startPlaybackMonitor].
     */
    @Volatile private var replayFrameSeen = false

    private val playbackFrameCallback: (com.okampro.replace.media.VideoFrame) -> Unit = { frame ->
        if (frame.isSdReplay) replayFrameSeen = true
        if (downloading.get()) downloader?.onFrame(frame)
        // Once a clip is selected this screen shows the recording and nothing
        // else. The live stream is still draining on channel 1 when the screen
        // opens, and a live record fed to the decoder stays on the surface —
        // measured 2026-09-19, a stale live frame sat in the player while the
        // status line said the camera had sent no replay picture at all, which
        // reads as "the playback is green".
        val feedDecoder = !headlessDownload && frame.isVideo &&
            (playingFile == null || frame.isSdReplay)
        if (feedDecoder) decoder?.feed(frame)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityPlaybackBinding.inflate(layoutInflater)
        setContentView(binding.root)
        Log.i(TAG, "PlaybackActivity.onCreate")
        binding.toolbar.setNavigationOnClickListener { finish() }
        binding.btnPlayPause.isEnabled = false
        binding.btnDownload.isEnabled = false
        binding.seekBar.isEnabled = false

        headlessDownload = intent?.getStringExtra("download") != null ||
            intent?.getStringExtra("test_mode") == "4120_switch"
        if (headlessDownload) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        binding.surfaceView.holder.addCallback(this)

        binding.btnSelectDate.setOnClickListener { showDatePicker() }
        binding.btnQuery.setOnClickListener { queryMedia() }
        binding.btnPlayPause.setOnClickListener { togglePlayPause() }
        binding.btnDownload.setOnClickListener { downloadCurrent() }
        binding.seekBar.setOnSeekBarChangeListener(object : android.widget.SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(bar: android.widget.SeekBar, progress: Int, fromUser: Boolean) {
                if (fromUser) {
                    val f = playingFile ?: return
                    lifecycleScope.launch { withContext(Dispatchers.IO) { AppSession.sdMedia.seekPlayback(f, progress) } }
                }
            }

            override fun onStartTrackingTouch(bar: android.widget.SeekBar) {}
            override fun onStopTrackingTouch(bar: android.widget.SeekBar) {}
        })
        binding.listMedia.setOnItemClickListener { _, _, position, _ ->
            // The list holds recordings of the day already on screen; the day
            // itself is chosen with the date picker, and the screen falls back
            // to the newest day with recordings when the chosen one is empty.
            if (position < items.size) play(items[position])
        }

        handleIntentExtras(intent)
        if (!headlessDownload && intent?.getStringExtra("test_mode") == null && intent?.getStringExtra("play") == null) {
            selectedDate = savedInstanceState?.getString("date") ?: SimpleDateFormat("yyyyMMdd", Locale.US).format(java.util.Date())
            binding.etDate.setText(selectedDate)
            queryMedia()
        }
    }

    override fun onResume() {
        super.onResume()
        AppSession.liveStreamingEnabled.set(false)
        if (AppSession.client.hasSession) {
            lifecycleScope.launch { withContext(Dispatchers.IO) { AppSession.client.stopLiveStream() } }
        }
        // The downloader is independent from display rendering. Headless ADB
        // downloads never touch a Surface; this also prevents a released
        // Surface from aborting a transfer during an Android configuration event.
        AppSession.client.onVideoFrame = playbackFrameCallback
    }

    override fun onPause() {
        super.onPause()
        // Keep onVideoFrame routing: onResume of the next foreground activity
        // will overwrite it. Clearing here races with the other activity's onResume.
        //
        // Deliberately no `livestream.cgi?streamid=17&` from here. The replay this
        // screen opened *is* released, but from one place: P2PClient.startStream
        // sends the stop before `streamid=10&` whenever this session selected
        // channel 4, and MainActivity re-enters the live view as soon as playback
        // is left. A second, asynchronous release fired from this lifecycle method
        // could land *after* the live start, and what the camera does with a
        // playback command during an active live stream is not established.
        // Ordering one release point deterministically beats racing two.
    }

    private fun handleIntentExtras(intent: Intent?) {
        val testMode = intent?.getStringExtra("test_mode")
        if (testMode == "sd_dates") {
            val filter = intent.getStringExtra("date")?.replace("-", "")
            Log.i(TAG, "headless sd_dates probe requested date=${filter ?: "-"}")
            lifecycleScope.launch {
                if (!AppSession.client.hasSession) { toast("請先連接相機"); return@launch }
                // Exactly what the screen does, so the probe covers the same
                // walk and reports the same numbers the user would see.
                val view = withContext(Dispatchers.IO) {
                    AppSession.sdMedia.queryCard(filter) { pagesRead, planned ->
                        Log.i(TAG, "sd_dates progress $pagesRead/$planned page(s)")
                    }
                }
                Log.i(
                    TAG,
                    "sd_dates records=${view.recordsOnCard} days=${view.dates.size} " +
                        "showing=${view.date} items=${view.items.size} truncated=${view.truncated} " +
                        "fellBack=${view.fellBack} dates=${view.dates.take(8)}",
                )
                for (f in view.items.take(5)) {
                    Log.i(TAG, "  file ${f.name} size=${f.sizeBytes} dur=${f.durationSec}s type=${f.type}")
                }
            }
            return
        }
        if (testMode == "sd_files") {
            val date = intent.getStringExtra("date") ?: "20260901"
            Log.i(TAG, "headless sd_files probe date=$date")
            lifecycleScope.launch {
                if (!AppSession.client.hasSession) { toast("請先連接相機"); return@launch }
                val files = withContext(Dispatchers.IO) { AppSession.sdMedia.queryFiles(date.replace("-", "")) }
                Log.i(TAG, "sd_files date=$date -> ${files.size} ${files.take(5).joinToString(",") { it.name }}")
                for (f in files.take(5)) Log.i(TAG, "  file ${f.name} size=${f.sizeBytes} dur=${f.durationSec}s type=${f.type}")
            }
            return
        }
        if (testMode == "cloud_events") {
            val date = intent.getStringExtra("date") ?: "2026-09-01"
            Log.i(TAG, "headless cloud_events probe date=$date")
            lifecycleScope.launch {
                val did = AppSession.selectedDevice?.uid
                val auth = com.okampro.replace.auth.AuthRepository(this@PlaybackActivity)
                val user = auth.activeUsername
                val pwd = auth.activePassword
                if (did.isNullOrBlank() || user.isNullOrBlank() || pwd.isNullOrBlank()) {
                    Log.w(TAG, "cloud_events missing did/user/pwd did=${did?.take(4)} user=${user?.take(3)}")
                    return@launch
                }
                val repo = com.okampro.replace.cloud.CloudEventRepository(this@PlaybackActivity)
                val summaries = withContext(Dispatchers.IO) { repo.querySummaries(user, pwd) }
                Log.i(TAG, "cloud summary window=${summaries.size} ${summaries.take(5).joinToString(",") { "${it.date}:${it.count}" }}")
                val events = withContext(Dispatchers.IO) { repo.queryEvents(user, pwd, did, date) }
                Log.i(TAG, "cloud events date=$date -> ${events.size}")
                for (e in events.take(5)) Log.i(TAG, "  event ${e.epochSec} ${e.type}/${e.action} cover=${e.coverUrl.take(80)}")
            }
            return
        }
        if (testMode == "netinfo") {
            Log.i(TAG, "headless network-info probe requested")
            lifecycleScope.launch {
                if (!AppSession.client.hasSession) { toast("請先連接相機"); return@launch }
                withContext(Dispatchers.IO) { AppSession.sdMedia.queryNetworkInfo() }
            }
            return
        }
        if (testMode == "4120_switch") {
            val file = intent.getStringExtra("file") ?: "20260829155319_100.mp4"
            val size = intent.getLongExtra("size", 0L)
            Log.i(TAG, "headless cmd=4120 investigation requested for $file")
            lifecycleScope.launch { run4120Investigation(file, size) }
            return
        }
        val play = intent?.getStringExtra("play")
        val download = intent?.getStringExtra("download")
        if (download != null) {
            val size = intent.getLongExtra("size", 0L)
            val step = intent.getIntExtra("step", SdClipDownloader.DEFAULT_STEP_SEC)
            val budgetSec = intent.getIntExtra("budget", 0)
            // 0 = derive the budget from the clip length (about three seconds of
            // streaming per second of video); an explicit --ei budget still wins.
            val budgetMs = if (budgetSec > 0) budgetSec * 1000L else 0L
            Log.i(TAG, "headless download requested: $download size=$size step=${step}s budget=${budgetMs}ms")
            lifecycleScope.launch { startDownload(download, size, step, budgetMs) }
        } else if (play != null) {
            Log.i(TAG, "headless playback requested: $play")
            lifecycleScope.launch { startPlayback(play) }
        }
    }

    // --- Playback ------------------------------------------------------------

    private fun play(item: SdMediaItem) {
        lifecycleScope.launch { startPlayback(item.name, item.durationSec) }
    }

    private suspend fun startPlayback(filepath: String, durationSec: Int = 0) {
        if (!AppSession.client.hasSession) {
            toast("請先連接相機")
            return
        }
        withContext(Dispatchers.IO) { AppSession.client.stopLiveStream() }
        binding.playerPanel.visibility = View.VISIBLE
        binding.tvSelectedClip.text = "已選取 · ${filepath.take(14)}"
        binding.btnPlayPause.isEnabled = true
        binding.btnDownload.isEnabled = true
        binding.seekBar.isEnabled = true
        playingFile = filepath
        if (needsFreshSession() && !reopenSession()) {
            binding.tvSdStatus.text = "無法重新連線相機，請返回上一頁後重試"
            return
        }
        replayFrameSeen = false
        AppSession.client.startVideoReader()
        val ok = withContext(Dispatchers.IO) { AppSession.sdMedia.startPlayback(filepath) }
        Log.i(TAG, "playback start($filepath) -> $ok")
        binding.tvSdStatus.text = if (ok) "已送出播放要求 · 等待錄影畫面" else "無法開始播放，請重新選取"
        if (ok) startPlaybackMonitor(filepath, durationSec)
    }

    /**
     * True when this P2P session has already asked the camera for a replay.
     *
     * The camera serves one replay per session (docs/P2P_SD_PLAYBACK.md §4.2),
     * so a second request on the same session is expected to be acknowledged
     * and then ignored — which is precisely how it behaved when measured on
     * 2026-09-19: the session's first replay returned media, every later one
     * returned nothing.
     */
    private fun needsFreshSession(): Boolean = AppSession.client.replaysOnThisSession > 0

    /**
     * Replace the current P2P session with a new one, so the next replay meets
     * a camera that has not replayed yet.
     *
     * The live view does not lose anything by this: the caller has already
     * stopped the live stream, and coming back to [MainActivity] re-probes the
     * session, finds it alive and reuses it.
     */
    private suspend fun reopenSession(): Boolean {
        val device = AppSession.selectedDevice
        if (device == null) {
            Log.w(TAG, "cannot reopen the session: no camera selected")
            return false
        }
        Log.i(
            TAG,
            "reopening the P2P session: this session has sent " +
                "${AppSession.client.replaysOnThisSession} replay request(s)",
        )
        binding.tvSdStatus.text = "正在重新連線相機，以取得新的播放通道…"
        return withContext(Dispatchers.IO) {
            runCatching {
                AppSession.client.fullClose()
                CameraSessionConnector.establish(AppSession.client, device.uid, device.password)
                    .getOrThrow()
            }.onFailure { Log.e(TAG, "session reopen failed", it) }.isSuccess
        }
    }

    /**
     * Watch a replay until it ends, so the screen can say that it ended.
     *
     * A replay carries no length: the camera sends records and then stops, and
     * nothing in the last record announces it. Without this the screen kept
     * whatever the surface last held -- the final frame, or nothing at all --
     * and looked identical to a hang. The reader does produce the signal
     * (a declared payload that never arrived, then silence); until now only
     * [SdClipDownloader] consumed it.
     *
     * The status line distinguishes four outcomes, because "waiting", "playing",
     * "finished" and "never got a picture" call for different reactions:
     *  - a record arrived on the replay channel -> "播放中",
     *  - the stream ended    -> "播放結束",
     *  - the budget expired  -> "已停止等待",
     *  - never a record      -> "沒有收到畫面" prefixed to either ending.
     *
     * "Playing" is decided from [replayFrameSeen] -- records off channel 4 --
     * and not from the decoder. The decoder renders whatever reaches it, and
     * the live stream is still draining when this screen opens, so a decoder
     * frame is not evidence that the *recording* arrived. Using it as one is
     * what made an empty replay report "已停止等待" with no "沒有收到畫面"
     * warning, and it would also defeat the retry below, which must not fire
     * once the recording is genuinely playing.
     *
     * [SdReplayRetry] re-sends the request when it goes unanswered; an empty
     * replay is the camera's normal intermittency, not a reason to give up
     * (docs/P2P_SD_PLAYBACK.md §6.2).
     */
    private fun startPlaybackMonitor(filepath: String, durationSec: Int) {
        playbackMonitorJob?.cancel()
        // While a clip has produced nothing, the wait is owned by the retry
        // policy: the camera needs its recovery window before the second
        // attempt, and the clip's own budget is shorter than that.
        val budgetMs = maxOf(
            ClipPlaybackMonitor.budgetMsFor(durationSec),
            SdReplayRetry.WAITING_BUDGET_MS,
        )
        var monitor = ClipPlaybackMonitor(System.currentTimeMillis(), budgetMs)
        var attempts = 1
        var lastAttemptAtMs = System.currentTimeMillis()
        Log.i(TAG, "playback monitor: budget=${budgetMs}ms clipDuration=${durationSec}s file=$filepath")
        playbackMonitorJob = lifecycleScope.launch {
            var announcedPlaying = false
            while (true) {
                delay(ClipPlaybackMonitor.POLL_MS)
                if (downloading.get()) return@launch
                val now = System.currentTimeMillis()
                if (replayFrameSeen && !announcedPlaying) {
                    announcedPlaying = true
                    binding.tvSdStatus.text = "播放中 · ${filepath.take(14)}"
                }
                when (SdReplayRetry.decide(replayFrameSeen, attempts, now - lastAttemptAtMs)) {
                    SdReplayRetry.Decision.RESEND -> {
                        val waitedMs = now - lastAttemptAtMs
                        attempts++
                        lastAttemptAtMs = now
                        Log.w(
                            TAG,
                            "replay produced nothing after ${waitedMs}ms; reopening the session and " +
                                "re-asking (attempt $attempts/${SdReplayRetry.MAX_ATTEMPTS}) for $filepath",
                        )
                        binding.tvSdStatus.text =
                            "相機沒有回傳錄影畫面，正在重新連線重試…（$attempts/${SdReplayRetry.MAX_ATTEMPTS}）"
                        if (!reopenSession()) {
                            return@launch endPlayback(false, "無法重新連線相機", filepath)
                        }
                        replayFrameSeen = false
                        AppSession.client.startVideoReader()
                        withContext(Dispatchers.IO) { AppSession.sdMedia.startPlayback(filepath) }
                        // Each re-issued replay is a fresh start, so its budget
                        // starts again: the old deadline would otherwise cut the
                        // attempt short before the camera had a chance to send.
                        monitor = ClipPlaybackMonitor(System.currentTimeMillis(), budgetMs)
                        continue
                    }
                    SdReplayRetry.Decision.GIVE_UP -> {
                        Log.w(
                            TAG,
                            "replay produced nothing after $attempts request(s); giving up on $filepath",
                        )
                        return@launch endPlayback(replayFrameSeen, "相機未回傳錄影畫面（已重試 $attempts 次）", filepath)
                    }
                    SdReplayRetry.Decision.WAIT -> {
                        // The camera ignores everything for about a minute after a
                        // replay (§4.2), so the retry is a wait rather than a quick
                        // re-send. Without a countdown the screen looks hung for
                        // that whole minute.
                        val seconds = SdReplayRetry.secondsUntilRetry(attempts, now - lastAttemptAtMs)
                        if (!replayFrameSeen && !announcedPlaying && seconds > 0) {
                            binding.tvSdStatus.text =
                                "相機沒有回傳畫面 · 等待相機回復後自動重試（約 $seconds 秒）"
                        }
                    }
                }
                when (monitor.onPoll(AppSession.client.consumeEndOfStream(), now)) {
                    ClipPlaybackOutcome.KEEP_WAITING -> Unit
                    ClipPlaybackOutcome.FINISHED_END_OF_FILE ->
                        return@launch endPlayback(replayFrameSeen, "播放結束", filepath)
                    ClipPlaybackOutcome.FINISHED_TIMEOUT ->
                        return@launch endPlayback(replayFrameSeen, "已停止等待（相機未回報結束）", filepath)
                }
            }
        }
    }

    /**
     * Leave the screen in a state that explains itself.
     *
     * The replay context is released here rather than left to the next entry:
     * the camera refuses new commands for roughly 50 s after a replay that was
     * never stopped (docs/P2P_SD_PLAYBACK.md 4.2), so a finished clip must close
     * its own context.
     */
    private suspend fun endPlayback(everRendered: Boolean, reason: String, filepath: String) {
        val message = if (everRendered) "$reason · ${filepath.take(14)}" else "沒有收到畫面 · $reason"
        Log.i(TAG, "playback ended: $message")
        binding.tvSdStatus.text = message
        binding.seekBar.isEnabled = false
        withContext(Dispatchers.IO) { AppSession.sdMedia.stopReplay() }
    }

    /**
     * A decoder failure has to be visible where the user is looking, not only in
     * a toast that fades: the surface it failed on stays empty, and an empty
     * surface is exactly what the user reports as a stuck or green picture.
     */
    private fun onDecoderError(message: String) {
        Log.w(TAG, "decoder error: $message")
        playbackMonitorJob?.cancel()
        runOnUiThread {
            binding.tvSdStatus.text = "無法解碼這段錄影 · $message"
            Toast.makeText(this, message, Toast.LENGTH_LONG).show()
        }
    }

    private fun togglePlayPause() {
        val f = playingFile ?: return
        lifecycleScope.launch {
            val ok = withContext(Dispatchers.IO) { AppSession.sdMedia.pausePlayback(f) }
            Log.i(TAG, "pause($f) -> $ok")
        }
    }

    // --- cmd=4120 investigation ------------------------------------------------

    /**
     * Test whether the `trans_cmd_string.cgi?cmd=4120` family can put the camera
     * into SD file playback.
     *
     * Runs in four stages, each of which produces evidence on its own:
     *  1. read back every `cmd=4120` getter, so the family names its own fields;
     *  2. open the clip *without* the mode switch and record the first frame's
     *     sequence number as the control;
     *  3. issue the candidate mode-switch setters and log every answer;
     *  4. open the clip again — [VideoFrameAssembler] compares the two opening
     *     sequence numbers and prints a RECORDED / LIVE RELAY verdict.
     *
     * If stage 4 says RECORDED, the download proceeds to completion.
     */
    private suspend fun run4120Investigation(filepath: String, targetSize: Long) {
        if (!AppSession.client.hasSession) {
            toast("請先連接相機")
            return
        }
        val repo = AppSession.sdMedia
        AppSession.liveStreamingEnabled.set(false)
        withContext(Dispatchers.IO) { AppSession.client.stopLiveStream() }
        AppSession.client.startVideoReader()
        playingFile = filepath

        Log.i(TAG, "=== stage 1: cmd=4120 getter sweep ===")
        withContext(Dispatchers.IO) { repo.probeCommandFamily4120() }

        Log.i(TAG, "=== stage 2: control open (no mode switch) ===")
        withContext(Dispatchers.IO) {
            repo.stopPlayback()
            AppSession.client.resetVideoStream()
            repo.startPlayback(filepath)
        }
        kotlinx.coroutines.delay(4_000)

        Log.i(TAG, "=== stage 3: cmd=4120 mode-switch setters ===")
        withContext(Dispatchers.IO) {
            repo.stopPlayback()
            repo.switchToFilePlaybackMode(filepath)
        }

        Log.i(TAG, "=== stage 4: open after mode switch (provenance verdict follows) ===")
        withContext(Dispatchers.IO) {
            AppSession.client.resetVideoStream()
            repo.startPlayback(filepath)
        }
        kotlinx.coroutines.delay(5_000)

        Log.i(TAG, "=== stage 5: full download attempt ===")
        startDownload(filepath, targetSize)
    }

    // --- Download ------------------------------------------------------------

    private fun downloadCurrent() {
        val item = items.firstOrNull { it.name == playingFile } ?: return
        lifecycleScope.launch { startDownload(item.name, item.sizeBytes) }
    }

    /**
     * Pull a whole SD clip over the channel-4 replay.
     *
     * The clip's recorded size and duration are resolved first (from the intent
     * extras when supplied headlessly, otherwise from the camera's own index),
     * then [SdClipDownloader] drains the replay until the camera stops, the clip
     * size is reached, or the wall-clock budget — about three seconds of
     * streaming per second of video — runs out. The stitched MP4 is exported to
     * DCIM/O-KAM.
     */
    private suspend fun startDownload(
        filepath: String,
        targetSize: Long = 0L,
        stepSec: Int = SdClipDownloader.DEFAULT_STEP_SEC,
        budgetMs: Long = 0L,
    ) {
        if (!AppSession.client.hasSession) {
            toast("請先連接相機")
            return
        }

        // Session prep: stop the live stream so its keep-alive loop does not
        // re-select the live channel mid-replay. The replay itself arrives on the
        // SD channel (4), which SdMediaRepository.startDownload selects.
        AppSession.liveStreamingEnabled.set(false)
        withContext(Dispatchers.IO) { AppSession.client.stopLiveStream() }
        // A download is a replay, and the camera serves one replay per session
        // (docs/P2P_SD_PLAYBACK.md §4.2). Without this the download ran on a
        // session that had already replayed — the preview the user just watched,
        // or an earlier download — and the camera acknowledged the request and
        // sent nothing, which the downloader reports as "no strategy produced
        // data" and the screen as "下載失敗". The playback path has reopened the
        // session for exactly this reason since 2026-09-19; the download path
        // did not, and that is the failure that was reported.
        if (needsFreshSession()) {
            Log.i(TAG, "download needs a fresh session; reopening before the replay")
            if (!reopenSession()) {
                toast("無法重新連線相機，請返回上一頁後重試")
                return
            }
        }
        AppSession.client.startVideoReader()
        playingFile = filepath
        replayFrameSeen = false
        // One owner per session. Selecting a clip starts the playback monitor,
        // and it keeps polling — and retrying, and reopening the session — while
        // a download runs. Measured 2026-09-19: it reopened the session in the
        // middle of the download's own recovery wait, and the download then
        // continued on a session the monitor had just replaced.
        playbackMonitorJob?.cancel()
        playbackMonitorJob = null

        val (recordedBytes, durationSec) = resolveClipMetadata(filepath, targetSize)
        val dir = Mp4RecordMuxer.appMoviesDir(this)
        // Pin the output to a bare filename: the clip name reaches here via
        // intent extras on debug builds, so a value like "../foo" must not let
        // the write escape the app's Movies dir.
        val safeName = filepath.substringAfterLast('/').substringAfterLast('\\').replace(".mp4", "")
        val out = File(dir, "OKAM_$safeName.mp4")
        val mux = Mp4RecordMuxer(out.absolutePath, 2304, 1296)
        muxer = mux
        val engine = SdClipDownloader(
            client = AppSession.client,
            repo = AppSession.sdMedia,
            muxer = mux,
            filepath = filepath,
            targetBytes = recordedBytes,
            clipDurationSec = durationSec,
            stepSec = stepSec,
            budgetMs = budgetMs,
        )
        downloader = engine
        downloading.set(true)
        Log.i(TAG, "download start -> ${out.absolutePath} target=$recordedBytes duration=${durationSec}s")
        toast("正在下載所選錄影…")

        // A download that has to wait out the camera's recovery (§4.2) spends up
        // to a minute saying nothing, and a download that stalls is the failure
        // being reported. Both look the same without a counter.
        val progressJob = lifecycleScope.launch {
            while (downloading.get()) {
                delay(1_000)
                val kb = engine.bytesSoFar / 1024
                binding.tvSdStatus.text =
                    if (kb > 0) "正在下載… ${kb} KB" else "正在等待相機回傳資料…"
            }
        }

        val report = runCatching { engine.run() }
            .onFailure { Log.e(TAG, "download loop failed", it) }
            .getOrNull()
        progressJob.cancel()
        binding.tvSdStatus.text = ""

        downloading.set(false)
        downloader = null
        mux.close()
        val exported = mux.exportToGallery(this)
        muxer = null
        // Release the camera's replay context (`streamid=17&`); the downloader
        // sends it too, on every exit path, but a final one costs nothing.
        withContext(Dispatchers.IO) { AppSession.sdMedia.stopReplay() }

        val bytes = mux.bytesWritten
        val pct = report?.percentOf(recordedBytes) ?: 0
        Log.i(
            TAG,
            "download finished: bytes=$bytes/$recordedBytes ($pct%) samples=${mux.samples} " +
                "audio=${mux.audioSamples} (${mux.audioBytes}B ${mux.audioTimelineMs}ms) " +
                "duration=${mux.durationMs}ms steps=${report?.steps} " +
                "dup=${report?.duplicatesDropped} reason=${report?.endReason} " +
                "strategy=${report?.strategy} gallery=$exported",
        )
        // Completeness is decided by *why the transfer ended*, not by comparing
        // bytes against the listing's size or seconds against its duration.
        // `recordedBytes` is the whole file including an audio track the mp4 does
        // not carry (measured 2026-09-19: a complete 5-minute segment read 86%),
        // and the listing's duration is the gap to the next clip, not the clip's
        // own length (a complete 56-frame event clip is 3.7 s of video while the
        // listing says 5 s). Only "the budget ran out" means the camera was cut
        // off mid-transfer.
        val seconds = (mux.durationMs / 1000).toInt()
        val cutOff = report?.endReason?.contains("budget", ignoreCase = true) == true
        toast(
            when {
                exported == null || mux.samples <= 0 -> "相機沒有回傳這段的資料，請稍候再試一次"
                cutOff -> "只收到 ${seconds} 秒，傳輸被時間上限中斷，請再試一次"
                mux.audioSamples > 0 ->
                    "已儲存 DCIM/O-KAM/${exported.name} · ${seconds} 秒 · ${mux.samples} 幀 · 含音訊"
                else -> "已儲存 DCIM/O-KAM/${exported.name} · ${seconds} 秒 · ${mux.samples} 幀（無音訊）"
            },
        )
    }

    /**
     * Recorded byte size and clip length. Intent-supplied values win (headless
     * runs already know them); anything missing is asked of the camera.
     */
    private suspend fun resolveClipMetadata(filepath: String, targetSize: Long): Pair<Long, Int> {
        val known = items.firstOrNull { it.name == filepath }
        var size = targetSize.takeIf { it > 0 } ?: known?.sizeBytes ?: 0L
        var duration = known?.durationSec ?: 0
        if (size <= 0L || duration <= 0) {
            runCatching {
                withContext(Dispatchers.IO) {
                    val listed = AppSession.sdMedia.queryFiles(filepath.take(8))
                        .firstOrNull { it.name == filepath }
                    if (size <= 0L) size = listed?.sizeBytes ?: 0L
                    if (duration <= 0) duration = listed?.durationSec ?: 0
                    if (duration <= 0) duration = AppSession.sdMedia.queryClipDuration(filepath)
                }
            }.onFailure { Log.w(TAG, "clip metadata lookup failed: ${it.message}") }
        }
        Log.i(TAG, "clip metadata: $filepath size=${size}B duration=${duration}s")
        return size to duration
    }

    // --- SD query ------------------------------------------------------------

    private fun showDatePicker() {
        val today = Calendar.getInstance()
        DatePickerDialog(
            this,
            { _, year, month, day ->
                selectedDate = "%04d%02d%02d".format(year, month + 1, day)
                binding.etDate.setText(selectedDate)
                queryMedia()
            },
            today.get(Calendar.YEAR), today.get(Calendar.MONTH), today.get(Calendar.DAY_OF_MONTH),
        ).apply {
            show()
            getButton(DatePickerDialog.BUTTON_POSITIVE).setTextColor(getColor(R.color.ci_accent))
            getButton(DatePickerDialog.BUTTON_NEGATIVE).setTextColor(getColor(R.color.ci_muted))
        }
    }

    private fun queryMedia() {
        if (!AppSession.client.hasSession) {
            binding.tvSdStatus.text = "請先連接相機，再查看 SD 錄影"
            return
        }
        val requested = binding.etDate.text.toString().trim().replace("-", "").takeIf { it.length == 8 } ?: selectedDate
        queryJob?.cancel()
        items = emptyList()
        binding.listMedia.adapter = null
        binding.tvSdStatus.text = requested?.let { "正在讀取 ${prettyDate(it)} 的錄影清單…" } ?: "正在讀取錄影清單…"
        queryJob = lifecycleScope.launch {
            try {
                var view = withContext(Dispatchers.IO) {
                    AppSession.sdMedia.queryCard(requested) { pagesRead, pagesPlanned ->
                        // Runs on the walk's thread; the screen is on the main one.
                        runOnUiThread { showQueryProgress(pagesRead, pagesPlanned) }
                    }
                }
                // A walk that read nothing is a camera that is not answering,
                // and a fresh session is the documented cure (§4.2) — the wedge
                // outlives the session that caused it: measured 2026-09-19, a
                // brand-new session had its live stream flowing while every
                // channel-0 write failed, so the card could not be listed and
                // nothing could be downloaded. One reconnect instead of a screen
                // that stays broken until the app is restarted.
                if (view.unreadable) {
                    Log.w(TAG, "listing read nothing; reopening the session and reading once more")
                    binding.tvSdStatus.text = "相機沒有回應，正在重新連線後再讀一次…"
                    if (reopenSession()) {
                        view = withContext(Dispatchers.IO) { AppSession.sdMedia.queryCard(requested) }
                    }
                }
                renderCard(view, requested)
            } catch (e: CancellationException) { throw e
            } catch (e: Exception) {
                Log.e(TAG, "query failed", e)
                binding.tvSdStatus.text = "無法讀取錄影清單，請重新整理"
            }
        }
    }

    /**
     * The walk is one page at a time over P2P and takes tens of seconds on a
     * full card (52 pages on 2026-09-19). A count is the difference between
     * "still reading" and "stuck", which is what a single unchanging line
     * looked like.
     */
    private fun showQueryProgress(pagesRead: Int, pagesPlanned: Int) {
        if (queryJob?.isActive != true) return
        binding.tvSdStatus.text = "正在讀取錄影清單…（第 $pagesRead/$pagesPlanned 頁）"
    }

    /**
     * Put one walk of the card on screen, and say which day it is showing.
     *
     * The camera decides which days exist; a request for a day it never
     * recorded falls back to the newest day that does, and the screen names
     * that day rather than leaving an empty list under the date the user typed.
     * "The camera did not answer" and "the card holds nothing" are separate
     * messages because they call for different actions.
     */
    private fun renderCard(view: SdCardView, requested: String?) {
        selectedDate = view.date
        binding.etDate.setText(view.date ?: "")
        binding.btnSelectDate.text = view.date?.let { prettyDate(it) } ?: "選擇日期"
        items = view.items
        showItems(items)
        val range = view.dates.lastOrNull()?.let { "${prettyDate(it)} ~ ${prettyDate(view.dates.first())}" }
        val suffix = if (view.truncated && !view.unreadable) "（清單可能不完整）" else ""
        binding.tvSdStatus.text = when {
            view.unreadable -> "讀不到相機的錄影清單（相機沒有回應）· 請確認連線後重新整理"
            view.recordsOnCard == 0 -> "相機記憶卡上沒有錄影"
            view.items.isEmpty() ->
                "記憶卡上沒有 ${prettyDate(requested ?: view.date.orEmpty())} 的錄影 · " +
                    "卡上有錄影的日期：${range ?: "—"}"
            view.fellBack ->
                "${prettyDate(requested ?: "")} 沒有錄影 · 顯示最新有錄影的 ${prettyDate(view.date.orEmpty())}，" +
                    "共 ${view.items.size} 段$suffix"
            else -> "${view.items.size} 段錄影 · ${prettyDate(view.date.orEmpty())} · 點擊選取$suffix"
        }
        Log.i(TAG, "sd screen: showing=${view.date} items=${view.items.size} requested=$requested truncated=${view.truncated}")
    }

    /** `20260919` -> `2026-09-19`, for anything the user reads. */
    private fun prettyDate(date: String): String =
        if (date.length == 8) "${date.take(4)}-${date.substring(4, 6)}-${date.takeLast(2)}" else date

    private fun showItems(list: List<SdMediaItem>) {
        val labels = list.map {
            val kind = when (it.type.name) { "PHOTO" -> "照片"; "EVENT" -> "事件錄影"; else -> "連續錄影" }
            "${it.startTime}  ·  $kind" + if (it.durationSec > 0) "\n${it.durationSec / 60} 分 ${it.durationSec % 60} 秒" else "\n時長尚未取得"
        }
        binding.listMedia.adapter = ArrayAdapter(this, R.layout.item_sd_media, labels)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putString("date", selectedDate)
        super.onSaveInstanceState(outState)
    }

    // --- Surface callbacks ---------------------------------------------------

    override fun surfaceCreated(holder: SurfaceHolder) {
        Log.i(TAG, "surfaceCreated")
        if (headlessDownload) return
        decoder = H264SurfaceDecoder(holder.surface, ::onDecoderError).also { it.start() }
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) = Unit

    override fun surfaceDestroyed(holder: SurfaceHolder) {
        decoder?.close()
        decoder = null
    }

    private fun toast(msg: String) {
        runOnUiThread { Toast.makeText(this, msg, Toast.LENGTH_SHORT).show() }
        Log.i(TAG, msg)
    }

    override fun onDestroy() {
        super.onDestroy()
        playbackMonitorJob?.cancel()
        playbackMonitorJob = null
        if (AppSession.client.onVideoFrame === playbackFrameCallback) {
            AppSession.client.onVideoFrame = null
        }
        downloading.set(false)
        downloader = null
        muxer?.let { runCatching { it.close() } }
        muxer = null
        decoder?.close()
        decoder = null
    }
}
