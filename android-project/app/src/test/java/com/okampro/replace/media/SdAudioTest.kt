package com.okampro.replace.media

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The replay stream's audio must be recognised and kept out of the video track.
 *
 * Measured 2026-09-19 by reading channel 4 record by record
 * (`research/private/sd_audio_dump.py`): a replay of `20260919072244_010.mp4` is
 * 84 records, 26 of them audio. The payloads are raw AAC — wrapping one in a
 * synthetic ADTS header and decoding it with ffmpeg gives `aac, 8000 Hz, mono`
 * with no errors — and the first of the 26 is the track header, not a frame.
 */
class SdAudioTest {

    // --- recognising audio ------------------------------------------------------

    @Test
    fun `the record header class byte tells audio from video`() {
        // 55 aa 15 a8 | 09 04 00 00 …  audio
        val audio = replayFrame(type = 0x0000_0409, payload = ByteArray(200) { 0x5A })
        // 55 aa 15 a8 | 10 04 00 00 …  video
        val video = replayFrame(type = 0x0000_0410, payload = byteArrayOf(0, 0, 0, 1, 0x26, 0x01))

        assertTrue("0x09 is the camera's own audio class byte", audio.isAudio)
        assertFalse("0x10 is video", video.isAudio)
        assertFalse("audio is not video", audio.isVideo)
        assertTrue(video.isVideo)
    }

    @Test
    fun `the class byte is read from the low byte of the record index`() {
        // Later records carry a counter above the class byte: 09 04 80 00 …,
        // 09 04 00 01 … — the class is the low byte, not the whole field.
        assertTrue(replayFrame(type = 0x0080_0409, payload = ByteArray(64)).isAudio)
        assertTrue(replayFrame(type = 0x0100_0409, payload = ByteArray(64)).isAudio)
        assertFalse(replayFrame(type = 0x0080_0410, payload = ByteArray(64)).isAudio)
    }

    @Test
    fun `audio on the live channel is classified by its own rule`() {
        // The live channel's 0x09 audio packets keep their existing handling;
        // this change is about the replay channel only.
        val live = VideoFrame(0x09, ByteArray(64), ByteArray(32), VideoFrame.CHANNEL_LIVE)

        assertFalse("isAudio is a replay-channel question", live.isAudio)
        assertFalse("and 0x09 is not video there", live.isVideo)
    }

    // --- the track header -------------------------------------------------------

    @Test
    fun `the encoder-tagged first record is a header, not a frame`() {
        val header = "libfaac 1.30".toByteArray(Charsets.US_ASCII)
        val payload = byteArrayOf(0xDE.toByte(), 0x04, 0x00, 0x00) + header + ByteArray(200) { 0x11 }

        assertTrue(SdAudio.isHeaderFrame(payload))
    }

    @Test
    fun `an AAC frame is not mistaken for a header`() {
        // The real second record: 01 1a 9d b6 b8 b3 45 8c 16 2a 58 d9 …
        val frame = byteArrayOf(
            0x01, 0x1A, 0x9D.toByte(), 0xB6.toByte(), 0xB8.toByte(), 0xB3.toByte(),
            0x45, 0x8C.toByte(), 0x16, 0x2A, 0x58, 0xD9.toByte(), 0xA3.toByte(),
        )

        assertFalse(SdAudio.isHeaderFrame(frame))
    }

    @Test
    fun `a short payload is never a header`() {
        assertFalse(SdAudio.isHeaderFrame(ByteArray(10) { 0x41 }))
    }

    // --- the format constants ---------------------------------------------------

    @Test
    fun `the frame length matches the measured cadence`() {
        // 26 audio frames covered the clip; 1024 samples at 8 kHz is 128 ms,
        // which is the only whole-frame reading that fits.
        assertEquals(128_000L, SdAudio.FRAME_US)
        assertEquals(8_000, SdAudio.SAMPLE_RATE)
        assertEquals(1_024, SdAudio.FRAME_SAMPLES)
    }

    @Test
    fun `the AudioSpecificConfig encodes AAC-LC 8 kHz mono`() {
        // 00010 (LC) 1011 (8 kHz) 0001 (mono) 000 (GASpecificConfig)
        assertEquals(2, SdAudio.ASC.size)
        val bits = ((SdAudio.ASC[0].toInt() and 0xFF) shl 8) or (SdAudio.ASC[1].toInt() and 0xFF)
        assertEquals("audioObjectType = AAC-LC", 2, (bits shr 11) and 0x1F)
        assertEquals("samplingFrequencyIndex = 8000 Hz", 11, (bits shr 7) and 0x0F)
        assertEquals("channelConfiguration = mono", 1, (bits shr 3) and 0x0F)
    }

    // --- helpers ----------------------------------------------------------------

    private fun replayFrame(type: Int, payload: ByteArray) = VideoFrame(
        type = type,
        payload = payload,
        header = ByteArray(32),
        channel = VideoFrame.CHANNEL_SD_REPLAY,
    )
}
