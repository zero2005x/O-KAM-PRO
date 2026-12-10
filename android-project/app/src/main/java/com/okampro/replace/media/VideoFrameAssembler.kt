package com.okampro.replace.media

import android.util.Log

/**
 * Reassembles media records from the selected raw P2P channel. Tolerates
 * arbitrary chunk boundaries and re-synchronises on the frame magic if the
 * stream ever drifts.
 *
 * Header layout is the same 32 bytes on every media channel
 * (docs/P2P_SD_PLAYBACK.md §3): magic at 0, little-endian record type at 4,
 * little-endian payload length at 16, payload at 32. What differs is the
 * meaning of the middle fields, and therefore the framing rules:
 *
 *  - **Live channels** (1, and the timeline channels 2 and 3) put a class byte
 *    at offset 4 and a capture clock/sequence at 8..15, and use zero-length
 *    0x63/0x64 records as timeline boundaries.
 *  - **The SD replay channel** (4) puts a record index at offset 4, zeroes
 *    8..15, and opens with a **header-only metadata packet** (length 0) before
 *    any media. Its tail packet is routinely truncated mid-payload while the
 *    camera is still sending, which is the end of the stream, not an error.
 *
 * The channel is therefore part of the framing state, set by [setChannel] when
 * the reader switches.
 */
class VideoFrameAssembler {
    companion object {
        private const val TAG = "VideoFrameAssembler"
        const val FRAME_HEADER_BYTES = 32
        const val FRAME_MAGIC = 0xA815AA55.toInt()
        const val MAX_FRAME_BYTES = 8 * 1024 * 1024

        /**
         * How long the replay channel may stay silent with a complete header and
         * an incomplete payload before that packet counts as the truncated tail.
         *
         * The reference reader learns the same thing from a read timeout on the
         * declared length (`read_exact` in `tools/okam-watch/lib/sdclip.py`):
         * the payload simply never arrives. Silence is the only signal available
         * to a caller that reads whatever bytes happen to be there, so the
         * decision is time-based. See docs/P2P_SD_PLAYBACK.md §3.
         */
        const val TAIL_IDLE_MS = 4_000L

        /**
         * Whether records arriving on [channel] use the SD replay's framing
         * rules.
         *
         * This is the whole channel decision, in one place, so it can be tested
         * without a camera: **only** channel 4 uses replay framing. The live
         * channel (1), the timeline channels (2, 3) and an unknown channel all
         * keep the live rules — an unset channel must never be treated as the
         * replay channel, or live media would be parsed with the wrong header
         * fields.
         */
        fun usesReplayFraming(channel: Int): Boolean = channel == VideoFrame.CHANNEL_SD_REPLAY
    }

    private val buffer = ByteAccumulator()
    private var frameCount = 0
    private var discardedBytes = 0L
    private var firstDiscardLogged = false
    private var firstInvalidLengthLogged = false

    /** Framing rules follow this channel; see the class comment. */
    @Volatile
    private var channel = VideoFrame.CHANNEL_UNKNOWN

    /** Timestamp of the last [append], used for the truncated-tail decision. */
    private var lastAppendAt = 0L

    /** Header-only metadata packets seen on the replay channel. */
    private var metadataPackets = 0

    /** Set once the truncated tail has been reported, so it is reported once. */
    private var truncatedTail = false

    /**
     * Sequence number of the first frame of the previous stream, kept across
     * [resetForNewStream] so consecutive opens can be compared.
     *
     * The camera's sequence counter (header offset 12) is free-running at the
     * encoder's frame rate. If two opens of the *same* clip start at sequence
     * numbers separated by roughly (wall-clock gap x fps), the camera is
     * relaying live video rather than replaying the recording. This is a hint
     * for the log, not a verdict: on the replay channel offset 12 is zero, so
     * the comparison uses the record index there, and the only decisive check
     * remains the timestamp burned into a decoded frame
     * (docs/P2P_SD_PLAYBACK.md §6).
     */
    private var previousStreamFirstSeq = -1L
    private var previousStreamStartedAt = 0L

    @Synchronized
    fun append(data: ByteArray) {
        buffer.append(data)
        lastAppendAt = System.currentTimeMillis()
    }

    /**
     * Adopt the framing rules of [channel].
     *
     * Called from the reader's channel selector, so it must be cheap when the
     * channel has not changed; a real change discards pending bytes, which can
     * only belong to the previous channel's framing.
     */
    @Synchronized
    fun setChannel(channel: Int) {
        if (channel == this.channel) return
        this.channel = channel
        val pending = buffer.clear()
        resetStreamState()
        if (pending > 0) {
            Log.i(TAG, "framing channel -> $channel (discarded ${pending}B pending from prior channel)")
        } else {
            Log.i(TAG, "framing channel -> $channel")
        }
    }

    /** True while the replay channel's framing rules are in force. */
    private fun replayFraming(): Boolean = usesReplayFraming(channel)

    /**
     * Mark the start of a new stream so the next frame's sequence number is
     * compared against the previous stream's. Call this immediately before
     * issuing a playback/stream start command.
     */
    @Synchronized
    fun resetForNewStream() {
        val pending = buffer.clear()
        resetStreamState()
        if (pending > 0) Log.i(TAG, "new stream: discarded ${pending}B pending from prior channel")
    }

    private fun resetStreamState() {
        frameCount = 0
        discardedBytes = 0
        firstDiscardLogged = false
        firstInvalidLengthLogged = false
        metadataPackets = 0
        truncatedTail = false
        lastAppendAt = 0
    }

    /** Extracts the next complete frame, or null if more bytes are needed. */
    @Synchronized
    fun nextFrame(): VideoFrame? {
        while (buffer.available() >= FRAME_HEADER_BYTES) {
            if (buffer.peekInt32LE(0) != FRAME_MAGIC) {
                if (!firstDiscardLogged) {
                    val head = buffer.peekBytes(0, minOf(64, buffer.available()))
                    Log.w(
                        TAG,
                        "parser resync: magic mismatch, raw[${head.size}]=${head.toHex()} " +
                            "(expected 55aa15a8); bytes will be discarded one at a time",
                    )
                    firstDiscardLogged = true
                }
                buffer.skip(1)
                discardedBytes++
                continue
            }
            val replay = replayFraming()
            // The live channels carry a class byte at offset 4; the replay channel
            // carries a record index there, so keep the whole little-endian word
            // (it is logged, never dispatched on).
            val type = if (replay) buffer.peekInt32LE(4) else buffer.peekByte(4)
            val length = buffer.peekInt32LE(16)
            val timelineControl = !replay && (type == 0x63 || type == 0x64)

            // A zero length on the replay channel is the header-only metadata
            // packet that opens the stream. It carries no media and is not an
            // error: consume the header and carry on. On the live channels a zero
            // length has always meant a desync and is still resynced byte by byte.
            if (replay && length == 0) {
                metadataPackets++
                if (metadataPackets <= 2) {
                    Log.i(
                        TAG,
                        "replay metadata packet #$metadataPackets type=$type len=0 " +
                            "hdr=${buffer.peekBytes(0, FRAME_HEADER_BYTES).toHex()}",
                    )
                }
                buffer.skip(FRAME_HEADER_BYTES)
                continue
            }

            if (length < 0 || (length == 0 && !timelineControl) || length > MAX_FRAME_BYTES) {
                if (!firstInvalidLengthLogged) {
                    val head = buffer.peekBytes(0, minOf(64, buffer.available()))
                    Log.w(
                        TAG,
                        "parser resync: invalid payload length=$length type=0x%02x raw[${head.size}]=${head.toHex()}"
                            .format(type),
                    )
                    firstInvalidLengthLogged = true
                }
                buffer.skip(1)
                discardedBytes++
                continue
            }
            if (buffer.available() < FRAME_HEADER_BYTES + length) return null
            val header = buffer.peekBytes(0, FRAME_HEADER_BYTES)
            val payload = buffer.peekBytes(FRAME_HEADER_BYTES, length)
            buffer.skip(FRAME_HEADER_BYTES + length)
            val frame = VideoFrame(type, payload, header, channel)
            if (discardedBytes > 0) {
                Log.w(TAG, "parser recovered frame magic after discarding ${discardedBytes}B")
                discardedBytes = 0
            }
            if (frame.isTimelineControl) {
                Log.i(
                    TAG,
                    "timeline control type=0x%02x payload=${length}B hdr=%s".format(
                        type, header.joinToString("") { "%02x".format(it) },
                    ),
                )
                return frame
            }
            frameCount++
            if (frameCount == 1) logStreamOpening(frame, length)
            else if (frameCount <= 3) {
                Log.i(TAG, "frame #$frameCount type=0x%02x bytes=$length ${describe(frame)}".format(type))
            } else if (frameCount % 60 == 0) {
                Log.i(TAG, "frame #$frameCount type=0x%02x bytes=$length ${describe(frame)}".format(type))
            }
            return frame
        }
        return null
    }

    /**
     * Report the replay channel's truncated tail packet, if that is what the
     * buffer now holds.
     *
     * Called from the reader's timeout path, which is the moment "no more bytes
     * are coming" becomes observable. A complete header whose declared payload
     * has still not arrived after [TAIL_IDLE_MS] of silence is the end of the
     * stream and must not be treated as an error
     * (docs/P2P_SD_PLAYBACK.md §3). Reported once per stream.
     */
    @Synchronized
    fun truncatedTailDetected(): Boolean {
        if (truncatedTail || !replayFraming()) return false
        if (buffer.available() < FRAME_HEADER_BYTES) return false
        if (buffer.peekInt32LE(0) != FRAME_MAGIC) return false
        val length = buffer.peekInt32LE(16)
        if (length <= 0 || length > MAX_FRAME_BYTES) return false
        val received = buffer.available()
        if (received >= FRAME_HEADER_BYTES + length) return false
        if (lastAppendAt == 0L || System.currentTimeMillis() - lastAppendAt < TAIL_IDLE_MS) return false
        truncatedTail = true
        Log.i(
            TAG,
            "replay tail packet truncated: declared ${length}B, only " +
                "${received - FRAME_HEADER_BYTES}B arrived, channel idle -> end of stream",
        )
        return true
    }

    private fun ByteArray.toHex(): String =
        joinToString(" ") { "%02x".format(it.toInt() and 0xFF) }

    /** Timing/correlation fields as they are actually meaningful for the channel. */
    private fun describe(frame: VideoFrame): String =
        if (frame.isSdReplay) "recordIndex=${frame.recordIndex}"
        else "seq=${frame.sequence} clock=${frame.clockSec}s"

    /**
     * Log the first frame of a stream and, when a previous stream is on record,
     * a heuristic read on whether this one is a genuine recording or a live relay.
     */
    private fun logStreamOpening(frame: VideoFrame, length: Int) {
        val now = System.currentTimeMillis()
        val counter = if (frame.isSdReplay) frame.recordIndex else frame.sequence
        Log.i(
            TAG,
            "frame #1 type=0x%02x bytes=$length ${describe(frame)} hdr=%s".format(
                frame.type, frame.header.joinToString("") { "%02x".format(it) },
            ),
        )
        val prevSeq = previousStreamFirstSeq
        val prevAt = previousStreamStartedAt
        if (prevSeq >= 0 && counter != VideoFrame.NO_TIMESTAMP && prevAt > 0) {
            val gapSec = (now - prevAt) / 1000.0
            val seqDelta = counter - prevSeq
            // A replayed file restarts at its own position, so consecutive opens
            // of the same clip should give a small (ideally ~0) delta. A live
            // relay keeps counting, giving delta ~ gap x fps. On the replay
            // channel this compares record indices and is a hint only.
            val impliedFps = if (gapSec > 1.0) seqDelta / gapSec else Double.NaN
            val verdict = when {
                seqDelta in -30..30 -> "restarted (index/sequence did not track wall clock)"
                impliedFps in 5.0..40.0 -> "tracks wall clock (live relay?)"
                else -> "INCONCLUSIVE"
            }
            Log.w(
                TAG,
                (
                    "stream provenance hint [${if (frame.isSdReplay) "record index" else "sequence"}]: " +
                        "delta=$seqDelta over %.1fs (implied %.1f fps) -> %s; " +
                        "not proof, decode a frame and read its on-screen clock"
                    ).format(gapSec, impliedFps, verdict),
            )
        }
        previousStreamFirstSeq = counter
        previousStreamStartedAt = now
    }
}
