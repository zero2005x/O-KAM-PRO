package com.okampro.replace.media

import android.media.MediaCodec
import android.media.MediaFormat
import android.util.Log
import android.view.Surface
import java.nio.ByteBuffer

/**
 * MediaCodec decoder rendering Annex-B H.264 or H.265 to a [Surface].
 *
 * The codec is selected from video frame type. Non-video records (notably the
 * camera's 0x09 audio packets) are ignored before MediaCodec is touched.
 */
class H264SurfaceDecoder(
    surface: Surface,
    private val onError: (String) -> Unit = {},
) : AutoCloseable {

    companion object {
        private const val TAG = "H264Decoder"
        private const val TIMEOUT_US = 10_000L
        private const val MAX_INPUT_RETRIES = 5
        private const val MAX_PRE_FORMAT_REPLAY_FRAMES = 32
        private const val DEFAULT_WIDTH = 2304
        private const val DEFAULT_HEIGHT = 1296

        /**
         * How many opening records of a stream log their NAL composition.
         *
         * Three is enough to see a parameter-set record, the key frame that
         * follows it, and whether the reader joined mid-stream.
         */
        private const val FIRST_RECORDS_LOGGED = 3
    }

    private val surfaceRef = surface
    private var codec: MediaCodec? = null
    private var codecMime: String? = null
    private var pts = 0L
    private var frameCount = 0
    @Volatile var lastRenderedAtMs = 0L
        private set
    private var renderedCount = 0
    private var closed = false
    private var failed = false
    private var waitingForKeyframe = true

    /**
     * True once a record carrying VPS/SPS/PPS (AVC: SPS/PPS) has been fed since
     * the last codec release.
     *
     * A decoder that never received the parameter sets cannot reconstruct the
     * picture, and this hardware does not fail loudly: it renders a **green**
     * frame — luma present, chroma absent — which is what the screen showed for
     * `20260919072244_010.mp4` on 2026-09-19. The replay channel is where that
     * happens, because a replay can start mid-stream if the head of the segment
     * was not the first thing the reader saw.
     */
    private var sawParameterSets = false

    /**
     * Opening frames cached for a newly created codec until its first
     * [MediaCodec.INFO_OUTPUT_FORMAT_CHANGED].
     *
     * On Android 16, `c2.mtk.hevc.decoder` switches `raw.pixel-format` from 34
     * to 271 upon parsing the first bitstream frame and flushes every buffer
     * queued before that switch (`flushed work; ignored` / `Discard frames from
     * previous generation`). Live streams recover ~2 s later on the next IDR,
     * but a short `_010` SD event clip only carries one opening IDR, leaving
     * subsequent `TRAIL(1)` P-frames decoding residuals onto an all-zero YUV
     * reference buffer (solid green `(0, 92, 0)` with faint luma deltas).
     * Re-queueing the opening IDR + early P-frames once after the initial
     * format change restores the reference picture cleanly on every decoder.
     */
    private var outputFormatReady = false
    private var replayedAfterFormatChange = false
    private val preFormatReplay = ArrayList<Pair<VideoFrame, Int>>()

    /** Decoded frame size, published once MediaCodec reports the output format. */
    @Volatile
    var videoWidth = 0
        private set

    @Volatile
    var videoHeight = 0
        private set

    /** "H.265" / "H.264" once a codec has been selected, else null. */
    val codecLabel: String?
        get() = when (codecMime) {
            MediaFormat.MIMETYPE_VIDEO_HEVC -> "H.265"
            MediaFormat.MIMETYPE_VIDEO_AVC -> "H.264"
            else -> null
        }

    fun start() {
        // Codec is created lazily on the first feed so the codec type can be detected.
    }

    private fun ensureCodec(mime: String, openingPayload: ByteArray, hevc: Boolean) {
        if (codec != null && codecMime == mime) return
        // Replacing a codec discards the parameter sets and the reference frames
        // the old one held, so the replacement must be given a fresh key frame
        // before any inter frame: a decoder fed P-frames it never had an IDR for
        // emits nothing, or emits buffers with no picture in them, which is
        // what a green surface actually is (Y'CbCr 0,0,0). This only arms on a
        // *switch* -- the first create must not re-arm it, because the caller
        // has already decided to feed this frame.
        val switching = codecMime != null && codecMime != mime
        releaseCodec()
        if (switching) waitingForKeyframe = true
        // Configure with the stream's actual SPS dimensions (defaulting to the
        // camera's 2304x1296 main stream rather than 1920x1080) and supply
        // csd-0/csd-1 up front. On Android 16, `c2.mtk.hevc.decoder` configured
        // at 1920x1080 triggers an internal resolution-reconfig flush when fed
        // a 2304x1296 IDR (`flushed work; ignored` / `Discard frames from
        // previous generation`), discarding the only IDR of a short SD event
        // clip and leaving a solid green (Y'CbCr 0,0,0) surface.
        val (width, height) = (if (hevc) AnnexBFlags.parseHevcDimensions(openingPayload) else null)
            ?: (DEFAULT_WIDTH to DEFAULT_HEIGHT)
        val csd = AnnexBFlags.extractCodecConfig(openingPayload, hevc)
        val format = MediaFormat.createVideoFormat(mime, width, height).apply {
            setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 4 * 1024 * 1024)
            if (csd != null) {
                setByteBuffer("csd-0", ByteBuffer.wrap(csd.first))
                csd.second?.let { setByteBuffer("csd-1", ByteBuffer.wrap(it)) }
            }
        }
        Log.i(TAG, "creating decoder mime=$mime ${width}x${height} csd0=${csd?.first?.size ?: 0}B")
        // Publish immediately so a configure/start exception can release it.
        val created = MediaCodec.createDecoderByType(mime)
        codec = created
        Log.i(TAG, "configuring decoder name=${created.name}")
        created.configure(format, surfaceRef, null, 0)
        Log.i(TAG, "starting decoder name=${created.name}")
        created.start()
        codecMime = mime
        Log.i(TAG, "codec selected: $mime")
    }

    @Synchronized
    fun feed(frame: VideoFrame) {
        if (closed || failed || !frame.isVideo || !surfaceRef.isValid) return
        try {
            feedVideo(frame)
        } catch (e: Exception) {
            // Java codec failures are recoverable at the screen level. Native
            // signals are not catchable here; DecoderProbe isolates those.
            failed = true
            Log.e(TAG, "decoder failed at frame=$frameCount", e)
            releaseCodec()
            onError("Video decoder unavailable; reopen the camera to retry")
        }
    }

    private fun feedVideo(frame: VideoFrame) {
        val hevc = !frame.isH264
        val flags = AnnexBFlags.flags(frame.payload, hevc)
        val hasParameterSets = AnnexBFlags.hasParameterSets(frame.payload, hevc)
        // The composition of the opening records is what decides whether a
        // decoder can produce a picture at all, and a "green" surface — luma
        // present, chroma absent — carries no other clue. Logged for the first
        // few records of every stream, which is when it matters.
        if (frameCount < FIRST_RECORDS_LOGGED) {
            Log.i(
                TAG,
                "record #${frameCount + 1} flags=$flags codec=${if (hevc) "hevc" else "avc"} " +
                    "nals=${AnnexBFlags.describe(frame.payload, hevc)}",
            )
        }
        if (waitingForKeyframe && flags == 0) return
        if (!sawParameterSets && !hasParameterSets) {
            // A picture decoded without its parameter sets is the green frame —
            // luma present, chroma absent. Every stream this app opens begins
            // with VPS/SPS/PPS (the replay segment head, the live start), so a
            // picture that arrives before them is one the decoder cannot
            // reconstruct: waiting is right, and showing it is not. The replay
            // channel reaches this state when the reader joined the segment
            // mid-stream; the live channel when a start was answered before the
            // stream's own parameter sets came through.
            Log.w(
                TAG,
                "record #${frameCount + 1} has no parameter sets yet; skipped to keep a green " +
                    "surface off the screen: nals=${AnnexBFlags.describe(frame.payload, hevc)}",
            )
            return
        }
        if (flags and MediaCodec.BUFFER_FLAG_KEY_FRAME != 0) waitingForKeyframe = false
        val mime = if (frame.isH264) MediaFormat.MIMETYPE_VIDEO_AVC else MediaFormat.MIMETYPE_VIDEO_HEVC
        ensureCodec(mime, frame.payload, hevc)
        // After ensureCodec, never before: creating the codec releases the old
        // one, and that release clears this flag. Setting it first let the very
        // record that carried the parameter sets erase its own evidence, and
        // every record after it was then skipped as "no parameter sets yet" —
        // which is what the first version of this guard did.
        if (hasParameterSets) sawParameterSets = true
        val c = codec ?: return

        // Drain completed outputs before requesting an input buffer. If the
        // codec just finished its initial format switch and flushed the opening
        // IDR, replay the cached opening frames before queueing this frame.
        drainOutput(c)
        replayOpeningFramesIfNeeded(c)

        if (!outputFormatReady && preFormatReplay.size < MAX_PRE_FORMAT_REPLAY_FRAMES) {
            preFormatReplay += frame to flags
        }
        queueFrame(c, frame, flags)
        drainOutput(c)
        replayOpeningFramesIfNeeded(c)
    }

    private fun queueFrame(c: MediaCodec, frame: VideoFrame, flags: Int): Boolean {
        var inIndex = -1
        for (attempt in 0 until MAX_INPUT_RETRIES) {
            inIndex = c.dequeueInputBuffer(TIMEOUT_US)
            if (inIndex >= 0) break
            drainOutput(c)
        }
        if (inIndex < 0) return false
        val input = c.getInputBuffer(inIndex) ?: return false
        input.clear()
        require(frame.payload.size <= input.remaining()) { "video frame exceeds decoder input capacity" }
        input.put(frame.payload)
        c.queueInputBuffer(inIndex, 0, frame.payload.size, pts, flags)
        pts += 33_000L
        frameCount++
        if (frameCount == 1 || frameCount % 60 == 0) {
            val name = if (frame.isH264) "avc" else "hevc"
            Log.i(TAG, "fed frame #$frameCount type=0x%02x codec=$name bytes=${frame.payload.size}".format(frame.type))
        }
        return true
    }

    private fun replayOpeningFramesIfNeeded(c: MediaCodec) {
        if (!outputFormatReady || replayedAfterFormatChange || preFormatReplay.isEmpty()) return
        replayedAfterFormatChange = true
        val frames = ArrayList(preFormatReplay)
        preFormatReplay.clear()
        Log.i(TAG, "replaying ${frames.size} opening frame(s) after initial output format change")
        for ((f, fFlags) in frames) {
            queueFrame(c, f, fFlags)
            drainOutput(c)
        }
    }

    private fun drainOutput(c: MediaCodec) {
        val info = MediaCodec.BufferInfo()
        while (true) {
            val outIndex = c.dequeueOutputBuffer(info, 0)
            when {
                outIndex == MediaCodec.INFO_TRY_AGAIN_LATER -> return
                outIndex == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                    outputFormatReady = true
                    val fmt = c.outputFormat
                    val hasCrop = fmt.containsKey("crop-right") && fmt.containsKey("crop-left") &&
                        fmt.containsKey("crop-bottom") && fmt.containsKey("crop-top")
                    videoWidth = if (hasCrop) {
                        fmt.getInteger("crop-right") - fmt.getInteger("crop-left") + 1
                    } else {
                        fmt.getInteger(MediaFormat.KEY_WIDTH)
                    }
                    videoHeight = if (hasCrop) {
                        fmt.getInteger("crop-bottom") - fmt.getInteger("crop-top") + 1
                    } else {
                        fmt.getInteger(MediaFormat.KEY_HEIGHT)
                    }
                    Log.i(TAG, "output format: ${videoWidth}x${videoHeight}")
                }
                outIndex >= 0 -> {
                    val render = info.size > 0
                    c.releaseOutputBuffer(outIndex, render)
                    if (render) lastRenderedAtMs = android.os.SystemClock.elapsedRealtime()
                    if (render && (++renderedCount == 1 || renderedCount % 150 == 0)) {
                        Log.i(TAG, "rendered frame #$renderedCount")
                    }
                    if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) return
                }
                else -> return
            }
        }
    }

    @Synchronized
    override fun close() {
        closed = true
        releaseCodec()
    }

    /** A bounded queue dropped data; resume only at a fresh complete keyframe. */
    @Synchronized
    fun resetAfterGap() {
        if (closed || failed) return
        releaseCodec()
        waitingForKeyframe = true
    }

    private fun releaseCodec() {
        codec?.let {
            try { it.stop() } catch (_: Exception) {}
            try { it.release() } catch (e: Exception) { Log.w(TAG, "decoder release failed", e) }
        }
        codec = null
        codecMime = null
        lastRenderedAtMs = 0L
        // The parameter sets belonged to the codec that was just released; the
        // replacement has to be given its own before any picture.
        sawParameterSets = false
        outputFormatReady = false
        replayedAfterFormatChange = false
        preFormatReplay.clear()
    }
}
