package com.okampro.replace.sdcard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The playback screen must end a clip when the camera says it is over, and must
 * say which of the two endings happened.
 *
 * All of this is driven without a camera: the monitor takes the end-of-stream
 * flag and the clock as parameters, which is exactly the state the reader sets
 * from [com.okampro.replace.media.VideoFrameAssembler.truncatedTailDetected].
 */
class ClipPlaybackMonitorTest {

    private val t0 = 1_000_000L

    @Test
    fun `waits while the clip is still streaming`() {
        val monitor = ClipPlaybackMonitor(t0, budgetMs = 30_000)
        assertEquals(ClipPlaybackOutcome.KEEP_WAITING, monitor.onPoll(endOfStream = false, nowMs = t0))
        assertEquals(
            ClipPlaybackOutcome.KEEP_WAITING,
            monitor.onPoll(endOfStream = false, nowMs = t0 + 29_999),
        )
    }

    @Test
    fun `the end-of-stream signal finishes playback immediately`() {
        val monitor = ClipPlaybackMonitor(t0, budgetMs = 30_000)
        // One poll after the reader flags the truncated tail: no waiting for a
        // timeout, no fixed sleep.
        assertEquals(
            ClipPlaybackOutcome.FINISHED_END_OF_FILE,
            monitor.onPoll(endOfStream = true, nowMs = t0 + ClipPlaybackMonitor.POLL_MS),
        )
    }

    @Test
    fun `the camera's word beats the budget`() {
        // Both conditions hold at once. "The camera said it is done" is a fact;
        // "we waited long enough" is a guess, so the fact must win -- otherwise
        // a perfectly normal ending is reported as a stall.
        val monitor = ClipPlaybackMonitor(t0, budgetMs = 30_000)
        assertEquals(
            ClipPlaybackOutcome.FINISHED_END_OF_FILE,
            monitor.onPoll(endOfStream = true, nowMs = t0 + 999_999),
        )
    }

    @Test
    fun `waiting past the budget is reported as a timeout, not as an ending`() {
        val monitor = ClipPlaybackMonitor(t0, budgetMs = 30_000)
        assertEquals(
            ClipPlaybackOutcome.FINISHED_TIMEOUT,
            monitor.onPoll(endOfStream = false, nowMs = t0 + 30_000),
        )
    }

    // --- budget --------------------------------------------------------------

    @Test
    fun `an unknown duration gets the floor, not a guess`() {
        assertEquals(ClipPlaybackMonitor.MIN_BUDGET_MS, ClipPlaybackMonitor.budgetMsFor(0))
        assertEquals(ClipPlaybackMonitor.MIN_BUDGET_MS, ClipPlaybackMonitor.budgetMsFor(-1))
    }

    @Test
    fun `a short event clip is covered by the floor`() {
        // The _010 clips on the card are 4-15 s, which at the measured streaming
        // rate still fits inside the floor.
        assertEquals(ClipPlaybackMonitor.MIN_BUDGET_MS, ClipPlaybackMonitor.budgetMsFor(4))
        assertEquals(ClipPlaybackMonitor.MIN_BUDGET_MS, ClipPlaybackMonitor.budgetMsFor(7))
    }

    @Test
    fun `a long segment scales with the measured streaming rate`() {
        // A 5-minute _100 segment is not realtime: it needs minutes of wall
        // clock, so the floor alone would cut it off.
        val budget = ClipPlaybackMonitor.budgetMsFor(300)
        assertEquals(300L * ClipPlaybackMonitor.STREAM_MS_PER_CLIP_SECOND, budget)
        assertTrue("budget must exceed the floor for a long clip", budget > ClipPlaybackMonitor.MIN_BUDGET_MS)
    }

    @Test
    fun `the poll interval is short enough to feel immediate`() {
        assertTrue(ClipPlaybackMonitor.POLL_MS <= 500)
    }
}
