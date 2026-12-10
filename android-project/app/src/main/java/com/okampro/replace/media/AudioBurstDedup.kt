package com.okampro.replace.media

/**
 * Drops the audio frames a stepped replay hands over twice.
 *
 * Why this exists
 * ---------------
 * `offset` is accepted and ignored by this firmware
 * (docs/P2P_SD_PLAYBACK.md §4.1), so every step of the downloader's fallback
 * re-fetches the **same head** of the clip. The video path already suppresses
 * the repeats; the audio did not, and measured 2026-09-20 a 5.6 s clip came out
 * with **45.6 s of audio** — 356 frames where the clip has 44 — because each of
 * the seven steps appended the same audio again.
 *
 * Compared by position, not by content
 * ------------------------------------
 * A repeat burst produces the same frames in the same order, so an index-wise
 * match means "already written". Comparing *sets* of fingerprints would be
 * wrong: digital silence legitimately encodes to repeated identical AAC frames,
 * and dropping those would shorten a quiet recording. Position is what
 * distinguishes "the same moment fetched twice" from "the same sound twice".
 *
 * Pure Kotlin, no Android types, so `:app:testDebugUnitTest` covers it.
 */
class AudioBurstDedup {

    /** Fingerprints of the burst being read, in arrival order. */
    private val current = ArrayList<Long>()

    /** Fingerprints of the burst before it, for the position-wise comparison. */
    private val previous = ArrayList<Long>()

    /** Frames dropped so far, for the download report. */
    var dropped = 0L
        private set

    /**
     * Start a new burst: the burst just finished becomes the reference.
     *
     * Called from the same place the muxer is told about a seek boundary, so
     * the two agree on where one fetch ends and the next begins.
     */
    fun beginBurst() {
        previous.clear()
        previous.addAll(current)
        current.clear()
    }

    /**
     * True when this frame is a repeat of the previous burst's frame at the
     * same position, i.e. it has already been written and must be dropped.
     */
    fun isDuplicate(fingerprint: Long): Boolean {
        val position = current.size
        current.add(fingerprint)
        val repeat = position < previous.size && previous[position] == fingerprint
        if (repeat) dropped++
        return repeat
    }
}
