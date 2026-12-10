package com.okampro.replace.media

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The replay channel's codec sniff must not lose the clip's only key frame.
 *
 * Measured on the real camera, 2026-09-19, replaying `20260919083356_010.mp4`
 * through the app: 561,523 bytes arrived on channel 4, and the decoder was
 * created for **H.264** and then rebuilt for HEVC one frame later. The rebuild
 * drops the reference frames the first decoder held, and a one-second event clip
 * carries no second key frame, so nothing was ever rendered — the screen kept
 * the previous clip's last picture and looked like a hung player.
 *
 * The old rule read one byte of the payload: AVC when its low five bits were
 * 1, 5, 7 or 8 and its HEVC reading was not a parameter set or an IRAP. HEVC
 * type 4 (TSA_N, header byte 0x08) has the low five bits of an AVC PPS, and
 * HEVC type 1 (0x02) those of an AVC non-IDR slice, so both read as AVC on a
 * byte the compressed stream is free to produce.
 */
class ReplayCodecDetectionTest {

    // --- the regression -------------------------------------------------------

    @Test
    fun `a payload starting on an HEVC TSA_N is not read as AVC`() {
        // 0x08 = HEVC type 4 at layer 0; low five bits 01000 read as an AVC PPS
        // unless nal_ref_idc is checked, and HEVC keeps it zero here.
        val frame = replayFrame(nal(0x08, 0x01) + nal(0x02, 0x01))

        assertFalse("HEVC type 4 must not be mistaken for an AVC PPS", frame.isH264)
    }

    @Test
    fun `a payload starting on an HEVC TRAIL_R is not read as AVC`() {
        // 0x02 = HEVC type 1; low five bits 00010 read as an AVC non-IDR slice.
        val frame = replayFrame(nal(0x02, 0x01) + nal(0x06, 0x01))

        assertFalse("HEVC type 1 must not be mistaken for an AVC slice", frame.isH264)
    }

    @Test
    fun `a later parameter set settles a payload whose first byte reads as AVC`() {
        // The first NAL is a TSA_N (reads as AVC on its own); the VPS behind it
        // is the evidence that this is HEVC. Scanning only the first NAL threw
        // that away.
        val frame = replayFrame(
            nal(0x08, 0x01) + nal(0x40, 0x01) + nal(0x42, 0x01) + nal(0x26, 0x01),
        )

        assertFalse(frame.isH264)
        assertTrue("the IDR behind the TSA_N makes this a key frame", frame.isKeyFrameType)
    }

    @Test
    fun `a key frame behind a leading non-key NAL is still found`() {
        // The key-frame scan used to read the first NAL only, so one trailing
        // picture in front of the IDR hid it.
        val frame = replayFrame(nal(0x02, 0x01) + nal(0x26, 0x01))

        assertTrue(frame.isKeyFrameType)
    }

    // --- the documented shape still reads as HEVC ------------------------------

    @Test
    fun `the verified HEVC capture reads as HEVC`() {
        // `00 00 00 01 40 01 0c 01 …` — a VPS, from docs/P2P_SD_PLAYBACK.md §3.
        val frame = replayFrame(nal(0x40, 0x01, 0x0C, 0x01) + nal(0x42, 0x01) + nal(0x26, 0x01))

        assertFalse(frame.isH264)
        assertTrue(frame.isKeyFrameType)
    }
    // --- AVC still detected, on structural evidence ----------------------------

    @Test
    fun `an AVC stream is still detected from its SPS PPS and IDR`() {
        val frame = replayFrame(
            nal(0x67, 0x64, 0x00, 0x1F) + nal(0x68, 0xEB, 0xEC, 0xB2) + nal(0x65, 0x88, 0x84),
        )

        assertTrue("an AVC SPS/PPS/IDR is unambiguous", frame.isH264)
        assertTrue(frame.isKeyFrameType)
    }

    @Test
    fun `an AVC PPS alone is enough when no HEVC parameter set is present`() {
        // 0x68: nal_ref_idc = 3, type = 8. HEVC cannot produce this byte with
        // bits 5..6 set for a low-numbered type, so it is real AVC evidence.
        val frame = replayFrame(nal(0x68, 0xEB) + nal(0x41, 0x9A))

        assertTrue(frame.isH264)
    }

    // --- audio records are not video -------------------------------------------

    @Test
    fun `a replay record with no start code is audio, not a picture`() {
        // Measured 2026-09-19 on the replay of `20260919072244_010.mp4`: record 0
        // is 40822 B of VPS,SPS,PPS,IDR, record 1 is 232 B with no start code at
        // all, record 2 is 8354 B of TRAIL_R, record 3 is 362 B with none. The
        // audio records have a perfectly good 32-byte record header, so only the
        // payload can tell them apart — and feeding them to MediaCodec is what
        // corrupts the video decoder into a green picture.
        val audio = replayFrame(raw(0x21, 0x10, 0x04, 0x60, 0x8C, 0x1C))

        assertFalse("an audio record is not video", audio.isVideo)
    }

    @Test
    fun `a replay record with a start code is video`() {
        val video = replayFrame(nal(0x26, 0x01, 0xAF))

        assertTrue(video.isVideo)
    }

    @Test
    fun `a four-byte start code is recognised as video too`() {
        // The verified capture opens `00 00 00 01 40 01 0c 01` — four-byte form.
        val video = replayFrame(raw(0, 0, 0, 1, 0x40, 0x01, 0x0C, 0x01))

        assertTrue(video.isVideo)
    }

    @Test
    fun `an empty replay record is not video`() {
        assertFalse("a header-only record carries no picture", replayFrame(ByteArray(0)).isVideo)
    }

    // --- nothing to go on ------------------------------------------------------

    @Test
    fun `a payload with no start code stays HEVC`() {
        // This firmware sends HEVC on the replay channel; an unreadable payload
        // must not flip the decoder to AVC and cost the key frame.
        val frame = replayFrame(byteArrayOf(0x11, 0x22, 0x33, 0x44))

        assertFalse(frame.isH264)
    }

    @Test
    fun `an empty payload is not classified as anything but a non-video`() {
        val frame = replayFrame(ByteArray(0))

        assertFalse(frame.isH264)
        assertFalse("an empty replay record carries no picture", frame.isVideo)
    }

    // --- HEVC SPS dimension & codec-config extraction --------------------------

    @Test
    fun `parseHevcDimensions reads 2304x1296 from an HEVC SPS NAL`() {
        val sps = buildHevcSps(width = 2304, height = 1296)
        val payload = nal(0x40, 0x01, 0x0C, 0x01) + sps + nal(0x44, 0x01, 0xC1) + nal(0x26, 0x01, 0xAF)

        assertEquals(2304 to 1296, AnnexBFlags.parseHevcDimensions(payload))
    }

    @Test
    fun `parseHevcDimensions applies HEVC conformance window crop`() {
        // 1920x1088 coded with 4-unit bottom crop (4:2:0 subHeightC=2 -> 8 px) = 1920x1080.
        val sps = buildHevcSps(width = 1920, height = 1088, cropBottom = 4)
        assertEquals(1920 to 1080, AnnexBFlags.parseHevcDimensions(sps))
    }

    @Test
    fun `parseHevcDimensions returns null for truncated or non-SPS payloads`() {
        assertNull(AnnexBFlags.parseHevcDimensions(nal(0x26, 0x01, 0xAF)))
        assertNull(AnnexBFlags.parseHevcDimensions(nal(0x42, 0x01, 0x01)))
    }

    @Test
    fun `extractCodecConfig collects HEVC VPS SPS PPS and excludes IDR`() {
        val vps = nal(0x40, 0x01, 0x0C, 0x01)
        val sps = nal(0x42, 0x01, 0x01, 0x02)
        val pps = nal(0x44, 0x01, 0xC1, 0x73)
        val idr = nal(0x26, 0x01, 0xAF, 0x00)
        val csd = AnnexBFlags.extractCodecConfig(vps + sps + pps + idr, hevc = true)

        assertNotNull(csd)
        assertArrayEquals(vps + sps + pps, csd!!.first)
        assertNull(csd.second)
    }

    @Test
    fun `extractCodecConfig splits AVC SPS into csd-0 and PPS into csd-1`() {
        val sps = nal(0x67, 0x64, 0x00, 0x1F)
        val pps = nal(0x68, 0xEB, 0xEC, 0xB2)
        val idr = nal(0x65, 0x88, 0x84)
        val csd = AnnexBFlags.extractCodecConfig(sps + pps + idr, hevc = false)

        assertNotNull(csd)
        assertArrayEquals(sps, csd!!.first)
        assertArrayEquals(pps, csd.second)
    }

    // --- helpers ---------------------------------------------------------------

    /** Build a minimal ITU-T H.265 SPS NAL (type 33) with emulation-prevention bytes. */
    private fun buildHevcSps(
        width: Int,
        height: Int,
        cropLeft: Int = 0,
        cropRight: Int = 0,
        cropTop: Int = 0,
        cropBottom: Int = 0,
    ): ByteArray {
        val bits = StringBuilder()
        fun addBits(v: Int, n: Int) {
            for (i in (n - 1) downTo 0) bits.append(if (((v ushr i) and 1) != 0) '1' else '0')
        }
        fun addUe(v: Int) {
            val codeNum = v + 1
            val len = 32 - Integer.numberOfLeadingZeros(codeNum)
            repeat(len - 1) { bits.append('0') }
            addBits(codeNum, len)
        }
        addBits(0, 4) // sps_video_parameter_set_id
        addBits(0, 3) // sps_max_sub_layers_minus1
        addBits(1, 1) // sps_temporal_id_nesting_flag
        // profile_tier_level(1, 0): 12 bytes (96 bits), intentionally includes 0x00 0x00 to exercise EPB
        addBits(1, 8) // profile_idc = 1 (Main)
        repeat(10) { addBits(0, 8) }
        addBits(120, 8) // level_idc = 4.0
        addUe(0) // sps_seq_parameter_set_id
        addUe(1) // chroma_format_idc = 1 (4:2:0)
        addUe(width)
        addUe(height)
        val hasCrop = cropLeft != 0 || cropRight != 0 || cropTop != 0 || cropBottom != 0
        addBits(if (hasCrop) 1 else 0, 1)
        if (hasCrop) {
            addUe(cropLeft)
            addUe(cropRight)
            addUe(cropTop)
            addUe(cropBottom)
        }
        // RBSP trailing stop bit + zero padding
        bits.append('1')
        while (bits.length % 8 != 0) bits.append('0')
        val rbsp = ByteArray(bits.length / 8) { idx ->
            bits.substring(idx * 8, idx * 8 + 8).toInt(2).toByte()
        }
        // Insert emulation-prevention 0x03 bytes before returning Annex-B NAL
        val nalBody = java.io.ByteArrayOutputStream()
        nalBody.write(byteArrayOf(0, 0, 0, 1, 0x42, 0x01))
        var zeros = 0
        for (b in rbsp) {
            val v = b.toInt() and 0xFF
            if (zeros >= 2 && v <= 0x03) {
                nalBody.write(0x03)
                zeros = 0
            }
            nalBody.write(v)
            zeros = if (v == 0) zeros + 1 else 0
        }
        return nalBody.toByteArray()
    }

    /** One Annex-B NAL: start code, then [bytes] as given (header byte first). */
    private fun nal(vararg bytes: Int): ByteArray = raw(0, 0, 0, 1, *bytes)

    /** Raw payload bytes, written as hex for readability. */
    private fun raw(vararg bytes: Int): ByteArray = ByteArray(bytes.size) { bytes[it].toByte() }

    private fun replayFrame(payload: ByteArray) = VideoFrame(
        type = 0x410,
        payload = payload,
        header = ByteArray(32),
        channel = VideoFrame.CHANNEL_SD_REPLAY,
    )
}
