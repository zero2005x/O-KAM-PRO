package com.okampro.replace.p2p

import android.util.Log
import com.okampro.replace.BuildConfig
import com.okampro.replace.media.VideoFrame
import com.okampro.replace.media.VideoFrameAssembler
import com.vstarcam.JNIApi
import com.vstarcam.app_p2p_api.ClientCommandListener
import com.vstarcam.app_p2p_api.ClientReleaseListener
import com.vstarcam.app_p2p_api.ClientStateListener
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicReference

/**
 * Thin Kotlin wrapper over [com.vstarcam.JNIApi] that owns one camera session.
 *
 * Command replies arrive through [ClientCommandListener.commandListener]. Media
 * is pulled through the native SDK's exported `client_read`, which takes the
 * channel as an ordinary argument — so the channel is chosen here in Kotlin, not
 * inside the prebuilt library.
 *
 * Channels, per docs/P2P_SD_PLAYBACK.md §2:
 *  - 1   live preview (`livestream.cgi?streamid=10&…`);
 *  - 2/3 timeline playback channels used by the official player;
 *  - 4   the **replayed SD recording**, i.e. the reply to
 *        `livestream.cgi?streamid=4&filename=…&download=1&`.
 *
 * The live feed and the replay never share a channel: a reader left on channel 1
 * while a replay runs sees nothing, and the camera stops acknowledging.
 */
class P2PClient : ClientStateListener, ClientCommandListener, ClientReleaseListener {

    companion object {
        const val TAG = "P2PClient"
        const val JNI_TAG = "JNIApi"

        const val CONNECT_TYPE_NORMAL = 126
        const val STATE_ONLINE = 3
        const val CHANNEL_COMMAND = 0
        const val CHANNEL_VIDEO = VideoFrame.CHANNEL_LIVE
        const val CHANNEL_PLAYBACK_PRIMARY = 2
        const val CHANNEL_PLAYBACK_SECONDARY = 3

        /**
         * Replay of a recorded SD file. The same channel number the official
         * player's download parser uses, and the one the verified Python
         * reference reads.
         */
        const val CHANNEL_SD_REPLAY = VideoFrame.CHANNEL_SD_REPLAY
        const val CHANNEL_DOWNLOAD = CHANNEL_SD_REPLAY

        const val LOGIN_RESPONSE = 0x6001
        const val LIVE_START_DIRECT = 0x60D1
        const val LIVE_START_RELAY = 0x6037

        const val LOGIN_CGI = "get_status.cgi?name=admin&"
        const val STREAM_START_CGI = "livestream.cgi?streamid=10&substream=%d&"
        const val STREAM_STOP_CGI = "livestream.cgi?streamid=16&substream=0&"

        /**
         * `livestream.cgi?streamid=17&` — the vendor app's playback preamble and
         * its stop. It both opens and closes the camera's file-playback context:
         * the SD repository sends it before a replay request, and this class
         * sends it before returning to live (docs/P2P_SD_PLAYBACK.md §1).
         */
        const val REPLAY_CONTEXT_CGI = "livestream.cgi?streamid=17&"

        /** `client_read` status for "timed out with nothing to hand over". */
        const val READ_TIMEOUT_STATUS = -3

        /**
         * Per-read timeout. Long enough to idle cheaply, short enough that a
         * channel switch is noticed promptly.
         */
        const val READ_TIMEOUT_MS = 2_000

        /**
         * Consecutive failed reads (negative, and not a plain timeout) before the
         * reader gives up. A single bad status used to end the reader for the
         * life of the process, which reads exactly like "live view is broken
         * until the app is restarted".
         */
        const val MAX_CONSECUTIVE_READ_ERRORS = 20

        /** Pause between failed reads, so a broken channel cannot spin hot. */
        const val READ_ERROR_BACKOFF_MS = 250L

        /** Timeout for the best-effort replay release; it must not stall live view. */
        const val REPLAY_RELEASE_TIMEOUT_MS = 3_000

        /**
         * How long [stopVideoReader] waits for the reader to leave
         * `client_read` before a session is torn down.
         *
         * `client_read` blocks for [READ_TIMEOUT_MS] (2 s) plus scheduling, so
         * this is that plus margin. Waiting longer only delays the caller; not
         * waiting at all means destroying a session out from under a live read.
         */
        const val READER_STOP_TIMEOUT_MS = 3_000L

        /** The channel every entry into the live view must leave the reader on. */
        fun liveChannel(): Int = CHANNEL_VIDEO
    }

    /**
     * Session handle for log lines.
     *
     * A raw native pointer is an ASLR-relevant address that serves no purpose in
     * a shipped build; debug builds keep it because correlating concurrent
     * sessions while reading protocol traces is exactly what it is for.
     */
    private fun ptrLabel(value: Long): String =
        if (BuildConfig.DEBUG) value.toString() else "0x***"

    private fun ptrLabel(): String = ptrLabel(ptr)

    private val initialized = AtomicBoolean(false)
    private var ptr = 0L

    private val videoAssembler = VideoFrameAssembler()
    private val videoReaderRunning = AtomicBoolean(false)

    /**
     * The media reader thread.
     *
     * `@Volatile` because a session swap ([fullClose] then [open]) reads it from
     * a different thread than the one that set it, and a stale read there means
     * the swap proceeds while the old thread is still inside `client_read` on a
     * pointer that is about to be destroyed.
     */
    @Volatile
    private var videoReaderThread: Thread? = null
    private val lastVideoFrameAt = java.util.concurrent.atomic.AtomicLong(0)
    private val mediaReadChannel = AtomicInteger(CHANNEL_VIDEO)
    private val rawRxBudget = AtomicInteger(0)

    /**
     * Set when the reader proves the current channel's tail packet was truncated
     * mid-payload — the end of a replay (docs/P2P_SD_PLAYBACK.md §3). Polled by
     * [consumeEndOfStream] so a fetch loop can stop waiting for bytes that will
     * never arrive.
     */
    private val endOfStream = AtomicBoolean(false)

    /**
     * True while the camera may still be holding the file-playback context that
     * `livestream.cgi?streamid=4&filename=…&download=1&` opened.
     *
     * Only `livestream.cgi?streamid=17&` releases it, and until it is released
     * the camera serves neither the live stream nor new commands. The SD paths
     * set this when they select the replay channel; [startStream] clears it by
     * sending the release, so an interrupted replay cannot poison a later live
     * view (docs/P2P_SD_PLAYBACK.md §1, §4.2).
     */
    @Volatile
    private var replayContextOpen = false

    /** Last CGI handed to the camera, for failure reports. Never credential-bearing. */
    @Volatile
    private var lastCgi: String = ""

    /** Whether the transport accepted [lastCgi] (i.e. the camera acknowledged it). */
    @Volatile
    private var lastCgiAccepted: Boolean? = null

    /** Substream currently requested (2=smooth, 1=standard, 0=main/HD). */
    @Volatile
    var currentSubstream: Int = 2

    /** Connection state transitions (3 = online). */
    var onState: ((Int) -> Unit)? = null

    /** Complete command responses (commandId, payload). */
    var onCommand: ((CommandResponse) -> Unit)? = null

    /** Pending request/response query, resolved by [queryCgi]. */
    private val pendingQuery = AtomicReference<CompletableDeferred<CommandResponse>?>(null)

    /**
     * Serialises [queryCgi] so two callers can never hold the one
     * [pendingQuery] slot at the same time.
     *
     * The camera answers every CGI on the same command channel and
     * [commandListener] hands the next response to whichever deferred is
     * pending. With a single slot and no lock, a second caller overwrote the
     * first one's entry and the first caller was handed the *second* command's
     * body — or, once the second caller's `finally` cleared the slot, nothing
     * at all. Both outcomes are silent: the listing walk parses a body that
     * carries no `record_name*` keys and reads it as "this page has no
     * recordings".
     *
     * That window is not theoretical here: the SD listing walks 52 pages
     * (~15-30 s on this hardware) while the live screen's telemetry poll and
     * the playback lifecycle are free to issue their own queries. A walk that
     * loses a page to a crossed response truncates the list without an error,
     * which is the failure mode this project keeps re-learning. One CGI in
     * flight at a time is the contract the protocol actually has.
     */
    private val queryMutex = Mutex()

    /** Complete, reassembled video frames. */
    @Volatile
    var onVideoFrame: ((VideoFrame) -> Unit)? = null

    val isOpen: Boolean get() = ptr != 0L

    fun initialize() {
        if (initialized.compareAndSet(false, true)) {
            Log.i(JNI_TAG, "init(listeners) called")
            JNIApi.init(this, this, this)
        }
    }

    /** [uid] and [password] are the values enumerated from the cloud device list. */
    fun open(uid: String, password: String): Long {
        initialize()
        ptr = JNIApi.create(uid, password)
        // A new session is a new camera-side state: the one-replay-per-session
        // limit belongs to the session that was just replaced.
        replayRequests.set(0)
        Log.i(JNI_TAG, "create(uid=${uid.take(4)}-****) -> ptr=${ptrLabel()}")
        return ptr
    }

    /** [initString] is the getInitstring service parameter. */
    fun connect(initString: String): Int {
        JNIApi.retain(ptr) // balance the releaseListener(release) the SDK fires after connect
        val state = JNIApi.connect(ptr, CONNECT_TYPE_NORMAL, initString, 0)
        Log.i(
            JNI_TAG,
            "connect(ptr=${ptrLabel()}, type=$CONNECT_TYPE_NORMAL, " +
                "init[len=${initString.length}]) -> state=$state",
        )
        return state
    }

    fun login(user: String = "admin", password: String): Boolean {
        JNIApi.retain(ptr)
        val sent = JNIApi.login(ptr, user, password)
        Log.i(JNI_TAG, "login(ptr=${ptrLabel()}, user=$user) -> sent=$sent")
        return sent
    }

    fun writeCgi(cgi: String, timeoutMs: Int = 5000): Boolean {
        if (ptr == 0L) {
            lastCgi = cgi
            lastCgiAccepted = false
            Log.w(TAG, "writeCgi skipped (no active session): \"${cgi.take(40)}\"")
            return false
        }
        // The full ASCII + hex dump is protocol-research tooling and is
        // deliberately loud, so it is confined to debug builds. Release builds
        // log nothing here: the CGI strings carry camera SD-card filenames and
        // a session pointer, neither of which belongs in a shipped build's
        // logcat. Nothing credential-bearing is logged in either build -- the
        // device password travels through the JNI login call, never through a
        // CGI query string.
        if (BuildConfig.DEBUG) {
            val tx = cgi.toByteArray(Charsets.US_ASCII)
            Log.i(
                TAG,
                "TX raw channel=$CHANNEL_COMMAND len=${tx.size} " +
                    "hex=${tx.toHex(64)} ascii=\"${cgi.take(160)}\"",
            )
        }
        JNIApi.retain(ptr)
        val ok = JNIApi.writeCgi(ptr, cgi, timeoutMs)
        lastCgi = cgi
        lastCgiAccepted = ok
        Log.i(JNI_TAG, "writeCgi(\"${cgi.take(40)}\", timeout=$timeoutMs) -> $ok")
        return ok
    }

    /** True when a P2P session has been created (ptr != 0). */
    val hasSession: Boolean get() = ptr != 0L

    /** The native session pointer (0 when no session). */
    val sessionPtr: Long get() = ptr

    /**
     * Ask the camera to start the live preview on [substream].
     *
     * Two things have to be true before the request is worth sending, and both
     * are done here so no caller can forget them:
     *
     *  1. the local reader is on the live channel — a previous SD-replay session
     *     leaves it on channel 4, where nothing live ever arrives; and
     *  2. the camera's file-playback context is released (see
     *     [releaseReplayContextIfHeld]) — while it is held, the camera ignores
     *     this request, and the live view then fails on every substream.
     */
    fun startStream(substream: Int = currentSubstream): Boolean {
        currentSubstream = substream
        selectMediaChannel(liveChannel(), "live")
        releaseReplayContextIfHeld("live start substream=$substream")
        val started = writeCgi(STREAM_START_CGI.format(substream))
        if (!started) {
            // The camera did not acknowledge. Say what was asked, on which
            // channel, and in what state — a bare failure is unusable.
            Log.w(
                TAG,
                "live start NOT acknowledged: requested \"${STREAM_START_CGI.format(substream)}\" " +
                    "on channel=${mediaReadChannel.get()}; ${describeState()}",
            )
        }
        return started
    }

    fun stopStream(timeoutMs: Int = 5_000): Boolean = writeCgi(STREAM_STOP_CGI, timeoutMs)

    /**
     * Stop only the live video stream (keep the reader running and the P2P
     * session/connection open) so playback can reuse the same P2P session.
     */
    fun stopLiveStream() {
        if (ptr != 0L) writeCgi(STREAM_STOP_CGI)
        Log.i(TAG, "live stream stopped (reader + session kept open)")
    }

    /** Full teardown: stop stream, disconnect, and destroy the session. */
    fun fullClose() {
        stopVideoReader()
        if (ptr != 0L) {
            // Close the camera's file-playback context first if this session
            // opened one: a replay that outlives the P2P session keeps the camera
            // from serving the live stream to whoever connects next.
            if (replayContextOpen) {
                runCatching {
                    retained { JNIApi.writeCgi(ptr, REPLAY_CONTEXT_CGI, REPLAY_RELEASE_TIMEOUT_MS) }
                }
                replayContextOpen = false
                Log.i(TAG, "sent \"$REPLAY_CONTEXT_CGI\" before closing (replay context was held)")
            }
            runCatching { retained { JNIApi.writeCgi(ptr, STREAM_STOP_CGI, 3000) } }
            runCatching { retained { JNIApi.disconnect(ptr) } }
            runCatching { JNIApi.destroy(ptr) }
            ptr = 0L
        }
        Log.i(TAG, "session fully closed")
    }

    /**
     * Send a CGI command and await its response body (request/response pairing).
     * Returns null on timeout or send failure.
     *
     * Serialised by [queryMutex]: the pairing is positional (one command
     * channel, one pending slot), so overlapping callers would swap bodies.
     * Callers may issue these from any coroutine; they queue instead of
     * corrupting each other.
     */
    suspend fun queryCgi(cgi: String, timeoutMs: Int = 5000): CommandResponse? = queryMutex.withLock {
        val deferred = CompletableDeferred<CommandResponse>()
        pendingQuery.set(deferred)
        try {
            if (!writeCgi(cgi, timeoutMs)) {
                Log.w(TAG, "queryCgi: writeCgi failed for \"${cgi.take(40)}\"")
                return@withLock null
            }
            withTimeoutOrNull(timeoutMs.toLong()) { deferred.await() }
        } finally {
            // Clear only our own slot. An unconditional clear could drop a
            // request that arrived while this one was unwinding, and that
            // request would then time out with nothing to show for it.
            pendingQuery.compareAndSet(deferred, null)
        }
    }

    /** True if a complete video frame was dispatched within [windowMs]. */
    fun hasRecentFrame(windowMs: Long): Boolean {
        val t = lastVideoFrameAt.get()
        return t != 0L && (System.currentTimeMillis() - t) < windowMs
    }

    /**
     * Balance one SDK entry point against the [releaseListener] it fires.
     *
     * The native SDK calls back into [releaseListener] once per API call and
     * that callback drops a reference. A call made without a matching retain
     * therefore nets -1 on the session refcount; enough of them destroy the
     * session out from under us, and the next native call aborts inside
     * `client_write_cgi` -> `pthread_mutex_lock` on the destroyed mutex
     * (SIGABRT "HandleUsingDestroyedMutex"). Every JNIApi/native call on a live
     * session must go through here.
     */
    private inline fun <T> retained(block: () -> T): T {
        JNIApi.retain(ptr)
        return block()
    }

    fun checkBuffer(channel: Int): IntArray = retained { JNIApi.checkBuffer(ptr, channel) }
    fun checkMode(): IntArray = retained { JNIApi.checkMode(ptr) }

    fun disconnect(): Boolean {
        val ok = retained { JNIApi.disconnect(ptr) }
        Log.i(JNI_TAG, "disconnect(ptr=${ptrLabel()}) -> $ok")
        return ok
    }

    fun destroy() {
        if (ptr != 0L) {
            Log.i(JNI_TAG, "destroy(ptr=${ptrLabel()})")
            JNIApi.destroy(ptr)
            ptr = 0L
        }
    }

    /**
     * Pull media frames off the currently selected SDK channel using the
     * SDK's `client_read` C symbol
     * (exposed through [NativeRead]). Complete frames are reassembled and
     * dispatched via [onVideoFrame].
     *
     * The thread is a long-lived single owner of the media path: it tolerates
     * idle reads, timeouts and a run of hard errors, and it always clears
     * [videoReaderRunning] on the way out so a later live-view entry can start a
     * fresh reader instead of silently talking to a dead one.
     */
    fun startVideoReader() {
        if (!videoReaderRunning.compareAndSet(false, true)) {
            Log.i(
                TAG,
                "media reader already running (channel=${mediaReadChannel.get()}); start ignored",
            )
            return
        }
        videoReaderThread = Thread({
            val buffer = ByteArray(256 * 1024)
            Log.i(TAG, "media reader thread started (channel=${mediaReadChannel.get()})")
            var timeouts = 0
            var idleReads = 0
            var readErrors = 0
            var lastChannel = -1
            try {
                while (videoReaderRunning.get() && ptr != 0L) {
                    val channel = mediaReadChannel.get()
                    if (channel != lastChannel) {
                        Log.i(TAG, "RX reader switched session=${ptrLabel()} channel=$channel (was $lastChannel)")
                        lastChannel = channel
                        timeouts = 0
                        idleReads = 0
                    }
                    // No retain here: client_read does not fire releaseListener, so
                    // retaining per read would leak a reference on every frame.
                    val n = NativeRead.nativeRead(ptr, channel, buffer, buffer.size, READ_TIMEOUT_MS)
                    if (n > 0) {
                        timeouts = 0
                        idleReads = 0
                        readErrors = 0
                        val slab = buffer.copyOf(n)
                        // The bounded raw dump is protocol-research tooling. It is
                        // gated on DEBUG as well as the budget counter: a release
                        // build must not print channel payload hex at all. (Caught
                        // by running a release build and reading logcat -- the
                        // budget alone still emitted it.)
                        if (BuildConfig.DEBUG &&
                            rawRxBudget.getAndUpdate { if (it > 0) it - 1 else 0 } > 0
                        ) {
                            Log.i(
                                TAG,
                                "RX raw session=${ptrLabel()} channel=$channel len=$n hex=${slab.toHex(64)}",
                            )
                        }
                        videoAssembler.append(slab)
                        while (true) {
                            val frame = videoAssembler.nextFrame() ?: break
                            lastVideoFrameAt.set(System.currentTimeMillis())
                            runCatching { onVideoFrame?.invoke(frame) }
                                .onFailure {
                                    Log.e(
                                        TAG,
                                        "media callback failed; reader kept alive (type=0x%02x)".format(frame.type),
                                        it,
                                    )
                                }
                        }
                    } else if (n == 0) {
                        // A read that succeeded and produced nothing: the channel
                        // is idle, not broken. The reference reader loops on this
                        // (`read_client_exact` fails only on a negative status
                        // other than the timeout). Treating it as fatal ended the
                        // reader while leaving the running flag set, which is
                        // exactly "live view never comes back until the app is
                        // restarted" -- so it must not end the loop.
                        idleReads++
                        timeouts = 0
                        if (idleReads % 30 == 0) {
                            Log.i(
                                TAG,
                                "RX idle session=${ptrLabel()} channel=$channel x$idleReads " +
                                    "(0-byte reads; channel is connected but silent)",
                            )
                        }
                    } else if (n == READ_TIMEOUT_STATUS) {
                        timeouts++
                        // The channel has gone quiet. If what is buffered is a header
                        // whose declared payload never finished arriving, that is the
                        // replayed file's truncated tail: end of stream, not an error.
                        if (videoAssembler.truncatedTailDetected()) {
                            endOfStream.set(true)
                        }
                        if (timeouts % 10 == 0) {
                            val buffers = (CHANNEL_VIDEO..CHANNEL_SD_REPLAY).joinToString(" ") { ch ->
                                val state = runCatching { checkBuffer(ch).joinToString(",") }
                                    .getOrElse { "error:${it.javaClass.simpleName}" }
                                "ch$ch=[$state]"
                            }
                            Log.i(
                                TAG,
                                "RX timeout session=${ptrLabel()} channel=$channel x$timeouts; buffers $buffers",
                            )
                        }
                    } else {
                        readErrors++
                        // -100/-101/-102 come from the read glue (dlsym, JNI array)
                        // and are deterministic; SDK statuses are not. Retry a
                        // bounded number of times either way: one bad status must
                        // not end the reader permanently, and a reader that is
                        // beyond saving must not spin.
                        Log.w(
                            TAG,
                            "media read failed: session=${ptrLabel()} channel=$channel status=$n " +
                                "attempt=$readErrors/$MAX_CONSECUTIVE_READ_ERRORS; ${describeState()}",
                        )
                        if (readErrors >= MAX_CONSECUTIVE_READ_ERRORS) {
                            Log.e(
                                TAG,
                                "media reader giving up after $readErrors consecutive failures " +
                                    "on channel=$channel; a later live-view entry will start a new reader",
                            )
                            break
                        }
                        runCatching { Thread.sleep(READ_ERROR_BACKOFF_MS) }
                    }
                }
            } finally {
                // Clear the guard before anything else can ask for a restart.
                // Without this the flag stayed true after the thread died and
                // every later startVideoReader() was a silent no-op.
                videoReaderRunning.set(false)
                // Only clear the handle if it is still ours: a session swap may
                // already have started a new reader, and clearing its handle
                // would make the next stopVideoReader() a no-op on a live
                // thread.
                if (videoReaderThread === Thread.currentThread()) videoReaderThread = null
                Log.i(
                    TAG,
                    "video reader thread stopped (channel=${mediaReadChannel.get()} " +
                        "session=${ptrLabel()} readErrors=$readErrors)",
                )
            }
        }, "p2p-video-reader").apply {
            isDaemon = true
            start()
        }
    }

    /**
     * Ask the media reader to stop, and wait for it to actually leave
     * `client_read` before returning.
     *
     * The wait is the point. `client_read` blocks for up to [READ_TIMEOUT_MS],
     * so a caller that only flips the flag and then destroys the session leaves
     * the thread reading a freed pointer. Measured on 2026-09-19 in the SD
     * replay path, which swaps sessions between clips: after a swap every
     * channel answered `status=-13` and then `-1` — the reader was alive but
     * the session under it was gone.
     */
    fun stopVideoReader(timeoutMs: Long = READER_STOP_TIMEOUT_MS) {
        videoReaderRunning.set(false)
        val thread = videoReaderThread ?: return
        if (thread === Thread.currentThread()) return
        runCatching { thread.join(timeoutMs) }
        if (thread.isAlive) {
            Log.w(
                TAG,
                "media reader still inside client_read after ${timeoutMs}ms; " +
                    "the session must not be destroyed yet",
            )
        }
    }

    /** True while the media reader thread is alive. */
    val isReaderRunning: Boolean get() = videoReaderRunning.get()

    /**
     * Milliseconds since the last media record, or -1 when none has ever arrived
     * on this session.
     */
    val msSinceLastFrame: Long
        get() {
            val t = lastVideoFrameAt.get()
            return if (t == 0L) -1L else System.currentTimeMillis() - t
        }

    /**
     * One line describing the whole live path: which channel the reader is on,
     * whether the reader is alive, how long since the last record, whether the
     * camera may still be holding a replay context, and the last command sent
     * with its acknowledgement. Logged with every live-view failure so the
     * report says something actionable instead of "no video".
     */
    fun describeState(): String {
        val buffers = if (ptr == 0L) {
            "buffers unavailable (no session)"
        } else {
            (CHANNEL_VIDEO..CHANNEL_SD_REPLAY).joinToString(" ") { ch ->
                val state = runCatching { checkBuffer(ch).joinToString(",") }
                    .getOrElse { "error:${it.javaClass.simpleName}" }
                "ch$ch=[$state]"
            }
        }
        val last = msSinceLastFrame
        val since = if (last < 0) "never" else "${last}ms ago"
        val ack = when (lastCgiAccepted) {
            true -> "ack"
            false -> "NO ACK"
            null -> "not sent"
        }
        return "session=${if (ptr == 0L) "none" else ptrLabel()} " +
            "readChannel=${mediaReadChannel.get()} requestedSubstream=$currentSubstream " +
            "reader=${if (videoReaderRunning.get()) "running" else "stopped"} " +
            "lastFrame=$since replayContextHeld=$replayContextOpen " +
            "lastCgi=\"${lastCgi.take(48)}\" ($ack) $buffers"
    }

    /**
     * Release the camera's file-playback context if this session may have left
     * one open, by sending `livestream.cgi?streamid=17&`.
     *
     * Returns true when there was nothing to do or the release was accepted.
     * Best effort by design: a camera that has just finished a replay ignores
     * channel-0 writes for roughly 50 s (docs/P2P_SD_PLAYBACK.md §4.2), so the
     * caller proceeds to the live request either way rather than giving up.
     */
    fun releaseReplayContextIfHeld(
        reason: String,
        timeoutMs: Int = REPLAY_RELEASE_TIMEOUT_MS,
    ): Boolean {
        if (!replayContextOpen) return true
        replayContextOpen = false
        val sent = writeCgi(REPLAY_CONTEXT_CGI, timeoutMs)
        Log.i(
            TAG,
            "SD replay context released before $reason: \"$REPLAY_CONTEXT_CGI\" sent=$sent " +
                "(if false, the camera is not acknowledging channel 0; it recovers by itself)",
        )
        return sent
    }

    /** True while the camera may still hold a replay context opened by this session. */
    val replayContextMaybeOpen: Boolean get() = replayContextOpen

    /** Note that a channel-4 replay request is being sent. */
    fun markReplayContextOpen() {
        replayContextOpen = true
    }

    /** Note that the replay stop has been sent. */
    fun markReplayContextClosed() {
        replayContextOpen = false
    }

    /**
     * Replay requests sent on this session.
     *
     * This camera serves **one replay per P2P session** (docs/P2P_SD_PLAYBACK.md
     * §4.2). Measured on 2026-09-19 through the app's own replay path: five
     * replays on a reused session returned zero bytes on channel 4, while a
     * session's first replay after connecting returned 411,710 bytes and a
     * decoded frame. `tools/okam-watch/lib/sdclip.py` never meets this because
     * it connects fresh for every fetch.
     *
     * [replayContextOpen] cannot answer this question — it is cleared by the
     * stop that every replay sends, so a session that has replayed looks
     * identical to one that has not. A count survives the stop, and it is
     * reset by [open] because a new session is a new camera-side state.
     */
    private val replayRequests = AtomicInteger(0)

    /** Note that a replay request is about to be sent on this session. */
    fun markReplayRequested() {
        replayRequests.incrementAndGet()
    }

    /**
     * How many replay requests this session has sent. Zero means a replay has
     * never been asked for here, so the camera-side replay state is untouched.
     */
    val replaysOnThisSession: Int get() = replayRequests.get()

    /**
     * Tell the frame assembler a new stream is starting, so it compares the
     * next opening frame's sequence number against the previous stream's and
     * reports whether the camera is replaying a recording or relaying live.
     */
    fun resetVideoStream() {
        videoAssembler.resetForNewStream()
        endOfStream.set(false)
        rawRxBudget.set(4)
    }

    /**
     * The channel the media reader is currently pulling from. Exposed so a
     * replay can assert it is on the SD channel instead of trusting that the
     * last selector call was the one that stuck.
     */
    val readChannel: Int get() = mediaReadChannel.get()

    /**
     * True once, when the channel's tail packet was seen truncated mid-payload
     * (the end of a replayed file). Consuming clears it.
     */
    fun consumeEndOfStream(): Boolean = endOfStream.getAndSet(false)

    /** Route subsequent native reads to the live-preview channel. */
    fun prepareLiveMediaChannel() = selectMediaChannel(liveChannel(), "live entry")

    /**
     * Route card playback to the channel used by the official CardSource.
     * Interface v3 uses channel 2; older SDK interfaces use channel 4.
     *
     * Note that this channel belongs to the timeline/SD player, not to the
     * `download=1` replay: for a replayed recording the channel is
     * [CHANNEL_SD_REPLAY], selected by [prepareTimelineDownloadChannel].
     */
    fun prepareCardPlaybackChannel(resetStream: Boolean = true) {
        val iface = if (ptr != 0L) NativeRead.nativeGetIfaceVersion(ptr) else -1
        val channel = if (iface == 3) CHANNEL_PLAYBACK_PRIMARY else CHANNEL_DOWNLOAD
        selectMediaChannel(channel, "card-playback iface=$iface", resetStream)
    }

    /**
     * Route reads to the SD replay channel (4), where the answer to
     * `livestream.cgi?streamid=4&filename=…&download=1&` arrives.
     *
     * This is the channel the official player's download parser uses and the one
     * `tools/okam-watch/lib/sdclip.py` reads; docs/P2P_SD_PLAYBACK.md §2. It is
     * deliberately separate from [prepareCardPlaybackChannel], which can land on
     * channel 2.
     */
    fun prepareTimelineDownloadChannel(resetStream: Boolean = true) {
        val iface = if (ptr != 0L) NativeRead.nativeGetIfaceVersion(ptr) else -1
        selectMediaChannel(CHANNEL_SD_REPLAY, "sd-replay iface=$iface", resetStream)
    }

    /** Re-assert the SD replay channel without disturbing a stream already open. */
    fun ensureSdReplayChannel() = prepareTimelineDownloadChannel(resetStream = false)

    private fun selectMediaChannel(channel: Int, reason: String, resetStream: Boolean = true) {
        val previous = mediaReadChannel.getAndSet(channel)
        // Framing rules differ per channel (see VideoFrameAssembler): the replay
        // channel carries a record index where the live channel carries a class
        // byte, and opens with a zero-length metadata packet.
        videoAssembler.setChannel(channel)
        if (channel == CHANNEL_SD_REPLAY) {
            // From here on the camera may be holding a file-playback context that
            // only streamid=17 releases; startStream() clears it before live.
            markReplayContextOpen()
        }
        if (resetStream) {
            videoAssembler.resetForNewStream()
            endOfStream.set(false)
            rawRxBudget.set(4)
        }
        Log.i(TAG, "media channel session=${ptrLabel()} $previous->$channel reason=$reason")
    }

    // --- JNI callbacks -------------------------------------------------------

    override fun stateListener(ptr: Long, state: Int) {
        Log.i(TAG, "stateListener(ptr=${ptrLabel(ptr)}, state=$state)")
        onState?.invoke(state)
    }

    override fun commandListener(ptr: Long, data: ByteArray, type: Int) {
        // `type` is the command id; `data` is the already-parsed response body.
        if (BuildConfig.DEBUG) {
            Log.i(
                TAG,
                "RX command session=${ptrLabel(ptr)} channel=$CHANNEL_COMMAND " +
                    "cmd=0x%04x len=${data.size} hex=${data.toHex(64)}".format(type),
            )
        }
        val command = CommandResponse(type, data)
        val pending = pendingQuery.get()
        if (pending != null && !pending.isCompleted) {
            pending.complete(command)
            return
        }
        onCommand?.invoke(command)
    }

    override fun releaseListener(ptr: Long) {
        Log.i(TAG, "releaseListener(ptr=${ptrLabel(ptr)})")
        JNIApi.release(ptr)
    }

    private fun ByteArray.toHex(limit: Int): String {
        val shown = take(limit).joinToString(" ") { "%02x".format(it.toInt() and 0xFF) }
        return if (size > limit) "$shown …(+${size - limit}B)" else shown
    }
}
