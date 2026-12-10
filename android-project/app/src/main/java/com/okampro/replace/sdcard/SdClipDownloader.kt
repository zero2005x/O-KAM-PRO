package com.okampro.replace.sdcard

import android.util.Log
import com.okampro.replace.media.Mp4RecordMuxer
import com.okampro.replace.media.AudioBurstDedup
import com.okampro.replace.media.VideoFrame
import com.okampro.replace.p2p.P2PClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong

/**
 * SD-clip fetch loop.
 *
 * The replay protocol is documented and verified end-to-end in
 * docs/P2P_SD_PLAYBACK.md. In short: the camera is preambled with
 * `livestream.cgi?streamid=17&`, the replay starts with
 * `livestream.cgi?streamid=4&filename=<bare>&offset=<sec>&download=1&`, and the
 * elementary stream **arrives on P2P channel 4** — not on channel 1, where the
 * live feed lives. [SdMediaRepository.startDownload] selects that channel and
 * sends that sequence; this class drains what it produces.
 *
 * Two failure modes shaped the code below:
 *
 *  - `streamid=4` **without** `download=1` relays the LIVE feed and ignores
 *    `filename`, while still answering `result= 0;` and producing real
 *    2304x1296 frames. Nothing structural gives it away — only the timestamp
 *    burned into a decoded frame does — so every recipe and every step here
 *    carries `download=1` and none of them opens the card-playback channel.
 *  - the transfer is slow: about one second of video per three seconds of wall
 *    clock (§4). The drain is therefore bounded by a wall-clock budget derived
 *    from the clip length, the same rule the Python reference applies.
 *
 * Draining is the primary path — the replay streams the file, so the loop rides
 * it until the camera stops. The offset-stepped fallback below is legacy from
 * when the transfer looked like it only ever delivered a single GOP; it is kept
 * because a stalled transfer is still worth retrying further into the clip, and
 * every step it sends is a channel-4 `download=1` replay.
 *
 * Two properties keep the loop honest about a step size nobody has measured:
 *
 *  - Frames replayed after a seek are fingerprinted and dropped, so a step
 *    command that silently restarts the clip costs a stall rather than a
 *    duplicated GOP.
 *  - The next offset is derived from the capture clock of the frames that just
 *    arrived, so the loop lands exactly past the GOP it drained instead of
 *    guessing a fixed interval. [stepSec] is only the fallback gap used when
 *    the stream carries no usable timestamps — which is the normal case on the
 *    replay channel, whose header zeroes the clock field.
 */
class SdClipDownloader(
    private val client: P2PClient,
    private val repo: SdMediaRepository,
    private val muxer: Mp4RecordMuxer,
    private val filepath: String,
    private val targetBytes: Long,
    private val clipDurationSec: Int,
    private val stepSec: Int = DEFAULT_STEP_SEC,
    private val budgetMs: Long = 0L,
) {

    companion object {
        private const val TAG = "SdDownload"

        const val DEFAULT_STEP_SEC = 1

        /**
         * Budget used when the clip length is unknown. When it *is* known the
         * transfer is budgeted from [wallClockBudgetMs] instead; a caller may
         * always pass an explicit [budgetMs].
         */
        const val DEFAULT_BUDGET_MS = 5 * 60_000L

        /**
         * Wall-clock cost per second of replayed video, measured: a 5 s clip
         * needs roughly 15 s of streaming (docs/P2P_SD_PLAYBACK.md §4).
         */
        const val WALL_SECONDS_PER_VIDEO_SECOND = 3.0

        /** Floor for a fetch budget, so a short clip is not cut off by jitter. */
        const val MIN_WALL_SECONDS = 12.0

        /** Frame silence that marks the end of the GOP the camera just sent. */
        private const val QUIET_MS = 700L
        /** Longest wait for a GOP before declaring the step unproductive. */
        private const val MAX_BURST_MS = 3_500L
        private const val POLL_MS = 50L

        /** Consecutive zero-byte steps before falling through to the next strategy. */
        private const val STALL_STEPS = 3
        /** How far the fallback step may grow when the camera keeps replaying a GOP. */
        private const val MAX_STEP_SEC = 10

        /** Offset ceiling when the clip length could not be discovered. */
        private const val FALLBACK_MAX_OFFSET_SEC = 300

        private const val STEP_TIMEOUT_MS = 1_500
        private const val PROBE_TIMEOUT_MS = 1_500

        /**
         * Frames after a seek that are checked against already-muxed content.
         * Wide enough to cover a full replayed GOP, narrow enough that
         * genuinely identical frames deep inside a static scene still mux.
         */
        private const val DEDUP_WINDOW = 96
        private const val DEDUP_MEMORY = 8_192

        /**
         * How long a productive stream may go quiet before it counts as ended.
         * Far more patient than [QUIET_MS]: once a recipe is actually feeding
         * the file we want to ride it out, not chop it into steps.
         */
        private const val STREAM_IDLE_MS = 6_000L

        /** Settle time after tearing a stream down before opening the next one. */
        private const val RECIPE_SETTLE_MS = 1_200L

        /**
         * Charged against the transfer budget when the camera does not
         * acknowledge a request, because that is roughly what
         * [com.okampro.replace.p2p.P2PClient.queryCgi] spends before giving up.
         *
         * The budget is transfer time and this is not transfer. Measured on the
         * phone 2026-09-19, a 5 s clip's 15 s budget was gone before any data
         * moved — two recipes, each paying a settle plus a failed write — and the
         * download finished with "budget exhausted" without having given the
         * camera a real chance to stream.
         */
        private const val ACK_FAILURE_MS = 5_000L

        /**
         * How long to leave the camera alone when nothing streams at all, before
         * one more attempt.
         *
         * docs/P2P_SD_PLAYBACK.md §4.2: about a minute during which the camera
         * acknowledges nothing after a replay, and reconnecting does not reset
         * it. The common download is "watch the clip, then save it", which lands
         * inside exactly that window — the preview's own replay is what the
         * download queues behind.
         */
        private const val RECOVERY_WAIT_MS = 45_000L

        /**
         * Transfer rate assumed when the budget is derived from the clip's
         * **size**, in bytes per second.
         *
         * The duration-based rule alone ([WALL_SECONDS_PER_VIDEO_SECOND], from
         * the Pi's CS2 measurement of ~4.5 kB/s) is the wrong shape for a
         * download: what has to move is the file, not the video's running time,
         * and the phone moves it far faster than the Pi did — 3,624,372 B in
         * about 59 s, roughly 61 kB/s. Measured 2026-09-19: a 5 s / 410 kB event
         * clip was given 15 s, streamed 401,561 B of it and was cut off at 3 of
         * its 5 seconds, while a 5-minute / 4.2 MB segment finished comfortably.
         *
         * 8 kB/s is deliberately far below the measured rate: it is a floor for
         * a camera that is busy or slow, not an expectation to tune against.
         */
        const val MIN_TRANSFER_BYTES_PER_SEC = 8_000L

        /**
         * Wall-clock budget for a clip of [videoSeconds] and [sizeBytes].
         *
         * The largest of three answers: the minimum that makes a request worth
         * making, the duration rule after `tools/okam-watch/lib/sdclip.py`, and
         * the size at [MIN_TRANSFER_BYTES_PER_SEC]. A caller that knows neither
         * gets [DEFAULT_BUDGET_MS].
         */
        fun wallClockBudgetMs(videoSeconds: Int, sizeBytes: Long = 0L): Long {
            val byDuration = maxOf(MIN_WALL_SECONDS, videoSeconds.coerceAtLeast(0) * WALL_SECONDS_PER_VIDEO_SECOND)
            val bySize = if (sizeBytes > 0) sizeBytes.toDouble() / MIN_TRANSFER_BYTES_PER_SEC else 0.0
            return (maxOf(byDuration, bySize) * 1000).toLong()
        }

        /** Budget to use when the caller did not pin one. */
        fun defaultBudgetMs(videoSeconds: Int, sizeBytes: Long = 0L): Long =
            if (videoSeconds > 0 || sizeBytes > 0) wallClockBudgetMs(videoSeconds, sizeBytes) else DEFAULT_BUDGET_MS

        /**
         * Ways to open the clip, tried in order until one acknowledges and streams.
         *
         * Every recipe is the verified channel-4 `download=1` replay
         * ([SdMediaRepository.startDownload]); the second only differs by
         * omitting the `streamid=17&` preamble, for a firmware that dislikes it.
         *
         * The earlier `record_fastplay.cgi` and bare-`streamid=4` recipes are
         * gone: the first is answered `resuvar cgi="not support";` on this
         * firmware and the second relays the live feed, which must never be
         * written to a file that claims to be a recording
         * (docs/P2P_SD_PLAYBACK.md §5).
         */
        private val START_RECIPES: List<StartRecipe> = listOf(
            StartRecipe("replay-download") { repo, file ->
                repo.startDownload(file)
            },
            StartRecipe("replay-download-no-preamble") { repo, file ->
                repo.startDownload(file, preamble = false)
            },
        )

        /**
         * Timeline-advance candidates, tried in order. Both re-issue the
         * channel-4 replay at a later offset in **seconds**; neither may omit
         * `download=1`, because that form silently relays live video.
         *
         * `playback.cgi?status=2&offset=N` — once the leading candidate — is not
         * in this list: this firmware answers `var cgi="not support"` to it, and
         * [SdClipDownloader] still probes it once per run so that stays on the
         * record rather than in a comment.
         */
        private val STRATEGIES: List<Strategy> = listOf(
            Strategy("replay-offset") { _, file, offset, _ ->
                listOf("livestream.cgi?streamid=4&filename=$file&offset=$offset&download=1&")
            },
            Strategy("replay-offset-preamble") { _, file, offset, _ ->
                listOf(
                    SdMediaRepository.STREAM_REPLAY_CGI,
                    "livestream.cgi?streamid=4&filename=$file&offset=$offset&download=1&",
                )
            },
        )

        private class Strategy(
            val name: String,
            val cgi: (SdMediaRepository, String, Int, Long) -> List<String>,
        )

        private class StartRecipe(
            val name: String,
            val open: suspend (SdMediaRepository, String) -> Boolean,
        )
    }

    /** Outcome of one [run]. */
    data class Report(
        val bytes: Long,
        val frames: Long,
        val duplicatesDropped: Long,
        val steps: Int,
        val offsetReachedSec: Int,
        val strategy: String,
        val endReason: String,
        /** Audio records routed to the audio track. */
        val audioFrames: Long = 0,

        /** Audio records dropped as repeats of an earlier burst. */
        val audioDuplicates: Long = 0,
    ) {
        fun percentOf(target: Long): Int =
            if (target > 0) ((bytes * 100) / target).toInt().coerceAtMost(100) else 0
    }

    private val bytes = AtomicLong(0)
    private val frames = AtomicLong(0)

    /** Audio records seen; they travel to their own track (see [onFrame]). */
    private val audioFrames = AtomicLong(0)

    /** Audio records dropped as repeats of the previous burst. */
    private val audioDuplicates = AtomicLong(0)

    /** Position-wise repeat detection for audio across stepped fetches. */
    private val audioDedup = AudioBurstDedup()
    private val duplicates = AtomicLong(0)
    private val lastFrameAt = AtomicLong(0)
    private val framesSinceSeek = AtomicInteger(Int.MAX_VALUE)
    private val timelineEndReached = AtomicBoolean(false)

    /** Set when the reader reported the replay's truncated tail packet. */
    private val truncatedTail = AtomicBoolean(false)

    // Per-burst counters, reset by beginBurst().
    private val burstFrames = AtomicInteger(0)
    private val burstDuplicates = AtomicInteger(0)

    /** Capture clock of the very first frame of the clip = playback offset 0. */
    private val clipBaseCaptureUs = AtomicLong(VideoFrame.NO_TIMESTAMP)

    /** Capture clock of the furthest frame muxed so far; drives [nextOffset]. */
    private val lastMuxedCaptureUs = AtomicLong(VideoFrame.NO_TIMESTAMP)

    /** Insertion-ordered fingerprints of muxed payloads, capped at [DEDUP_MEMORY]. */
    private val seen = object : LinkedHashMap<Long, Boolean>(1024, 0.75f, false) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Long, Boolean>) = size > DEDUP_MEMORY
    }

    @Volatile
    private var probedStrategies = 0

    /** Bytes muxed so far (progress polling from the UI). */
    val bytesSoFar: Long get() = bytes.get()

    /**
     * When the transfer budget runs out.
     *
     * A field rather than a value threaded through the call chain, because time
     * spent waiting for the camera to start answering is not transfer time and
     * has to be handed back ([grant]). The first version fixed the deadline
     * before any of that waiting, so setup could consume the whole budget.
     */
    private var deadlineMs = 0L

    /** Give [ms] of waiting back to the transfer budget. */
    private fun grant(ms: Long) {
        deadlineMs += ms
    }

    /**
     * Feed one selected-channel record. Called from the P2P reader thread; everything it
     * touches is either atomic or guarded by [seen].
     */
    fun onFrame(frame: VideoFrame) {
        lastFrameAt.set(System.currentTimeMillis())
        if (frame.isAudio) {
            // Audio shares the replay channel and the same record header; the
            // camera marks it 0x09 where video is 0x10 (SdAudio). It goes to its
            // own track and is deliberately not counted as video bytes or as a
            // frame for the offline-dedup window.
            //
            // It does need its own duplicate suppression, and for the same
            // reason the video has one: `offset` is accepted and ignored by this
            // firmware (docs/P2P_SD_PLAYBACK.md §4.1), so every step of the
            // fallback re-fetches the *same* head of the clip. Measured
            // 2026-09-20: a 5.6 s clip came out with 45.6 s of audio — 356
            // frames where the clip has 44 — because each of the 7 steps
            // appended the same audio again.
            if (audioDedup.isDuplicate(frame.fingerprint)) {
                audioDuplicates.incrementAndGet()
                return
            }
            // The muxer refuses audio that would outlive the video it belongs
            // to; that is another form of duplicate, not a lost frame.
            if (muxer.addAudioFrame(frame)) audioFrames.incrementAndGet()
            else audioDuplicates.incrementAndGet()
            return
        }
        if (frame.isTimelineControl) {
            if (frame.isTimelineEnd) {
                timelineEndReached.set(true)
                Log.i(TAG, "camera timeline EOF received (type=0x64)")
            } else {
                Log.i(TAG, "camera timeline stream started (type=0x63)")
            }
            return
        }
        if (!frame.isVideo) return
        val idx = framesSinceSeek.getAndIncrement()
        if (idx < DEDUP_WINDOW && isReplay(frame)) {
            duplicates.incrementAndGet()
            burstDuplicates.incrementAndGet()
            return
        }
        if (!muxer.addFrame(frame)) return
        bytes.addAndGet(frame.payload.size.toLong())
        frames.incrementAndGet()
        burstFrames.incrementAndGet()
        val capture = frame.captureUs
        if (capture != VideoFrame.NO_TIMESTAMP) {
            clipBaseCaptureUs.compareAndSet(VideoFrame.NO_TIMESTAMP, capture)
            lastMuxedCaptureUs.set(capture)
        }
    }

    private fun isReplay(frame: VideoFrame): Boolean = synchronized(seen) {
        seen.put(frame.fingerprint, true) != null
    }

    /**
     * Fetch the clip.
     *
     * Wrapped in a `finally` that sends `livestream.cgi?streamid=17&`: the camera
     * holds the replay channel until it is told to stop, so a failed, cancelled
     * or budget-exhausted fetch must still release it
     * (docs/P2P_SD_PLAYBACK.md §1).
     */
    suspend fun run(): Report {
        if (!SdMediaRepository.isBareFileName(filepath)) {
            Log.e(
                TAG,
                "refusing to fetch a filename that is not bare: a path separator " +
                    "makes the camera stop acknowledging",
            )
            return Report(0, 0, 0, 0, 0, "none", "invalid filename (must be bare)", 0)
        }
        val budget = if (budgetMs > 0) budgetMs else defaultBudgetMs(clipDurationSec, targetBytes)
        deadlineMs = System.currentTimeMillis() + budget
        val maxOffset =
            if (clipDurationSec > 0) clipDurationSec + 2 * stepSec else FALLBACK_MAX_OFFSET_SEC
        Log.i(
            TAG,
            "start file=$filepath target=${targetBytes}B duration=${clipDurationSec}s " +
                "step=${stepSec}s maxOffset=${maxOffset}s budget=${budget}ms " +
                "channel=${client.readChannel}",
        )
        return try {
            if (primeStream()) {
                val reason = when {
                    truncatedTail.get() -> "truncated tail packet (end of stream)"
                    timelineEndReached.get() -> "camera EOF control 0x64"
                    System.currentTimeMillis() >= deadlineMs -> "wall-clock budget exhausted"
                    else -> "stream ran to completion"
                }
                val report = Report(
                    bytes = bytes.get(), frames = frames.get(),
                    duplicatesDropped = duplicates.get(), steps = 0, offsetReachedSec = 0,
                    strategy = "start-recipe", endReason = reason,
                    audioFrames = audioFrames.get(),
                )
                Log.i(TAG, "done (no stepping needed): $report")
                report
            } else {
                stepThrough(maxOffset)
            }
        } finally {
            // NonCancellable: this must run even when the surrounding coroutine
            // is being torn down, which is exactly when the camera would
            // otherwise be left holding channel 4.
            withContext(NonCancellable + Dispatchers.IO) {
                runCatching { repo.stopReplay() }
                    .onFailure { Log.w(TAG, "stop replay failed: ${it.message}") }
            }
        }
    }

    /** Legacy offset-stepped fallback, reached only when no recipe streams. */
    private suspend fun stepThrough(maxOffset: Int): Report {
        var offset = 0
        var fallbackStep = stepSec
        var strategyIdx = 0
        var zeroGain = 0
        var lastProductiveOffset = 0
        var steps = 0
        var endReason = "budget exhausted"

        while (System.currentTimeMillis() < deadlineMs) {
            val before = bytes.get()
            if (targetBytes > 0 && before >= targetBytes) {
                endReason = "size reached"
                break
            }
            if (offset >= maxOffset) {
                endReason = "clip end (offset ceiling ${maxOffset}s)"
                break
            }

            offset = nextOffset(offset, fallbackStep)
            steps++
            beginBurst()
            sendStep(strategyIdx, offset)
            awaitBurstEnd()

            val gained = bytes.get() - before
            val total = bytes.get()
            Log.i(
                TAG,
                "step #$steps [${STRATEGIES[strategyIdx].name}] offset=${offset}s +${gained}B " +
                    "total=$total/$targetBytes (${if (targetBytes > 0) total * 100 / targetBytes else 0}%) " +
                    "burst=${burstFrames.get()}f dup=${burstDuplicates.get()}f",
            )

            if (gained > 0) {
                zeroGain = 0
                lastProductiveOffset = offset
                continue
            }

            if (truncatedTail.get()) {
                endReason = "truncated tail packet (end of stream)"
                break
            }

            // Only replayed frames came back: the seek landed inside the GOP we
            // already have. Widen the fallback gap before treating this as dead.
            if (burstDuplicates.get() > 0 && fallbackStep < MAX_STEP_SEC) {
                fallbackStep++
                Log.i(TAG, "replay-only burst -> fallback step widened to ${fallbackStep}s")
                continue
            }

            if (++zeroGain < STALL_STEPS) continue

            val next = strategyIdx + 1
            if (next >= STRATEGIES.size) {
                endReason = if (bytes.get() > 0) "end of stream (all strategies stalled)"
                else "no strategy produced data"
                break
            }
            Log.w(
                TAG,
                "'${STRATEGIES[strategyIdx].name}' stalled at offset=${offset}s after " +
                    "$STALL_STEPS empty steps -> '${STRATEGIES[next].name}'",
            )
            strategyIdx = next
            offset = lastProductiveOffset
            fallbackStep = stepSec
            zeroGain = 0
            restartStream(STRATEGIES[strategyIdx].name)
        }

        val report = Report(
            bytes = bytes.get(),
            frames = frames.get(),
            duplicatesDropped = duplicates.get(),
            steps = steps,
            offsetReachedSec = offset,
            strategy = STRATEGIES[strategyIdx].name,
            endReason = endReason,
            audioFrames = audioFrames.get(),
            audioDuplicates = audioDuplicates.get(),
        )
        Log.i(TAG, "done: $report")
        return report
    }

    /**
     * Where to seek next. When the stream carries capture timestamps the answer
     * is exact — one [stepSec] past the last frame that was actually muxed,
     * measured against the first frame of the clip. Otherwise the previous
     * offset is advanced by [fallbackStep], which is the normal path on the
     * replay channel: its header zeroes the clock field, so replayed frames
     * carry no capture time (docs/P2P_SD_PLAYBACK.md §3).
     */
    private fun nextOffset(current: Int, fallbackStep: Int): Int {
        val base = clipBaseCaptureUs.get()
        val last = lastMuxedCaptureUs.get()
        if (base != VideoFrame.NO_TIMESTAMP && last != VideoFrame.NO_TIMESTAMP && last >= base) {
            val playedSec = ((last - base) / 1_000_000L).toInt()
            val candidate = playedSec + stepSec
            if (candidate > current) return candidate
        }
        return current + fallbackStep
    }

    /**
     * Open the clip, trying each [START_RECIPES] entry until one acknowledges and
     * delivers more than a single GOP.
     *
     * Returns true when a recipe produced a continuously flowing stream, in which
     * case the caller should keep draining rather than stepping.
     */
    private suspend fun primeStream(): Boolean {
        var waitedForRecovery = false
        while (true) {
            for ((index, recipe) in START_RECIPES.withIndex()) {
                withContext(Dispatchers.IO) { repo.stopPlayback() }
                delay(RECIPE_SETTLE_MS)
                grant(RECIPE_SETTLE_MS)
                val before = bytes.get()
                beginBurst()
                client.resetVideoStream()
                val opened = withContext(Dispatchers.IO) { recipe.open(repo, filepath) }
                if (!opened) {
                    Log.w(TAG, "recipe '${recipe.name}': camera did not acknowledge the replay request")
                    // Not transfer time: the camera was not answering, and the
                    // budget must not be spent on that.
                    grant(ACK_FAILURE_MS)
                    continue
                }
                if (index == 0) {
                    // Probe the requested playback.cgi once so its support (or the
                    // camera's `cgi="not support"` answer) is on the record.
                    probe(repo.playbackCgi(filepath, SdMediaRepository.STATUS_PLAY, 0))
                }
                awaitBurstEnd()
                val firstBurst = bytes.get() - before

                // Keep draining: the replay streams on past the first GOP, and
                // chopping that into steps would lose data. The wall-clock budget is
                // the only thing that stops it early — the protocol runs at about a
                // third of realtime.
                var flowing = false
                var previous = -1L
                while (bytes.get() != previous) {
                    if (System.currentTimeMillis() >= deadlineMs) {
                        Log.i(TAG, "recipe '${recipe.name}': wall-clock budget reached mid-stream")
                        break
                    }
                    previous = bytes.get()
                    awaitBurstEnd(STREAM_IDLE_MS)
                    if (bytes.get() - before > firstBurst * 2) flowing = true
                }
                val total = bytes.get() - before
                Log.i(
                    TAG,
                    "recipe '${recipe.name}': firstGOP=${firstBurst}B total=${total}B " +
                        "frames=${frames.get()} flowing=$flowing " +
                        "eos=${truncatedTail.get() || timelineEndReached.get()}",
                )
                if ((timelineEndReached.get() && bytes.get() > 0) || truncatedTail.get() ||
                    flowing || (targetBytes > 0 && bytes.get() >= targetBytes)
                ) return true
            }

            // Nothing streamed. The camera is almost certainly still inside the
            // recovery window that follows a replay (§4.2) — the preview the
            // user just watched is a replay — and no amount of re-asking gets
            // past it. Wait it out once, then try the recipes again, with the
            // waiting time handed back to the transfer budget.
            if (waitedForRecovery) break
            waitedForRecovery = true
            Log.w(
                TAG,
                "no recipe streamed; waiting ${RECOVERY_WAIT_MS}ms for the camera to recover " +
                    "(one replay per session, docs/P2P_SD_PLAYBACK.md 4.2) before one last attempt",
            )
            delay(RECOVERY_WAIT_MS)
            grant(RECOVERY_WAIT_MS)
        }
        Log.w(TAG, "no start recipe streamed past the first GOP; falling back to offset stepping")
        return false
    }

    private suspend fun restartStream(forStrategy: String) {
        Log.i(TAG, "restarting file stream for '$forStrategy'")
        beginBurst()
        withContext(Dispatchers.IO) { repo.startDownload(filepath) }
        awaitBurstEnd()
    }

    private fun beginBurst() {
        muxer.markSeekBoundary()
        audioDedup.beginBurst()
        burstFrames.set(0)
        burstDuplicates.set(0)
        framesSinceSeek.set(0)
        lastFrameAt.set(0)
        timelineEndReached.set(false)
        truncatedTail.set(false)
    }

    /** Playback position reached, in ms from the clip start (-1 without a clock). */
    private fun playedSpanMs(): Long {
        val base = clipBaseCaptureUs.get()
        val last = lastMuxedCaptureUs.get()
        return if (base == VideoFrame.NO_TIMESTAMP || last == VideoFrame.NO_TIMESTAMP) -1
        else (last - base) / 1000
    }

    private suspend fun sendStep(strategyIdx: Int, offsetSec: Int) {
        val strategy = STRATEGIES[strategyIdx]
        val cgis = strategy.cgi(repo, filepath, offsetSec, frames.get())
        // A step is just another replay request on the same channel, so re-assert
        // channel 4: a live preview that grabbed it back would otherwise leave
        // this loop reading the live feed and calling it a recording.
        repo.ensureReplayChannel()
        val bit = 1 shl strategyIdx
        if (probedStrategies and bit == 0) {
            probedStrategies = probedStrategies or bit
            for (cgi in cgis) probe(cgi)
        } else {
            // Fire-and-forget: a blocking round trip per GOP would spend the
            // whole download budget waiting on command timeouts.
            for (cgi in cgis) withContext(Dispatchers.IO) { client.writeCgi(cgi, STEP_TIMEOUT_MS) }
        }
    }

    /** Send a CGI once and log the camera's answer, so unsupported commands are visible. */
    private suspend fun probe(cgi: String) {
        val resp = client.queryCgi(cgi, PROBE_TIMEOUT_MS)
        val body = resp?.payload?.toString(Charsets.ISO_8859_1)?.take(160)?.replace('\n', ' ')
        Log.i(
            TAG,
            "probe \"$cgi\" -> cmd=${resp?.commandId?.let { "0x%04x".format(it) } ?: "none"} body=${body ?: "-"}",
        )
    }

    /**
     * Block until the camera stops sending ([QUIET_MS] of frame silence), the
     * replay's truncated tail packet says the stream is over, or the step is
     * declared unproductive ([MAX_BURST_MS]).
     */
    private suspend fun awaitBurstEnd(quietMs: Long = QUIET_MS) {
        val start = System.currentTimeMillis()
        val cap = maxOf(MAX_BURST_MS, quietMs * 2)
        while (true) {
            delay(POLL_MS)
            if (timelineEndReached.get()) return
            // The reader saw a declared payload that never finished arriving: the
            // camera is done, so stop waiting for bytes that will not come.
            if (client.consumeEndOfStream()) {
                truncatedTail.set(true)
                return
            }
            val now = System.currentTimeMillis()
            val last = lastFrameAt.get()
            if (last != 0L && now - last >= quietMs) return
            if (now - start >= cap) return
        }
    }
}
