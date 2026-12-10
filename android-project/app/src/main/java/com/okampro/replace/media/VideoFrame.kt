package com.okampro.replace.media

/**
 * One media record from the selected P2P channel.
 *
 * Frame layout, decoded from live `BMW1` captures (see docs/PROTOCOL.md §7):
 *   offset 0  : magic  0x55 0xAA 0x15 0xA8
 *   offset 4  : frame type (0x10 = H.265 keyframe, 0x11 = H.265 inter)
 *   offset 6  : (u16, per-frame counter of unknown modulus)
 *   offset 8  : capture clock, seconds (LE u32) — device-relative, NOT UNIX epoch
 *   offset 12 : frame sequence number (LE u32) — free-running, +1 per frame
 *   offset 16 : payload length (LE u32)
 *   offset 20 : (further metadata, reserved)
 *   payload   : Annex-B H.264 / H.265 NAL units
 *
 * Worked example — three consecutive frames, and one from a stream opened 47 s
 * later:
 * ```
 * 55aa15a8 10 00 7701 77570000 de1f0500 34800000 …  sec=22391 seq=335326 len=32820
 * 55aa15a8 11 00 b901 77570000 df1f0500 66010000 …  sec=22391 seq=335327 len=358
 * 55aa15a8 11 00 fd01 77570000 e01f0500 ea000000 …  sec=22391 seq=335328 len=234
 * 55aa15a8 10 00 3401 a6570000 8c220500 36810000 …  sec=22438 seq=336012 len=33078
 * ```
 * The seconds field advances by exactly 47 across that 47 s gap, confirming a
 * 1 Hz clock; the sequence field advances 686 over the same span, giving the
 * encoder's ~14.6 fps. Both are stream-relative, so only *deltas* are meaningful.
 *
 * That reading is the **live** channel's. The SD replay channel reuses the same
 * 32-byte header with different contents (docs/P2P_SD_PLAYBACK.md §3): offset 4
 * is a record-index-like counter rather than a class byte, and offsets 8..15 are
 * zero. So on the replay channel neither the type byte nor the clock/sequence
 * fields mean what they mean live, and [channel] is what decides how the record
 * is classified.
 *
 * `@JvmOverloads` keeps the shorter forms visible to Java; the instrumentation
 * checks construct frames directly.
 */
data class VideoFrame @JvmOverloads constructor(
    val type: Int,
    val payload: ByteArray,
    val header: ByteArray = EMPTY_HEADER,
    val channel: Int = CHANNEL_UNKNOWN,
) {
    companion object {
        val EMPTY_HEADER = ByteArray(0)

        /** Sentinel for a header field that is absent or implausible. */
        const val NO_TIMESTAMP = -1L

        /** P2P channel carrying the live preview and live recordings. */
        const val CHANNEL_LIVE = 1

        /**
         * P2P channel carrying the replayed SD recording, i.e. the reply to
         * `livestream.cgi?streamid=4&filename=…&download=1&`. Verified
         * end-to-end; see docs/P2P_SD_PLAYBACK.md §2.
         */
        const val CHANNEL_SD_REPLAY = 4

        /** Channel not known to the classifier (payload sniffing only). */
        const val CHANNEL_UNKNOWN = -1

        private const val OFF_CLOCK_SEC = 8
        private const val OFF_SEQUENCE = 12

        /** Replay-channel record index, stored where live frames keep type+counter. */
        private const val OFF_REPLAY_INDEX = 4

        /** Guards against a resynchronised header being read as a huge delta. */
        private const val MAX_PLAUSIBLE_U32 = 0xFFFF_FFFFL

        /**
         * How many NAL headers of a replay payload the codec sniff reads.
         *
         * A key frame carries its parameter sets first, so a handful is enough;
         * the cap keeps a large payload from being scanned end to end on every
         * classification.
         */
        private const val MAX_NAL_HEADERS = 8

        /**
         * Class byte of an audio record on the replay channel.
         *
         * The live channel puts the same value in its own class byte: the
         * firmware's `app_check_frame_type` table treats 0x09 as
         * audio/auxiliary data. On the replay channel the byte sits inside the
         * little-endian record index at offset 4 rather than in a byte of its
         * own, which is why it was missed.
         */
        const val REPLAY_CLASS_AUDIO = 0x09

        /** Class byte of a video record on the replay channel. */
        const val REPLAY_CLASS_VIDEO = 0x10
    }

    /** True when this record came off the SD replay channel. */
    val isSdReplay: Boolean get() = channel == CHANNEL_SD_REPLAY

    /**
     * Exact video classification used by the official libOKSMARTPLAY.so.
     *
     * Its exported `app_check_frame_type` jump table maps 0x00, 0x01, 0x03,
     * 0x10 and 0x11 to class 0 (video). In particular, 0x09 is class 1
     * (audio/auxiliary data), not H.264. Treating every non-HEVC packet as AVC
     * made MediaCodec alternate AVC/HEVC once per audio packet.
     *
     * That table applies to the live channels only. On the replay channel offset
     * 4 holds a record index, not a class byte, so the class has to come from
     * the payload — and "the payload is not empty" is not enough, because this
     * stream interleaves **audio** records with the video ones. Measured
     * 2026-09-19 against the camera, the replay of `20260919072244_010.mp4`
     * delivers:
     *
     * ```
     * record 0:   40822 B  VPS,SPS,PPS,IDR_W_RADL     <- video
     * record 1:     232 B  (no start code at all)     <- audio
     * record 2:    8354 B  TRAIL_R                    <- video
     * record 3:     362 B  (no start code at all)     <- audio
     * ```
     *
     * Every record has a 32-byte header, so an audio record is a perfectly
     * well-formed record with a payload that is not Annex-B at all. Feeding
     * those to MediaCodec corrupts the video decoder's state — the screen shows
     * a green picture with the right luma and no chroma — and the earlier
     * version did exactly that, because it had no way to tell them apart.
     *
     * So: a replay record is video when its payload actually carries an Annex-B
     * NAL. The audio records are dropped from the video track, which is what
     * the muxer wants too.
     */
    val isVideo: Boolean
        get() = if (isSdReplay) {
            !isAudio && payload.isNotEmpty() && nalOffsets(1) != null
        } else {
            type == 0x00 || type == 0x01 || type == 0x03 || type == 0x10 || type == 0x11
        }

    /**
     * True when this replay record carries audio.
     *
     * The record header's low byte is a class byte after all: `0x09` for audio
     * and `0x10` for video, the same values the live channel uses. Measured on
     * 2026-09-19 by reading the records off channel 4
     * (`research/private/sd_audio_dump.py`): a replay of `20260919072244_010.mp4`
     * is 84 records of which 26 carry `…09 04…` and 56 carry `…10 04…`, and the
     * 56 match the frame count of the mp4 downloaded from it.
     *
     * This is what a decoder needs and what the payload sniff only infers: the
     * audio payloads are raw AAC (no Annex-B start code anywhere), so "has no
     * start code" happens to work, but "the camera labelled it 0x09" is the
     * camera's own answer.
     */
    val isAudio: Boolean
        get() = isSdReplay && (type and 0xFF) == REPLAY_CLASS_AUDIO

    /**
     * True when the payload is AVC rather than HEVC.
     *
     * Live frames are classified by the header's type byte. Replay frames are
     * sniffed from the Annex-B payload instead, because that byte is a record
     * index there: the documented replay capture is raw **HEVC** starting with a
     * VPS (`00 00 00 01 40 01 …`), and a muxer that trusted the type byte would
     * build the wrong track.
     */
    val isH264: Boolean
        get() = if (isSdReplay) replayLooksLikeAvc() else isVideo && type != 0x10 && type != 0x11

    /**
     * Timeline download boundary records handled specially by the official library.
     *
     * These are a control concept of the timeline channels (2 and 3). On the
     * replay channel offset 4 is a record index, so a 0x63 or 0x64 low byte there
     * is a coincidence and must not be mistaken for a start/end marker — doing so
     * would silently drop media or end a transfer early.
     */
    val isTimelineControl: Boolean
        get() = !isSdReplay && (type == 0x63 || type == 0x64)
    val isTimelineStart: Boolean get() = isTimelineControl && type == 0x63
    val isTimelineEnd: Boolean get() = isTimelineControl && type == 0x64

    /** H.265 keyframes are type 0x10; H.264 keyframes are detected from NAL types. */
    val isKeyFrameType: Boolean
        get() = if (isSdReplay) replayLooksLikeKeyFrame() else type == 0x00 || type == 0x10

    /**
     * Free-running frame sequence number, or [NO_TIMESTAMP] when absent.
     *
     * This is the authoritative timing source on the live channels: it advances
     * by exactly one per frame, so a delta gives an exact frame count even across
     * a seek seam, where a wall clock would only give an ambiguous gap.
     *
     * Absent on the replay channel, whose header zeroes bytes 8..15
     * (docs/P2P_SD_PLAYBACK.md §3). Consumers then fall back to counting frames,
     * which is what the reference muxer does when it supplies a fixed rate.
     */
    val sequence: Long
        get() = when {
            isSdReplay -> NO_TIMESTAMP
            header.size < OFF_SEQUENCE + 4 -> NO_TIMESTAMP
            else -> u32(OFF_SEQUENCE)
        }

    /** Device-relative capture clock in seconds, or [NO_TIMESTAMP] when absent. */
    val clockSec: Long
        get() = when {
            isSdReplay -> NO_TIMESTAMP
            header.size < OFF_CLOCK_SEC + 4 -> NO_TIMESTAMP
            else -> u32(OFF_CLOCK_SEC)
        }

    /**
     * Capture time in microseconds on the device's own relative clock, or
     * [NO_TIMESTAMP]. Only differences between frames of one stream are
     * meaningful — this is not a wall-clock time.
     */
    val captureUs: Long
        get() {
            val sec = clockSec
            if (sec == NO_TIMESTAMP || sec > MAX_PLAUSIBLE_U32) return NO_TIMESTAMP
            return sec * 1_000_000L
        }

    /**
     * Replay-channel record index (LE u32 at offset 4), or [NO_TIMESTAMP] on any
     * other channel. Logged for correlation only: the documented capture calls it
     * "record-index-like, monotonic" but never ties it to a frame or time unit, so
     * it is deliberately not used as a timestamp.
     */
    val recordIndex: Long
        get() = if (isSdReplay && header.size >= OFF_REPLAY_INDEX + 4) {
            u32(OFF_REPLAY_INDEX)
        } else {
            NO_TIMESTAMP
        }

    private fun u32(offset: Int): Long =
        (header[offset].toLong() and 0xFF) or
            ((header[offset + 1].toLong() and 0xFF) shl 8) or
            ((header[offset + 2].toLong() and 0xFF) shl 16) or
            ((header[offset + 3].toLong() and 0xFF) shl 24)

    /**
     * AVC-or-HEVC guess for a replay payload.
     *
     * HEVC is the default because the verified capture is raw HEVC Annex-B
     * beginning with a VPS. Only a payload carrying AVC's own **structural**
     * NALs — SPS(7), PPS(8) or IDR(5) with a non-zero `nal_ref_idc` — flips it.
     *
     * Why the whole payload and not its first byte
     * --------------------------------------------
     * The first version read one byte: `firstNalHeaderByte()` after the first
     * start code, classified as AVC when its low five bits were 1, 5, 7 or 8
     * and its HEVC reading was not a parameter set or an IRAP. That is one byte
     * of a compressed stream, and it guessed wrong on the real camera: measured
     * 2026-09-19, replaying `20260919083356_010.mp4`, the decoder was created
     * for **H.264** and then rebuilt for HEVC one frame later once a frame
     * sniffed differently. The rebuild discards the reference frames the first
     * decoder held, and a one-second event clip has no second keyframe, so the
     * screen kept the previous clip's last picture and looked like a hung
     * player — with 561,523 bytes of the requested recording already received.
     *
     * The failure mode was a byte that reads two ways: HEVC type 4 (TSA_N,
     * header byte 0x08) has the low five bits of an AVC PPS, and HEVC type 1
     * (0x02) those of an AVC non-IDR slice. Requiring AVC's structural NALs
     * removes both readings, because HEVC's header layout puts the type in bits
     * 1..6 and leaves `nal_ref_idc` (bits 5..6) zero for those types. A
     * structural mismatch costs a whole clip; a payload with none of these NALs
     * stays HEVC, which is what this firmware sends.
     */
    private fun replayLooksLikeAvc(): Boolean {
        val offsets = nalOffsets() ?: return false
        // Every NAL carrying a valid HEVC header is decisive: HEVC's header is a
        // bit field (forbidden bit, 6-bit type, layer id, temporal id) and an
        // AVC byte stream does not satisfy it across a whole payload.
        if (offsets.all { isHevcHeader(it) }) return false
        // Otherwise AVC still needs its own structural evidence. A lone slice
        // byte is not evidence: HEVC's 0x08 and 0x02 land on the same low five
        // bits as an AVC PPS and a non-IDR slice.
        return offsets.any { isAvcStructural(it) }
    }

    /**
     * True when the NAL at [offset] carries a valid HEVC two-byte header.
     *
     * `forbidden_zero_bit = 0`, `nuh_layer_id = 0` (five bits split across the
     * two bytes) and `nuh_temporal_id_plus1 != 0`. This is the field layout, not
     * a heuristic: it is what tells HEVC's `0x40 01` (VPS) apart from an AVC
     * stream's bytes, which are free to be anything.
     */
    private fun isHevcHeader(offset: Int): Boolean {
        if (offset + 1 >= payload.size) return false
        val b0 = payload[offset].toInt() and 0xFF
        val b1 = payload[offset + 1].toInt() and 0xFF
        val forbiddenZeroBit = (b0 shr 7) and 0x1
        val layerIdHigh = b0 and 0x1
        val layerIdLow = (b1 shr 3) and 0x1F
        val temporalIdPlus1 = b1 and 0x07
        return forbiddenZeroBit == 0 && layerIdHigh == 0 && layerIdLow == 0 && temporalIdPlus1 != 0
    }

    /** AVC SPS(7), PPS(8) or IDR(5) with a non-zero `nal_ref_idc`. */
    private fun isAvcStructural(offset: Int): Boolean {
        val b = payload[offset].toInt() and 0xFF
        val refIdc = (b shr 5) and 0x3
        val type = b and 0x1F
        return refIdc != 0 && (type == 7 || type == 8 || type == 5)
    }

    /** NAL type of the unit at [offset] under [hevc]'s numbering. */
    private fun nalType(offset: Int, hevc: Boolean): Int {
        val b = payload[offset].toInt() and 0xFF
        return if (hevc) (b and 0x7E) shr 1 else b and 0x1F
    }

    /**
     * Byte offsets of up to [limit] Annex-B NAL headers in this payload, or null
     * when the payload has no start code at all.
     *
     * `00 00 01` inside a NAL's payload is excluded by the standard's
     * emulation-prevention rule, so a start code found here is a real boundary.
     */
    private fun nalOffsets(limit: Int = MAX_NAL_HEADERS): IntArray? {
        val offsets = ArrayList<Int>(limit)
        var i = 0
        while (i + 3 < payload.size && offsets.size < limit) {
            val start = when {
                payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() &&
                    payload[i + 2] == 1.toByte() -> i + 3
                payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() &&
                    payload[i + 2] == 0.toByte() && payload[i + 3] == 1.toByte() -> i + 4
                else -> {
                    i++
                    continue
                }
            }
            if (start >= payload.size) break
            offsets += start
            i = start + 1
        }
        return if (offsets.isEmpty()) null else offsets.toIntArray()
    }

    /**
     * True when this record carries a key picture.
     *
     * Scanned across the payload rather than read off its first NAL: the
     * parameter sets and the IDR are not always first (a replay record can open
     * on a trailing picture), and one leading non-key NAL used to hide the key
     * frame behind it.
     */
    private fun replayLooksLikeKeyFrame(): Boolean {
        val offsets = nalOffsets() ?: return false
        return if (isH264) {
            offsets.any { nalType(it, hevc = false) == 5 }
        } else {
            offsets.any { nalType(it, hevc = true) in 16..21 }
        }
    }

    /** Stable identity of the payload bytes, used to detect re-sent frames after a seek. */
    val fingerprint: Long
        get() = (payload.size.toLong() shl 32) or (payload.contentHashCode().toLong() and 0xFFFFFFFFL)

    override fun equals(other: Any?): Boolean =
        other is VideoFrame && other.type == type && other.payload.contentEquals(payload)

    override fun hashCode(): Int = 31 * type + payload.contentHashCode()
}
