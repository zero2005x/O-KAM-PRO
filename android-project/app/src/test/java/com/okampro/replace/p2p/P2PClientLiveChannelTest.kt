package com.okampro.replace.p2p

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Which channel the reader is on, and what happens to a replay the app walked
 * away from.
 *
 * These are the two ways the live path can be broken by the SD-replay work: a
 * reader left on channel 4 (where live records never arrive) and a camera left
 * holding its file-playback context (where it ignores the live request
 * altogether). `P2PClient` needs no camera for either: with no session handle,
 * every command send is a no-op that returns false, while the channel and
 * replay-context bookkeeping is exercised for real.
 */
class P2PClientLiveChannelTest {

    @Test
    fun `a fresh client reads the live channel`() {
        val client = P2PClient()
        assertEquals(P2PClient.CHANNEL_VIDEO, client.readChannel)
        assertEquals(1, P2PClient.liveChannel())
        assertFalse(client.replayContextMaybeOpen)
        assertFalse("no session yet", client.isReaderRunning)
    }

    @Test
    fun `live entry re-selects channel one after a replay`() {
        val client = P2PClient()
        client.prepareTimelineDownloadChannel()
        assertEquals(
            "an SD replay must move the reader to channel 4",
            P2PClient.CHANNEL_SD_REPLAY,
            client.readChannel,
        )
        assertTrue("the camera may now be holding a replay context", client.replayContextMaybeOpen)

        // Returning to the live view must put the reader back on channel 1 ...
        client.prepareLiveMediaChannel()
        assertEquals(P2PClient.CHANNEL_VIDEO, client.readChannel)

        // ... and entering the live stream must release the replay context before
        // the start command, or the camera ignores the start.
        val started = client.startStream(2)
        assertFalse("no session handle, so nothing can be acknowledged", started)
        assertEquals(P2PClient.CHANNEL_VIDEO, client.readChannel)
        assertFalse(
            "the replay release must have been attempted and the bookkeeping cleared",
            client.replayContextMaybeOpen,
        )
    }

    @Test
    fun `the replay release is a no-op when no replay was opened`() {
        val client = P2PClient()
        // Nothing was replayed on this session, so there is nothing to release:
        // this must not cost a channel-0 round trip on every live view entry.
        assertTrue(client.releaseReplayContextIfHeld("test"))
        assertFalse(client.replayContextMaybeOpen)
    }

    @Test
    fun `stopping a replay clears the held-context flag`() {
        val client = P2PClient()
        client.prepareTimelineDownloadChannel()
        assertTrue(client.replayContextMaybeOpen)
        client.markReplayContextClosed()
        assertFalse(client.replayContextMaybeOpen)
        assertTrue(client.releaseReplayContextIfHeld("test"))
    }

    @Test
    fun `failure state names the channel and the last command`() {
        val client = P2PClient()
        client.prepareTimelineDownloadChannel()
        client.prepareLiveMediaChannel()
        client.startStream(1)

        val state = client.describeState()
        // A bare failure is unusable; the report has to carry the channel, the
        // reader state, what was last requested and whether it was acknowledged.
        assertTrue("channel missing from: $state", state.contains("readChannel=1"))
        assertTrue("reader state missing from: $state", state.contains("reader="))
        assertTrue("replay-context state missing from: $state", state.contains("replayContextHeld="))
        assertTrue("last CGI missing from: $state", state.contains("substream=1"))
        assertTrue("ack state missing from: $state", state.contains("NO ACK"))
    }
}
