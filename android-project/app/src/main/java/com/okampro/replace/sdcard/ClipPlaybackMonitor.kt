package com.okampro.replace.sdcard

/**
 * Decides when a playing SD clip is over.
 *
 * Why this exists
 * ---------------
 * A replay has no length in the stream itself: the camera sends records until
 * it stops, and nothing in the last record says "that was the end". The
 * downloader already knows the answer -- [SdClipDownloader] stops its burst loop
 * on `client.consumeEndOfStream()`, which the reader sets when a record's
 * declared payload never finishes arriving and the channel then goes idle
 * (`P2PClient` -> [com.okampro.replace.media.VideoFrameAssembler.truncatedTailDetected]).
 *
 * The playback screen had no equivalent, so a clip that ended simply left the
 * last frame (or an empty surface) on screen with no state change and no
 * message -- indistinguishable from a hang.
 *
 * The rule, in one place
 * ----------------------
 * A signal of end-of-stream always wins, even if the budget has already
 * expired: "the camera told us it is done" is a fact, and "we waited long
 * enough" is a guess. Only when no signal arrives does the budget end the wait,
 * and it says so with a different outcome, because those two states need
 * different words on screen.
 *
 * Pure Kotlin, no Android types, so `:app:testDebugUnitTest` covers it.
 */
enum class ClipPlaybackOutcome {
    /** The clip is still coming; keep polling. */
    KEEP_WAITING,

    /** The camera's stream ended: the normal, expected end of a clip. */
    FINISHED_END_OF_FILE,

    /** Nothing ended the stream within the budget; stop waiting and say so. */
    FINISHED_TIMEOUT,
}

class ClipPlaybackMonitor(
    private val startedAtMs: Long,
    private val budgetMs: Long,
) {

    companion object {
        /** How often the playback path polls. Cheap: one flag read. */
        const val POLL_MS = 250L

        /**
         * Floor for the wait.
         *
         * Chosen for the smallest clip on this card: a 66 KB `_010` event clip is
         * about four seconds of video, and even that costs a connection setup
         * plus the camera's listing warm-up.
         */
        const val MIN_BUDGET_MS = 30_000L

        /**
         * Wall clock per second of clip.
         *
         * The replay is not realtime: measured at roughly one second of video
         * per three seconds of streaming (docs/P2P_SD_PLAYBACK.md 4). Four is
         * that measurement with margin, so a clip that has genuinely stalled is
         * not still being waited on.
         */
        const val STREAM_MS_PER_CLIP_SECOND = 4_000L

        /**
         * How long to wait for a clip of [durationSec] to finish streaming.
         *
         * A duration of zero means the camera's index did not say, so the floor
         * is used rather than a guess extrapolated from nothing.
         */
        fun budgetMsFor(durationSec: Int): Long =
            if (durationSec <= 0) {
                MIN_BUDGET_MS
            } else {
                maxOf(MIN_BUDGET_MS, durationSec.toLong() * STREAM_MS_PER_CLIP_SECOND)
            }
    }

    /**
     * One poll.
     *
     * [endOfStream] is the reader's end-of-file signal; [nowMs] is the caller's
     * clock, passed in so the decision is deterministic under test.
     */
    fun onPoll(endOfStream: Boolean, nowMs: Long): ClipPlaybackOutcome = when {
        endOfStream -> ClipPlaybackOutcome.FINISHED_END_OF_FILE
        nowMs - startedAtMs >= budgetMs -> ClipPlaybackOutcome.FINISHED_TIMEOUT
        else -> ClipPlaybackOutcome.KEEP_WAITING
    }
}
