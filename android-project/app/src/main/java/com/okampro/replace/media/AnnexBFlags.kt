package com.okampro.replace.media

import android.media.MediaCodec

/** Parameter sets bundled with an IDR are a picture, not a config-only buffer. */
object AnnexBFlags {

    /**
     * How many NAL units [describe] reports, and [nalTypes] returns.
     *
     * A key record carries its parameter sets first, so a handful names the
     * shape of the record without walking a 40 KB payload on every frame.
     */
    const val NAL_REPORT_LIMIT = 8

    @JvmStatic
    fun flags(payload: ByteArray, hevc: Boolean): Int {
        var config = false
        var picture = false
        var key = false
        var i = 0
        while (i + 3 < payload.size) {
            val start = when {
                payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() && payload[i + 2] == 1.toByte() -> i + 3
                payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() &&
                    payload[i + 2] == 0.toByte() && payload[i + 3] == 1.toByte() -> i + 4
                else -> { i++; continue }
            }
            if (start >= payload.size || (hevc && start + 1 >= payload.size)) break
            val type = if (hevc) (payload[start].toInt() and 0x7E) shr 1 else payload[start].toInt() and 0x1F
            config = config || if (hevc) type in 32..34 else type == 7 || type == 8
            picture = picture || if (hevc) type in 0..31 else type in 1..5
            key = key || if (hevc) type in 16..21 else type == 5
            i = start + if (hevc) 2 else 1
        }
        return when {
            key -> MediaCodec.BUFFER_FLAG_KEY_FRAME
            config && !picture -> MediaCodec.BUFFER_FLAG_CODEC_CONFIG
            else -> 0
        }
    }

    /**
     * Wall-clock duration of one frame, for logging only.
     *
     * The replay channel's header carries a record index instead of a
     * timestamp, so the decoder advances its presentation time by a fixed step;
     * this is that step, named so the log line can say which clock it is.
     */
    const val FRAME_STEP_US = 33_000L

    /**
     * The NAL types in [payload], in order, as `VPS(32),SPS(33),IDR(19),…`.
     *
     * Diagnostics for the first record of a stream: whether it carries the
     * parameter sets decides whether a decoder can produce a picture at all,
     * and a "green" surface — luma present, chroma absent — is what this
     * hardware shows when it cannot. Types are named for HEVC; AVC numbers are
     * printed as-is because the same numbers mean something else there.
     */
    @JvmStatic
    @JvmOverloads
    fun describe(payload: ByteArray, hevc: Boolean, limit: Int = NAL_REPORT_LIMIT): String {
        val types = nalTypes(payload, hevc, limit)
        val truncated = types.size == limit && countNals(payload, hevc) > limit
        val names = types.joinToString(",") { if (hevc) hevcName(it) else "AVC($it)" }
        return if (truncated) "$names,…" else names
    }

    /** True when [payload] carries HEVC VPS/SPS/PPS (AVC: SPS/PPS). */
    @JvmStatic
    fun hasParameterSets(payload: ByteArray, hevc: Boolean): Boolean {
        var i = 0
        while (i + 3 < payload.size) {
            val start = nextStartCode(payload, i) ?: return false
            if (start >= payload.size || (hevc && start + 1 >= payload.size)) return false
            val type = if (hevc) (payload[start].toInt() and 0x7E) shr 1 else payload[start].toInt() and 0x1F
            if (if (hevc) type in 32..34 else type == 7 || type == 8) return true
            i = start + if (hevc) 2 else 1
        }
        return false
    }

    /**
     * Extract Annex-B codec-configuration NALs from [payload] for `MediaFormat`
     * `csd-0` (HEVC: VPS+SPS+PPS concatenated; AVC: SPS) and optional `csd-1`
     * (AVC: PPS). Each NAL is prefixed with a 4-byte start code.
     *
     * Supplying parameter sets at `MediaCodec.configure` time prevents hardware
     * decoders on Android 16 (notably `c2.mtk.hevc.decoder`) from performing a
     * mid-stream flush that drops the opening IDR of a short SD event clip.
     */
    @JvmStatic
    fun extractCodecConfig(payload: ByteArray, hevc: Boolean): Pair<ByteArray, ByteArray?>? {
        val nals = splitNals(payload)
        if (nals.isEmpty()) return null
        if (hevc) {
            val out = java.io.ByteArrayOutputStream()
            for ((start, end) in nals) {
                if (start + 1 >= end) continue
                val type = (payload[start].toInt() and 0x7E) shr 1
                if (type in 32..34) {
                    out.write(START_CODE_4)
                    out.write(payload, start, end - start)
                }
            }
            val bytes = out.toByteArray()
            return if (bytes.isNotEmpty()) bytes to null else null
        } else {
            val sps = java.io.ByteArrayOutputStream()
            val pps = java.io.ByteArrayOutputStream()
            for ((start, end) in nals) {
                if (start >= end) continue
                when (payload[start].toInt() and 0x1F) {
                    7 -> {
                        sps.write(START_CODE_4)
                        sps.write(payload, start, end - start)
                    }
                    8 -> {
                        pps.write(START_CODE_4)
                        pps.write(payload, start, end - start)
                    }
                }
            }
            val spsBytes = sps.toByteArray()
            val ppsBytes = pps.toByteArray()
            return if (spsBytes.isNotEmpty()) {
                spsBytes to ppsBytes.takeIf { it.isNotEmpty() }
            } else {
                null
            }
        }
    }

    /**
     * Parse the display width and height from the first HEVC SPS (NAL type 33)
     * in [payload] (ITU-T H.265 §7.3.2.2.1), applying the conformance window
     * crop when present. Returns `null` if no valid HEVC SPS is found.
     */
    @JvmStatic
    fun parseHevcDimensions(payload: ByteArray): Pair<Int, Int>? {
        for ((start, end) in splitNals(payload)) {
            if (start + 2 >= end) continue
            val type = (payload[start].toInt() and 0x7E) shr 1
            if (type != 33) continue
            val rbsp = stripEmulationPrevention(payload, start + 2, end)
            val dims = parseHevcSpsRbsp(rbsp)
            if (dims != null) return dims
        }
        return null
    }

    private val START_CODE_4 = byteArrayOf(0, 0, 0, 1)

    /** Return `(nalStart, nalEnd)` byte ranges for every Annex-B NAL in [payload]. */
    private fun splitNals(payload: ByteArray): List<Pair<Int, Int>> {
        val starts = ArrayList<Pair<Int, Int>>() // (startCodeOffset, nalHeaderOffset)
        var i = 0
        while (i + 3 < payload.size) {
            when {
                payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() && payload[i + 2] == 1.toByte() -> {
                    starts += i to (i + 3)
                    i += 3
                }
                payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() &&
                    payload[i + 2] == 0.toByte() && payload[i + 3] == 1.toByte() -> {
                    starts += i to (i + 4)
                    i += 4
                }
                else -> i++
            }
        }
        if (starts.isEmpty()) return emptyList()
        val ranges = ArrayList<Pair<Int, Int>>(starts.size)
        for (idx in starts.indices) {
            val nalStart = starts[idx].second
            val nalEnd = if (idx + 1 < starts.size) starts[idx + 1].first else payload.size
            if (nalStart < nalEnd) ranges += nalStart to nalEnd
        }
        return ranges
    }

    private fun stripEmulationPrevention(src: ByteArray, from: Int, to: Int): ByteArray {
        val out = ByteArray(to - from)
        var outLen = 0
        var zeros = 0
        for (i in from until to) {
            val b = src[i].toInt() and 0xFF
            if (zeros >= 2 && b == 0x03) {
                zeros = 0
                continue
            }
            out[outLen++] = b.toByte()
            zeros = if (b == 0) zeros + 1 else 0
        }
        return out.copyOf(outLen)
    }

    private fun parseHevcSpsRbsp(rbsp: ByteArray): Pair<Int, Int>? {
        val br = BitReader(rbsp)
        if (!br.skipBits(4)) return null // sps_video_parameter_set_id
        val maxSubLayersMinus1 = br.readBits(3)
        if (maxSubLayersMinus1 < 0) return null
        if (!br.skipBits(1)) return null // sps_temporal_id_nesting_flag

        // profile_tier_level(1, maxSubLayersMinus1)
        if (!br.skipBits(96)) return null
        val subProfilePresent = BooleanArray(maxSubLayersMinus1)
        val subLevelPresent = BooleanArray(maxSubLayersMinus1)
        for (i in 0 until maxSubLayersMinus1) {
            val p = br.readBits(1)
            val l = br.readBits(1)
            if (p < 0 || l < 0) return null
            subProfilePresent[i] = p == 1
            subLevelPresent[i] = l == 1
        }
        if (maxSubLayersMinus1 > 0) {
            if (!br.skipBits((8 - maxSubLayersMinus1) * 2)) return null
        }
        for (i in 0 until maxSubLayersMinus1) {
            if (subProfilePresent[i] && !br.skipBits(88)) return null
            if (subLevelPresent[i] && !br.skipBits(8)) return null
        }

        if (br.readUe() < 0) return null // sps_seq_parameter_set_id
        val chromaFormatIdc = br.readUe()
        if (chromaFormatIdc !in 0..3) return null
        if (chromaFormatIdc == 3 && !br.skipBits(1)) return null // separate_colour_plane_flag

        val picWidth = br.readUe()
        val picHeight = br.readUe()
        if (picWidth <= 0 || picHeight <= 0) return null

        val conformanceWindowFlag = br.readBits(1)
        if (conformanceWindowFlag < 0) return null
        var width = picWidth
        var height = picHeight
        if (conformanceWindowFlag == 1) {
            val left = br.readUe()
            val right = br.readUe()
            val top = br.readUe()
            val bottom = br.readUe()
            if (left < 0 || right < 0 || top < 0 || bottom < 0) return null
            val subWidthC = if (chromaFormatIdc == 1 || chromaFormatIdc == 2) 2 else 1
            val subHeightC = if (chromaFormatIdc == 1) 2 else 1
            width -= subWidthC * (left + right)
            height -= subHeightC * (top + bottom)
        }
        return if (width in 64..8192 && height in 64..8192) width to height else null
    }

    private class BitReader(private val data: ByteArray) {
        private var bitPos = 0
        private val totalBits = data.size * 8

        fun skipBits(n: Int): Boolean {
            if (n < 0 || bitPos + n > totalBits) return false
            bitPos += n
            return true
        }

        fun readBits(n: Int): Int {
            if (n <= 0 || n > 31 || bitPos + n > totalBits) return -1
            var value = 0
            for (i in 0 until n) {
                val byteIdx = bitPos ushr 3
                val bitInByte = 7 - (bitPos and 7)
                value = (value shl 1) or ((data[byteIdx].toInt() ushr bitInByte) and 1)
                bitPos++
            }
            return value
        }

        fun readUe(): Int {
            var zeros = 0
            var foundOne = false
            while (bitPos < totalBits) {
                val bit = readBits(1)
                if (bit < 0) return -1
                if (bit == 1) {
                    foundOne = true
                    break
                }
                zeros++
                if (zeros > 30) return -1
            }
            if (!foundOne) return -1
            if (zeros == 0) return 0
            val suffix = readBits(zeros)
            if (suffix < 0) return -1
            return ((1 shl zeros) - 1) + suffix
        }
    }

    private fun nalTypes(payload: ByteArray, hevc: Boolean, limit: Int): List<Int> {
        val types = ArrayList<Int>(limit)
        var i = 0
        while (i + 3 < payload.size && types.size < limit) {
            val start = nextStartCode(payload, i) ?: break
            if (start >= payload.size || (hevc && start + 1 >= payload.size)) break
            types += if (hevc) (payload[start].toInt() and 0x7E) shr 1 else payload[start].toInt() and 0x1F
            i = start + if (hevc) 2 else 1
        }
        return types
    }

    private fun countNals(payload: ByteArray, hevc: Boolean): Int {
        var count = 0
        var i = 0
        while (i + 3 < payload.size) {
            val start = nextStartCode(payload, i) ?: break
            if (start >= payload.size || (hevc && start + 1 >= payload.size)) break
            count++
            i = start + if (hevc) 2 else 1
        }
        return count
    }

    /** Byte offset of the NAL header after the start code at or after [from], or null. */
    private fun nextStartCode(payload: ByteArray, from: Int): Int? {
        var i = from
        while (i + 3 < payload.size) {
            if (payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() && payload[i + 2] == 1.toByte()) {
                return i + 3
            }
            if (payload[i] == 0.toByte() && payload[i + 1] == 0.toByte() &&
                payload[i + 2] == 0.toByte() && payload[i + 3] == 1.toByte()
            ) {
                return i + 4
            }
            i++
        }
        return null
    }

    /** HEVC `nal_unit_type` names for the types this camera sends. */
    private fun hevcName(type: Int): String = when (type) {
        0, 1 -> "TRAIL($type)"
        2, 3 -> "TSA($type)"
        4, 5 -> "STSA($type)"
        16, 17, 18 -> "BLA($type)"
        19, 20 -> "IDR($type)"
        21 -> "CRA(21)"
        32 -> "VPS(32)"
        33 -> "SPS(33)"
        34 -> "PPS(34)"
        39 -> "SEI(39)"
        else -> "NAL($type)"
    }
}
