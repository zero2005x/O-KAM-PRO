package com.okampro.replace.media

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The channel decision that the live path and the SD replay path share.
 *
 * Only channel 4 carries the replay header (a record index where the live header
 * has a class byte, and header-only length-0 metadata packets). Everything else —
 * the live channel, the timeline channels and an unset channel — must keep the
 * live rules, because a live record parsed with the replay rules, or the reverse,
 * mis-frames the stream and every consumer downstream sees garbage.
 *
 * Runs on the JVM: [VideoFrameAssembler] logs through `android.util.Log`, which
 * the build configures to return defaults for unit tests.
 */
class VideoFrameAssemblerChannelTest {

    private fun header(type: Int, length: Int, recordIndex: Int = 0): ByteArray {
        val h = ByteArray(VideoFrameAssembler.FRAME_HEADER_BYTES)
        h[0] = 0x55; h[1] = 0xAA.toByte(); h[2] = 0x15; h[3] = 0xA8.toByte()
        if (recordIndex != 0) {
            h[4] = (recordIndex and 0xFF).toByte()
            h[5] = ((recordIndex shr 8) and 0xFF).toByte()
        } else {
            h[4] = type.toByte()
        }
        h[16] = (length and 0xFF).toByte()
        h[17] = ((length shr 8) and 0xFF).toByte()
        h[18] = ((length shr 16) and 0xFF).toByte()
        h[19] = ((length shr 24) and 0xFF).toByte()
        return h
    }

    private fun record(type: Int, payload: ByteArray, recordIndex: Int = 0): ByteArray =
        header(type, payload.size, recordIndex) + payload

    /** An HEVC VPS NAL, the shape the verified replay capture begins with. */
    private val hevcVps = byteArrayOf(0, 0, 0, 1, 0x40, 0x01, 0x0C, 0x01)
    private val hevcIdr = byteArrayOf(0, 0, 0, 1, 0x26, 0x01, 0xAF.toByte())
    private val avcIdr = byteArrayOf(0, 0, 0, 1, 0x65, 0x88.toByte(), 0x84.toByte())

    @Test
    fun `only channel four uses replay framing`() {
        assertTrue(VideoFrameAssembler.usesReplayFraming(VideoFrame.CHANNEL_SD_REPLAY))
        assertFalse(VideoFrameAssembler.usesReplayFraming(VideoFrame.CHANNEL_LIVE))
        assertFalse(VideoFrameAssembler.usesReplayFraming(2))
        assertFalse(VideoFrameAssembler.usesReplayFraming(3))
        // An assembler that has not been told the channel must never guess
        // "replay": it starts on CHANNEL_UNKNOWN and live media flows first.
        assertFalse(VideoFrameAssembler.usesReplayFraming(VideoFrame.CHANNEL_UNKNOWN))
    }

    @Test
    fun `live channel frames keep their class byte and stay video`() {
        val asm = VideoFrameAssembler()
        asm.setChannel(VideoFrame.CHANNEL_LIVE)
        asm.append(record(0x10, hevcIdr))

        val frame = asm.nextFrame()
        assertNotNull(frame)
        frame!!
        assertEquals(0x10, frame.type)
        assertEquals(VideoFrame.CHANNEL_LIVE, frame.channel)
        assertFalse(frame.isSdReplay)
        assertTrue(frame.isVideo)
        assertFalse(frame.isH264)
        assertTrue(frame.isKeyFrameType)
        assertArrayEquals(hevcIdr, frame.payload)
    }

    @Test
    fun `live channel is also framed correctly before any channel is set`() {
        val asm = VideoFrameAssembler()
        asm.append(record(0x01, hevcIdr))

        val frame = asm.nextFrame()
        assertNotNull(frame)
        frame!!
        assertEquals(VideoFrame.CHANNEL_UNKNOWN, frame.channel)
        // CHANNEL_UNKNOWN must classify exactly like a live channel.
        assertFalse(frame.isSdReplay)
        assertTrue(frame.isVideo)
        assertFalse(frame.isTimelineControl)
    }

    @Test
    fun `zero length is metadata only on the replay channel`() {
        val replay = VideoFrameAssembler()
        replay.setChannel(VideoFrame.CHANNEL_SD_REPLAY)
        replay.append(header(0x463, 0))            // header-only metadata packet
        replay.append(record(0x463, hevcVps, recordIndex = 7))
        val replayFrame = replay.nextFrame()
        assertNotNull("replay metadata packet must be skipped, not fatal", replayFrame)
        replayFrame!!
        assertTrue(replayFrame.isSdReplay)
        assertEquals(7L, replayFrame.recordIndex)
        assertArrayEquals(hevcVps, replayFrame.payload)
    }

    @Test
    fun `zero length on a live channel is a desync and never consumed as metadata`() {
        val live = VideoFrameAssembler()
        live.setChannel(VideoFrame.CHANNEL_LIVE)
        // A length-0 record followed by a good one: the good one must still be
        // found, which can only happen if the zero-length record was resynced
        // byte by byte rather than skipped as a 32-byte replay metadata packet.
        live.append(header(0x09, 0))
        live.append(record(0x10, hevcIdr))

        val frame = live.nextFrame()
        assertNotNull("live framing must resync past a zero-length record", frame)
        frame!!
        assertEquals(0x10, frame.type)
        assertArrayEquals(hevcIdr, frame.payload)
    }

    @Test
    fun `timeline control records are live-only`() {
        val live = VideoFrameAssembler()
        live.setChannel(VideoFrame.CHANNEL_LIVE)
        live.append(header(0x64, 0))
        val control = live.nextFrame()
        assertNotNull(control)
        assertTrue(control!!.isTimelineControl)
        assertTrue(control.isTimelineEnd)

        // The same low byte on the replay channel is a record index, and must not
        // end a transfer early.
        val replay = VideoFrameAssembler()
        replay.setChannel(VideoFrame.CHANNEL_SD_REPLAY)
        replay.append(record(0x00, hevcIdr, recordIndex = 0x64))
        val replayed = replay.nextFrame()
        assertNotNull(replayed)
        assertFalse(replayed!!.isTimelineControl)
        assertFalse(replayed.isTimelineEnd)
    }

    @Test
    fun `switching channel discards bytes framed by the previous channel`() {
        val asm = VideoFrameAssembler()
        asm.setChannel(VideoFrame.CHANNEL_SD_REPLAY)
        asm.append(header(0x463, 0) + record(0x463, hevcVps, recordIndex = 3))

        // Live view re-selects channel 1 while replay bytes are still buffered.
        asm.setChannel(VideoFrame.CHANNEL_LIVE)
        assertNull("pending replay bytes must be dropped on the channel switch", asm.nextFrame())

        asm.append(record(0x10, hevcIdr))
        val frame = asm.nextFrame()
        assertNotNull(frame)
        assertEquals(VideoFrame.CHANNEL_LIVE, frame!!.channel)
        assertEquals(0x10, frame.type)
    }

    @Test
    fun `replay payload decides the codec instead of the record index`() {
        val asm = VideoFrameAssembler()
        asm.setChannel(VideoFrame.CHANNEL_SD_REPLAY)
        asm.append(record(0x00, hevcVps, recordIndex = 0x11))
        val hevc = asm.nextFrame()
        assertNotNull(hevc)
        assertTrue(hevc!!.isVideo)
        assertFalse("a VPS Annex-B payload is HEVC, not AVC", hevc.isH264)

        val avc = VideoFrameAssembler()
        avc.setChannel(VideoFrame.CHANNEL_SD_REPLAY)
        avc.append(record(0x00, avcIdr, recordIndex = 0x11))
        val avcFrame = avc.nextFrame()
        assertNotNull(avcFrame)
        assertTrue(avcFrame!!.isH264)
        assertTrue(avcFrame.isKeyFrameType)
    }

    private fun assertArrayEquals(expected: ByteArray, actual: ByteArray) =
        assertTrue("payload mismatch", expected.contentEquals(actual))
}
