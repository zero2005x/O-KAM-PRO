package com.okampro.replace.media

import android.content.ContentValues
import android.content.Context
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaFormat
import android.media.MediaMuxer
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.util.Log
import java.io.File

/**
 * Assembles raw Annex-B H.264/H.265 NAL units into a compliant .mp4 using
 * [MediaMuxer] (no transcoding). VPS/SPS/PPS (HEVC) or SPS/PPS (AVC) are
 * extracted from the stream and supplied as codec configuration.
 *
 * The muxer is fed by an SD download (see
 * `com.okampro.replace.sdcard.SdClipDownloader`), so the byte stream can be a
 * concatenation of GOPs that each restart with their own parameter sets and
 * their own point in the encoder's frame counter. [markSeekBoundary] tells the
 * muxer that the next frame begins a new GOP; the timeline then advances by one
 * nominal frame interval instead of by the (meaningless) sequence delta across
 * the seam, which keeps the output strictly monotonic.
 *
 * A second track carries the camera's audio ([addAudioFrame]). The replay
 * stream interleaves raw AAC records with the video ones; before 2026-09-20
 * they were written into the video track as if they were pictures, which
 * corrupted both. [SdAudio] documents how the format was identified.
 */
class Mp4RecordMuxer(
    private val path: String,
    private val width: Int,
    private val height: Int,
    nominalFps: Int = DEFAULT_FPS,
) : AutoCloseable {

    companion object {
        private const val TAG = "Mp4Muxer"

        /** Fallback frame rate when the stream carries no usable capture clock. */
        const val DEFAULT_FPS = 15

        /** A sequence jump beyond this is a seam, not real elapsed frames. */
        private const val MAX_SANE_FRAME_GAP = 90L

        /**
         * How far the audio track may run past the video track, in µs.
         *
         * A player stops at the shorter stream, and audio beyond the picture it
         * belongs to can only have come from a burst the video dedup dropped —
         * `offset` is ignored by this firmware, so a stepped fetch re-delivers
         * the same head (docs/P2P_SD_PLAYBACK.md §4.1). Measured 2026-09-20: a
         * 5.6 s clip downloaded to an mp4 with 32 s of audio, because the
         * repeats arrive shifted by a frame or two and position-wise matching
         * then finds nothing to match. The video timeline is the ground truth
         * here: it advances only for frames actually written.
         *
         * One second, not zero: on the measured clip the audio runs 5.6 s
         * against a 5.67 s video timeline, and jitter that small is not
         * duplication.
         */
        private const val AUDIO_TAIL_ALLOWANCE_US = 1_000_000L

        fun appMoviesDir(context: Context): File =
            context.getExternalFilesDir(Environment.DIRECTORY_MOVIES) ?: context.filesDir
    }

    private val nominalFrameUs: Long = 1_000_000L / nominalFps.coerceIn(1, 120)

    private var muxer: MediaMuxer? = null
    private var trackIndex = -1
    private var audioTrackIndex = -1
    private var started = false

    /** Set by [close]; late frames from the reader thread are dropped, not muxed. */
    @Volatile
    private var closed = false
    private var mime: String? = null
    private val configNals = ArrayList<ByteArray>()
    private var sampleCount = 0

    // --- Presentation timeline ------------------------------------------------
    /** Output PTS of the last written sample (µs, strictly increasing). */
    private var timelineUs = -1L
    /** Stream sequence number of the last written sample, or -1 when unavailable. */
    private var lastSequence = VideoFrame.NO_TIMESTAMP
    /** Set by [markSeekBoundary]; forces a nominal step across the next seam. */
    private var seamPending = false
    private var seamCount = 0
    private var keyFrameCount = 0

    /** Cumulative payload bytes written (progress tracking). */
    var bytesWritten = 0L
        private set

    val isStarted: Boolean get() = started

    /** Number of video samples written so far. */
    val samples: Int get() = sampleCount

    /** Number of audio samples written so far. */
    var audioSamples = 0
        private set

    /** Cumulative audio payload bytes written. */
    var audioBytes = 0L
        private set

    /** True once the audio track exists and has at least one sample. */
    val hasAudio: Boolean get() = audioSamples > 0

    /** Presentation position of the audio track (µs). */
    private var audioTimelineUs = -1L

    /** True once the stream's one audio header record has been seen and skipped. */
    private var audioHeaderSeen = false

    /** Duration of the assembled timeline in milliseconds. */
    val durationMs: Long get() = if (timelineUs < 0) 0L else timelineUs / 1000

    /** Duration of the audio track in milliseconds. */
    val audioTimelineMs: Long get() = if (audioTimelineUs < 0) 0L else (audioTimelineUs + SdAudio.FRAME_US) / 1000

    /**
     * Declare that the next frame comes from a different point in the clip
     * (a `status=2&offset=N` seek, or a restarted stream). Parameter sets that
     * arrive after the seam are re-inspected but the track is never restarted —
     * [MediaMuxer] cannot add tracks once started.
     */
    fun markSeekBoundary() {
        seamPending = true
        seamCount++
    }

    /**
     * Mux one access unit. Frames arrive on the P2P reader thread while the UI
     * thread may be tearing the download down, so a muxer that has already been
     * stopped reports the drop instead of killing the reader.
     */
    fun addFrame(frame: VideoFrame): Boolean = try {
        if (closed || !frame.isVideo) false else muxFrame(frame)
    } catch (e: Exception) {
        Log.w(TAG, "frame dropped: ${e.message}")
        false
    }

    private fun muxFrame(frame: VideoFrame): Boolean {
        val hevc = !frame.isH264
        val expected = if (hevc) MediaFormat.MIMETYPE_VIDEO_HEVC else MediaFormat.MIMETYPE_VIDEO_AVC

        if (mime == null) {
            mime = expected
            muxer = MediaMuxer(path, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
        } else if (mime != expected) {
            Log.w(TAG, "codec changed mid-stream, ignoring")
            return false
        }

        // Collect config NALs (VPS/SPS/PPS or SPS/PPS) before starting the track.
        if (!started) {
            collectConfigNals(frame.payload, hevc)
            if (hasConfig(hevc)) {
                startTracks(hevc)
            } else {
                return false // waiting for config
            }
        }

        val nals = splitNals(frame.payload)
        val keyFrame = frame.isKeyFrameType || nals.any { isIrap(nalType(it, hevc), hevc) }
        writeSample(normalizeStartCodes(nals), frame.sequence, keyFrame)
        return true
    }

    private fun hasConfig(hevc: Boolean): Boolean = if (hevc) {
        configNals.any { nalType(it, hevc) == 32 } &&
            configNals.any { nalType(it, hevc) == 33 } &&
            configNals.any { nalType(it, hevc) == 34 }
    } else {
        configNals.any { nalType(it, hevc) == 7 } && configNals.any { nalType(it, hevc) == 8 }
    }

    private fun collectConfigNals(payload: ByteArray, hevc: Boolean) {
        for (nal in splitNals(payload)) {
            val t = nalType(nal, hevc)
            val isConfig = if (hevc) t == 32 || t == 33 || t == 34 else t == 7 || t == 8
            if (isConfig && configNals.none { it.contentEquals(nal) }) configNals.add(nal)
        }
    }

    /** IRAP (HEVC 16..23 = BLA/IDR/CRA) or AVC IDR (5). */
    private fun isIrap(type: Int, hevc: Boolean): Boolean =
        if (hevc) type in 16..23 else type == 5

    /**
     * Add both tracks and start the muxer.
     *
     * The audio track is added here rather than on the first audio record
     * because [MediaMuxer] refuses new tracks once started, and the video track
     * is what decides when starting is possible (it waits for the parameter
     * sets). A clip with no audio records simply leaves the track empty.
     */
    private fun startTracks(hevc: Boolean) {
        val m = muxer ?: return
        val mimeStr = if (hevc) MediaFormat.MIMETYPE_VIDEO_HEVC else MediaFormat.MIMETYPE_VIDEO_AVC
        val format = MediaFormat.createVideoFormat(mimeStr, width, height)
        format.setInteger(MediaFormat.KEY_FRAME_RATE, (1_000_000L / nominalFrameUs).toInt())
        // csd-0 = concatenated Annex-B config NALs (VPS+SPS+PPS or SPS+PPS),
        // normalised to 4-byte start codes.
        val csd = java.io.ByteArrayOutputStream()
        for (nal in configNals) csd.write(withFourByteStartCode(nal))
        format.setByteBuffer("csd-0", java.nio.ByteBuffer.wrap(csd.toByteArray()))
        trackIndex = m.addTrack(format)

        val audioFormat = MediaFormat.createAudioFormat(
            MediaFormat.MIMETYPE_AUDIO_AAC,
            SdAudio.SAMPLE_RATE,
            SdAudio.CHANNELS,
        ).apply {
            setInteger(MediaFormat.KEY_AAC_PROFILE, MediaCodecInfo.CodecProfileLevel.AACObjectLC)
            setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, 8 * 1024)
            // csd-0 for an mp4a track is the AudioSpecificConfig, not a header.
            setByteBuffer("csd-0", java.nio.ByteBuffer.wrap(SdAudio.ASC))
        }
        audioTrackIndex = m.addTrack(audioFormat)

        m.start()
        started = true
        Log.i(
            TAG,
            "muxer started: $mimeStr ${width}x${height} csd=${csd.size()}B track=$trackIndex; " +
                "audio aac ${SdAudio.SAMPLE_RATE}Hz x${SdAudio.CHANNELS} track=$audioTrackIndex",
        )
    }

    /**
     * Mux one audio record. Audio arrives on the same P2P reader thread as
     * video, so the same "already closed means drop" contract applies.
     *
     * The first audio record of a stream is the camera's own track header rather
     * than a frame ([SdAudio.isHeaderFrame]); writing it would put 232 bytes of
     * ASCII into the track as a sample and shift every later frame by one.
     */
    fun addAudioFrame(frame: VideoFrame): Boolean = try {
        if (closed || !frame.isAudio || !frame.payload.isNotEmpty()) {
            false
        } else if (!audioHeaderSeen && SdAudio.isHeaderFrame(frame.payload)) {
            audioHeaderSeen = true
            Log.i(TAG, "audio header record skipped (${frame.payload.size}B)")
            true
        } else {
            audioHeaderSeen = true
            muxAudio(frame.payload)
        }
    } catch (e: Exception) {
        Log.w(TAG, "audio sample dropped: ${e.message}")
        false
    }

    private fun muxAudio(payload: ByteArray): Boolean {
        val m = muxer ?: return false
        val track = audioTrackIndex
        // Before the video track exists the muxer has not started, and audio
        // samples written then would be lost with no way to add the track later.
        if (!started || track < 0) return false
        val nextUs = if (audioTimelineUs < 0) 0L else audioTimelineUs + SdAudio.FRAME_US
        // Audio that would run past the video it accompanies came from a repeat
        // burst the video dedup already threw away.
        if (timelineUs >= 0 && nextUs > timelineUs + AUDIO_TAIL_ALLOWANCE_US) return false
        audioTimelineUs = nextUs
        val info = MediaCodec.BufferInfo()
        // Every AAC frame is independently decodable.
        info.set(0, payload.size, audioTimelineUs, MediaCodec.BUFFER_FLAG_KEY_FRAME)
        m.writeSampleData(track, java.nio.ByteBuffer.wrap(payload), info)
        audioSamples++
        audioBytes += payload.size
        return true
    }

    /**
     * Advance the output timeline for one access unit.
     *
     * The frame sequence number in the stream header is the timing source: it
     * increments by exactly one per encoded frame, so a delta is an exact frame
     * count and multiplying by [nominalFrameUs] reproduces the original spacing
     * — including frames the transport dropped, which a simple per-sample
     * increment would silently compress.
     *
     * Across a seek seam the sequence jumps by an arbitrary amount (successive
     * GOPs are not adjacent in the encoder's counter), so the seam advances by a
     * single frame interval and the new sequence becomes the next reference.
     * Backwards or absurd jumps are treated the same way, keeping the output
     * strictly monotonic whatever the camera sends.
     */
    private fun nextPtsUs(sequence: Long): Long {
        val seam = seamPending
        seamPending = false

        if (timelineUs < 0) {
            timelineUs = 0
            lastSequence = sequence
            return 0
        }

        val usable = !seam &&
            sequence != VideoFrame.NO_TIMESTAMP &&
            lastSequence != VideoFrame.NO_TIMESTAMP
        val framesAdvanced = if (usable) sequence - lastSequence else -1L

        timelineUs += if (framesAdvanced in 1..MAX_SANE_FRAME_GAP) {
            framesAdvanced * nominalFrameUs
        } else {
            nominalFrameUs
        }
        lastSequence = sequence
        return timelineUs
    }

    private fun writeSample(payload: ByteArray, sequence: Long, keyFrame: Boolean) {
        val m = muxer ?: return
        val track = trackIndex
        if (track < 0) return
        val pts = nextPtsUs(sequence)
        val flags = if (keyFrame) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0
        if (keyFrame) keyFrameCount++
        val info = MediaCodec.BufferInfo()
        info.set(0, payload.size, pts, flags)
        m.writeSampleData(track, java.nio.ByteBuffer.wrap(payload), info)
        sampleCount++
        bytesWritten += payload.size
    }

    private fun nalType(nal: ByteArray, hevc: Boolean): Int {
        val off = startCodeLength(nal, 0)
        if (off >= nal.size) return -1
        return if (hevc) (nal[off].toInt() shr 1) and 0x3F else nal[off].toInt() and 0x1F
    }

    private fun startCodeLength(nal: ByteArray, at: Int): Int = when {
        nal.size >= at + 4 && nal[at] == 0.toByte() && nal[at + 1] == 0.toByte() &&
            nal[at + 2] == 0.toByte() && nal[at + 3] == 1.toByte() -> at + 4
        nal.size >= at + 3 && nal[at] == 0.toByte() && nal[at + 1] == 0.toByte() &&
            nal[at + 2] == 1.toByte() -> at + 3
        else -> at
    }

    /**
     * Rewrite every NAL with a 4-byte start code.
     *
     * `MPEG4Writer` splits an access unit back into NAL units before writing
     * the length prefixes it stores in the mdat, and its splitter assumes the
     * 4-byte form; a 3-byte start code costs a byte off each NAL length and
     * corrupts the sample. Normalising here removes that whole class of damage.
     */
    private fun normalizeStartCodes(nals: List<ByteArray>): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        for (nal in nals) out.write(withFourByteStartCode(nal))
        return out.toByteArray()
    }

    private fun withFourByteStartCode(nal: ByteArray): ByteArray {
        val body = startCodeLength(nal, 0)
        if (body == 4) return nal
        val out = ByteArray(4 + nal.size - body)
        out[3] = 1
        System.arraycopy(nal, body, out, 4, nal.size - body)
        return out
    }

    private fun splitNals(payload: ByteArray): List<ByteArray> {
        val nals = ArrayList<ByteArray>()
        var start = 0
        var i = 0
        while (i < payload.size - 3) {
            val is4 = i + 3 < payload.size && payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() &&
                payload[i + 2] == 0.toByte() && payload[i + 3] == 1.toByte()
            val is3 = payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() && payload[i + 2] == 1.toByte()
            if (is4 || is3) {
                if (start < i) nals.add(payload.copyOfRange(start, i))
                start = i
                i += if (is4) 4 else 3
            } else {
                i++
            }
        }
        if (start < payload.size) nals.add(payload.copyOfRange(start, payload.size))
        return nals
    }

    override fun close() {
        closed = true
        muxer?.let {
            try { if (started) it.stop() } catch (e: Exception) { Log.w(TAG, "stop failed: ${e.message}") }
            try { it.release() } catch (_: Exception) {}
        }
        muxer = null
        Log.i(
            TAG,
            "muxer closed: $sampleCount samples ($keyFrameCount key, $seamCount seams) " +
                "${bytesWritten}B ${durationMs}ms, audio $audioSamples samples " +
                "(${audioBytes}B, ${audioTimelineMs}ms) -> $path",
        )
    }

    /** Export a file to the public gallery (DCIM/O-KAM). */
    fun exportToGallery(context: Context): java.io.File? {
        val src = File(path)
        if (!src.exists()) return null
        val values = ContentValues().apply {
            put(MediaStore.Video.Media.DISPLAY_NAME, src.name)
            put(MediaStore.Video.Media.MIME_TYPE, "video/mp4")
            if (Build.VERSION.SDK_INT >= 29) {
                put(MediaStore.Video.Media.RELATIVE_PATH, "DCIM/O-KAM")
                put(MediaStore.Video.Media.IS_PENDING, 1)
            }
        }
        val uri = context.contentResolver.insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, values) ?: return null
        return try {
            context.contentResolver.openOutputStream(uri)?.use { out ->
                src.inputStream().use { it.copyTo(out) }
            }
            if (Build.VERSION.SDK_INT >= 29) {
                val v = ContentValues().apply { put(MediaStore.Video.Media.IS_PENDING, 0) }
                context.contentResolver.update(uri, v, null, null)
            }
            src
        } catch (e: Exception) {
            Log.w(TAG, "gallery export failed: ${e.message}")
            null
        }
    }

}
