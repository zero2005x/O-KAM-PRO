package com.okampro.replace.sdcard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * An empty replay is this camera's normal answer and must be retried — but only
 * after the camera has recovered.
 *
 * Measured against the real device on 2026-09-19 through the app's own screen,
 * scored by the bytes that arrived on P2P channel 4:
 *
 * | replay | channel-4 bytes |
 * | --- | --- |
 * | a session's first replay | 410,710 / 411,710 / 561,523 (three sessions) |
 * | later replays on that session, and one 30 s after another | 0 |
 *
 * The camera acknowledges all of them (`result= 0;`) and then sends nothing.
 * docs/P2P_SD_PLAYBACK.md §4.2 measured ~51 s during which it acknowledges
 * nothing at all after a replay, and a fresh session does not reset that — a
 * reconnect 1 s after a replay returned nothing, and one four minutes later
 * could not even accept channel-0 writes. So the retry waits for the recovery
 * instead of re-sending immediately.
 */
class SdReplayRetryTest {

    @Test
    fun `silence right after the request is not a failure yet`() {
        assertEquals(
            SdReplayRetry.Decision.WAIT,
            SdReplayRetry.decide(mediaSeen = false, attemptsMade = 1, sinceLastAttemptMs = 1_000),
        )
    }

    @Test
    fun `the retry waits for the camera's recovery, not just the silent window`() {
        // The first version retried after SILENT_WINDOW_MS (8 s). Measured
        // against the camera, an attempt that soon after a replay returns
        // nothing, so the wait must be the recovery in §4.2.
        assertEquals(
            SdReplayRetry.Decision.WAIT,
            SdReplayRetry.decide(
                mediaSeen = false,
                attemptsMade = 1,
                sinceLastAttemptMs = SdReplayRetry.SILENT_WINDOW_MS,
            ),
        )
        assertEquals(
            SdReplayRetry.Decision.WAIT,
            SdReplayRetry.decide(
                mediaSeen = false,
                attemptsMade = 1,
                sinceLastAttemptMs = SdReplayRetry.RECOVERY_MS - 1,
            ),
        )
    }

    @Test
    fun `once the camera has had time to recover the request is re-sent`() {
        assertEquals(
            SdReplayRetry.Decision.RESEND,
            SdReplayRetry.decide(
                mediaSeen = false,
                attemptsMade = 1,
                sinceLastAttemptMs = SdReplayRetry.RECOVERY_MS,
            ),
        )
    }

    @Test
    fun `media stops the retries for good`() {
        // The camera replays from the segment head, so re-sending a replay that
        // is already running would restart the clip under the user.
        assertEquals(
            SdReplayRetry.Decision.WAIT,
            SdReplayRetry.decide(mediaSeen = true, attemptsMade = 1, sinceLastAttemptMs = 60_000),
        )
    }

    @Test
    fun `the last permitted attempt gives up instead of asking again`() {
        // Out of attempts, the silent window is enough: waiting the recovery
        // again would only delay telling the user there is nothing to show.
        assertEquals(
            SdReplayRetry.Decision.GIVE_UP,
            SdReplayRetry.decide(
                mediaSeen = false,
                attemptsMade = SdReplayRetry.MAX_ATTEMPTS,
                sinceLastAttemptMs = SdReplayRetry.SILENT_WINDOW_MS,
            ),
        )
    }

    @Test
    fun `the screen waits long enough for the retry to actually run`() {
        // The monitor's own floor is 30 s, which is shorter than the 45 s
        // recovery: with that budget the screen ended the wait at 30 s and the
        // retry never ran. Measured on the phone, the log read
        // "playback ended: 沒有收到畫面 · 已停止等待" and no retry line at all.
        assertTrue(
            "waiting budget ${SdReplayRetry.WAITING_BUDGET_MS}ms must outlast the retry",
            SdReplayRetry.WAITING_BUDGET_MS > SdReplayRetry.RECOVERY_MS + SdReplayRetry.SILENT_WINDOW_MS,
        )
        assertTrue(
            "and it must be longer than the monitor's own floor",
            SdReplayRetry.WAITING_BUDGET_MS > ClipPlaybackMonitor.MIN_BUDGET_MS,
        )
    }

    @Test
    fun `the countdown reaches zero exactly when the retry is due`() {
        // The screen shows this number for the whole wait; if it did not reach
        // zero the user would be told to wait while the app had already given up.
        assertEquals(45, SdReplayRetry.secondsUntilRetry(attemptsMade = 1, sinceLastAttemptMs = 0))
        assertEquals(1, SdReplayRetry.secondsUntilRetry(1, SdReplayRetry.RECOVERY_MS - 1_000))
        assertEquals(0, SdReplayRetry.secondsUntilRetry(1, SdReplayRetry.RECOVERY_MS))
        assertEquals(
            "no retry is coming once the attempts are spent",
            0,
            SdReplayRetry.secondsUntilRetry(SdReplayRetry.MAX_ATTEMPTS, 0),
        )
    }

    @Test
    fun `retrying is bounded so the camera is not hammered`() {
        // After a run of attempts this camera stopped acknowledging channel-0
        // writes entirely (writeCgi failed), which is worse than not retrying:
        // the live view cannot come back either. One retry, and no more.
        assertTrue("at most one retry", SdReplayRetry.MAX_ATTEMPTS <= 2)
        assertTrue("a retry is not free", SdReplayRetry.RECOVERY_MS >= 30_000)
    }

    @Test
    fun `the silent window is far longer than the measured time to first record`() {
        // 1.2 s measured on the successful attempts. A window close to that
        // would re-send replays that were about to start.
        assertTrue(
            "window ${SdReplayRetry.SILENT_WINDOW_MS}ms is too close to the measured 1.2s",
            SdReplayRetry.SILENT_WINDOW_MS >= 4_000,
        )
    }
}
