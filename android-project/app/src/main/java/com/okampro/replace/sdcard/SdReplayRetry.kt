package com.okampro.replace.sdcard

/**
 * Decides when to ask the camera for the same replay again.
 *
 * Why this exists
 * ---------------
 * An empty replay is a normal answer from this camera, not an error. Measured
 * against the real device on 2026-09-19 (5 attempts driven through the app's
 * own replay path, `android-project/measure-sd-replay.sh`):
 *
 * | attempt | channel-4 bytes | first frame |
 * | --- | --- | --- |
 * | 1 | 0 | never |
 * | 2 | 411,710 | 1.2 s |
 *
 * — the same file, the same session, minutes apart, and the camera answered
 * `result= 0;` both times. docs/P2P_SD_PLAYBACK.md §6.2 has said "roughly one
 * attempt in three … treat an empty replay as retryable" since the protocol was
 * verified, but only the *Python* client acted on it: the app asked once, then
 * showed a black surface and, after its 30 s budget, "已停止等待（相機未回報結束）".
 * To a user that is indistinguishable from a recording that cannot be viewed —
 * which is exactly how it was reported.
 *
 * The rule
 * --------
 * No media at all within [SILENT_WINDOW_MS] of the request means the request
 * was not served, so it is re-sent, up to [MAX_ATTEMPTS] requests in total.
 * Once any record has arrived the replay is running and is never re-sent: the
 * camera replays from the segment head, so a needless re-send would restart the
 * clip under the user.
 *
 * The window is generous on purpose. On the successful attempt above the first
 * record was on channel 4 within 1.2 s, and the listing CGI answers in under a
 * second when the session is warm; the only slow path is the cold-session
 * warm-up, which is the *listing's* problem, not the replay's.
 *
 * Pure Kotlin, no Android types, so `:app:testDebugUnitTest` covers it.
 */
object SdReplayRetry {

    /**
     * How many times one clip may be asked for, in total: the request the user
     * asked for, plus one retry after the camera's recovery window.
     *
     * Small on purpose. Each retry costs the user [RECOVERY_MS] of waiting, and
     * this camera punishes hammering: after a run of replay attempts it stopped
     * acknowledging channel-0 writes entirely (`writeCgi failed`), which is
     * worse than not retrying at all.
     */
    const val MAX_ATTEMPTS = 2

    /**
     * How long a replay request may produce nothing before it is considered
     * unserved.
     *
     * Chosen from the measured 1.2 s to first record with a wide margin, so a
     * merely slow start is never mistaken for an empty one: re-sending a replay
     * that was about to start would restart the clip from the beginning.
     */
    const val SILENT_WINDOW_MS = 8_000L

    /**
     * How long to leave the camera alone before asking again.
     *
     * docs/P2P_SD_PLAYBACK.md §4.2: "Immediately after a replay the camera stops
     * acknowledging channel-0 writes … Measured recovery to a working
     * reconnect: ~51 s." Measured again on 2026-09-19 through the app: a replay
     * 30 s after another returned nothing, and one four minutes later could not
     * even be acknowledged. The recovery is not reset by reconnecting — a fresh
     * session 1 s after a replay returned nothing as well — so the retry has to
     * wait rather than reconnect sooner.
     */
    const val RECOVERY_MS = 45_000L

    enum class Decision {
        /** Nothing to do yet. */
        WAIT,

        /** Ask again: the request was not served. */
        RESEND,

        /** Stop asking; the camera is not serving this clip right now. */
        GIVE_UP,
    }

    /**
     * One poll.
     *
     * @param mediaSeen true once any record has arrived on the replay channel.
     * @param attemptsMade replay requests already sent for this clip (>= 1).
     * @param sinceLastAttemptMs time since the most recent request was sent.
     */
    fun decide(mediaSeen: Boolean, attemptsMade: Int, sinceLastAttemptMs: Long): Decision = when {
        // Media arrived: the replay is running, so a re-send would only restart it.
        mediaSeen -> Decision.WAIT
        // Out of attempts: the silent window is enough to call this one empty.
        // Waiting the recovery again would only delay telling the user.
        attemptsMade >= MAX_ATTEMPTS && sinceLastAttemptMs >= SILENT_WINDOW_MS -> Decision.GIVE_UP
        // The camera does not acknowledge anything for about a minute after a
        // replay (§4.2), so the next attempt is a wait, not a quick re-send.
        sinceLastAttemptMs < RECOVERY_MS -> Decision.WAIT
        else -> Decision.RESEND
    }

    /**
     * How long the screen must keep waiting for a clip that has produced nothing
     * yet: the recovery before the retry, that retry's own silent window, and a
     * little margin.
     *
     * [ClipPlaybackMonitor.MIN_BUDGET_MS] (30 s) is shorter than this, and with
     * the plain budget the monitor ended the wait at 30 s — before the retry was
     * due — so the retry could never run on a short clip. Measured 2026-09-19:
     * the log read "playback ended: 沒有收到畫面 · 已停止等待" with no retry line
     * at all.
     */
    val WAITING_BUDGET_MS = RECOVERY_MS + SILENT_WINDOW_MS + 5_000

    /**
     * Seconds until a retry is due, for the message on screen — the wait is long
     * enough that saying nothing looks like a hang. 0 when no retry is coming.
     */
    fun secondsUntilRetry(attemptsMade: Int, sinceLastAttemptMs: Long): Int =
        if (attemptsMade >= MAX_ATTEMPTS) {
            0
        } else {
            ((RECOVERY_MS - sinceLastAttemptMs).coerceAtLeast(0) / 1000).toInt()
        }
}
