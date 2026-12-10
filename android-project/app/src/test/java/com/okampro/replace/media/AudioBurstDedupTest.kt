package com.okampro.replace.media

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * A stepped replay re-fetches the same head, and the audio must not be written
 * twice.
 *
 * `offset` is ignored by this firmware (docs/P2P_SD_PLAYBACK.md §4.1), so the
 * downloader's fallback fetches the clip's head over and over. Measured
 * 2026-09-20 on the phone: a 5.6 s clip produced an mp4 with 45.6 s of audio —
 * 356 frames where the clip has 44.
 */
class AudioBurstDedupTest {

    @Test
    fun `a burst re-fetched identically is dropped entirely`() {
        val dedup = AudioBurstDedup()
        val head = listOf(11L, 22L, 33L, 44L)

        head.forEach { assertFalse(dedup.isDuplicate(it)) }   // first fetch: written
        dedup.beginBurst()
        head.forEach { assertTrue("same position, same frame: already written", dedup.isDuplicate(it)) }

        assertEquals(4L, dedup.dropped)
    }

    @Test
    fun `the measured case, seven fetches of one clip's head`() {
        // 26 audio frames per fetch, 7 fetches: only the first should be kept.
        val dedup = AudioBurstDedup()
        val head = (1..26).map { it * 1_000L }
        var written = 0

        repeat(7) {
            if (it > 0) dedup.beginBurst()
            for (frame in head) if (!dedup.isDuplicate(frame)) written++
        }

        assertEquals("one clip's worth of audio, not seven", 26, written)
        assertEquals(6 * 26L, dedup.dropped)
    }

    @Test
    fun `new content at the same positions is kept`() {
        // A later step that genuinely starts elsewhere must not be dropped just
        // because it is the same length as the previous burst.
        val dedup = AudioBurstDedup()
        listOf(1L, 2L, 3L).forEach { dedup.isDuplicate(it) }
        dedup.beginBurst()

        assertFalse(dedup.isDuplicate(7L))
        assertFalse(dedup.isDuplicate(8L))
        assertFalse(dedup.isDuplicate(9L))
        assertEquals(0L, dedup.dropped)
    }

    @Test
    fun `identical frames inside one burst are kept`() {
        // Digital silence encodes to repeated identical AAC frames. Comparing by
        // content would drop them and shorten a quiet recording; comparing by
        // position keeps them.
        val dedup = AudioBurstDedup()

        assertFalse(dedup.isDuplicate(5L))
        assertFalse("the same sound twice is still two moments", dedup.isDuplicate(5L))
        assertFalse(dedup.isDuplicate(5L))
        assertEquals(0L, dedup.dropped)
    }

    @Test
    fun `a burst that continues past the previous one keeps only the new part`() {
        val dedup = AudioBurstDedup()
        listOf(1L, 2L, 3L).forEach { dedup.isDuplicate(it) }
        dedup.beginBurst()

        assertTrue(dedup.isDuplicate(1L))
        assertTrue(dedup.isDuplicate(2L))
        assertTrue(dedup.isDuplicate(3L))
        assertFalse("beyond the previous burst's end is new audio", dedup.isDuplicate(4L))
        assertEquals(3L, dedup.dropped)
    }

    @Test
    fun `a shorter repeat is dropped and the extra frames of the first burst stand`() {
        val dedup = AudioBurstDedup()
        listOf(1L, 2L, 3L, 4L, 5L).forEach { dedup.isDuplicate(it) }
        dedup.beginBurst()

        assertTrue(dedup.isDuplicate(1L))
        assertTrue(dedup.isDuplicate(2L))
        assertFalse("nothing to compare against, so it is kept", dedup.isDuplicate(99L))
        assertEquals(2L, dedup.dropped)
    }
}
