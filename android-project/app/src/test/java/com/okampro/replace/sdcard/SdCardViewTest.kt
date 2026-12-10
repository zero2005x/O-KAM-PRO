package com.okampro.replace.sdcard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The SD screen must show what the card holds, and must say which day it is
 * showing.
 *
 * On 2026-09-19 the camera advertised `RecordCount=10396` over `PageCount=52`
 * and 16 of those recordings were from that day (measured from the Pi with
 * `tools/okam-watch/lib/sdclip.py`'s listing). The screen opened on *today*
 * regardless, and when today held nothing it printed "未取得這天的錄影，請確認相
 * 機連線或選擇其他日期" — the connection blamed for a card that had answered
 * perfectly. These tests pin the selection rule that replaced it: the camera's
 * own listing decides which days exist, an empty requested day falls back to
 * the newest day that has recordings, and "the card is empty" stays distinct
 * from "the walk could not read the card".
 */
class SdCardViewTest {

    // --- the requested day is on the card ------------------------------------

    @Test
    fun `the requested day is listed when the card has it`() {
        val view = view(
            "20260919072244_010.mp4", "20260919130511_010.mp4", "20260908182641_100.mp4",
            requested = "20260919",
        )

        assertEquals("20260919", view.date)
        assertEquals(2, view.items.size)
        assertFalse(view.fellBack)
        assertFalse(view.cardIsEmpty)
        assertFalse(view.unreadable)
    }

    @Test
    fun `the day's recordings come out oldest first`() {
        val view = view(
            "20260919130511_010.mp4", "20260919072244_010.mp4", requested = "20260919",
        )

        assertEquals(listOf("20260919072244_010.mp4", "20260919130511_010.mp4"), view.items.map { it.name })
    }

    @Test
    fun `days present on the card are reported newest first`() {
        val view = view(
            "20260908182641_100.mp4", "20260919072244_010.mp4", "20260915080000_010.mp4",
            requested = "20260919",
        )

        assertEquals(listOf("20260919", "20260915", "20260908"), view.dates)
    }

    // --- the requested day is not on the card --------------------------------

    @Test
    fun `a day the card never recorded falls back to the newest day it did`() {
        // The regression: today is empty, the card is not. Showing an empty
        // list under today's date is what read as "the SD card cannot be
        // viewed", and it is the wrong answer -- the recordings exist.
        val view = view(
            "20260915123435_010.mp4", "20260908112628_100.mp4", requested = "20260919",
        )

        assertEquals("20260915", view.date)
        assertEquals(1, view.items.size)
        assertTrue("the caller must be able to name the day it is really showing", view.fellBack)
        assertFalse("the card is not empty; only the requested day is", view.cardIsEmpty)
    }

    @Test
    fun `falling back lands on the newest day, not the first one seen`() {
        val view = view(
            "20260908182641_100.mp4", "20260915123435_010.mp4", "20260912101010_010.mp4",
            requested = "20260919",
        )

        assertEquals("20260915", view.date)
    }

    @Test
    fun `no requested day shows the newest day with recordings`() {
        val view = view("20260915123435_010.mp4", "20260908112628_100.mp4", requested = null)

        assertEquals("20260915", view.date)
        assertFalse("nothing was requested, so nothing was overridden", view.fellBack)
    }

    // --- empty card vs unreadable card ---------------------------------------

    @Test
    fun `an answered but empty card is a fact, not a connection problem`() {
        val view = view(requested = "20260919", truncated = false)

        assertTrue(view.cardIsEmpty)
        assertFalse("an empty answer is still an answer", view.unreadable)
        assertNull(view.date)
        assertTrue(view.items.isEmpty())
        assertEquals(0, view.recordsOnCard)
    }

    @Test
    fun `a walk that read nothing is reported as unreadable`() {
        // No recordings *and* a walk that did not reach the advertised end:
        // this is the camera failing to answer, and the screen must ask for a
        // connection check rather than stating that the card is empty.
        val view = view(requested = "20260919", truncated = true)

        assertTrue(view.unreadable)
        assertFalse(view.cardIsEmpty)
    }

    @Test
    fun `a truncated walk still shows what it did read`() {
        val view = view(
            "20260919072244_010.mp4", requested = "20260919", truncated = true,
        )

        assertEquals(1, view.items.size)
        assertFalse(view.unreadable)
        assertTrue("the screen must be able to say the list may be incomplete", view.truncated)
    }

    // --- malformed input ------------------------------------------------------

    @Test
    fun `a name that is not a YYYYMMDD date does not become a day`() {
        // `SdMediaItem.date` is `name.take(8)`. A file the camera names some
        // other way must not add a bogus day to the picker's range.
        val odd = SdMediaItem(name = "notadate_100.mp4", date = "notadate", startTime = "00:00:00")
        val view = SdCardView.of(listOf(odd), requestedDate = null, truncated = false)

        assertTrue(view.dates.isEmpty())
        assertNull(view.date)
        assertEquals(1, view.recordsOnCard)
    }

    @Test
    fun `a malformed requested date is treated as no request`() {
        val view = SdCardView.of(
            listOf(item("20260919072244_010.mp4")),
            requestedDate = "19-09-2026",
            truncated = false,
        )

        assertEquals("20260919", view.date)
        assertFalse("an unusable request is not a fallback", view.fellBack)
    }

    // --- helpers --------------------------------------------------------------

    private fun item(name: String) = SdMediaItem(
        name = name,
        date = name.take(8),
        startTime = "${name.drop(8).take(2)}:${name.drop(10).take(2)}:${name.drop(12).take(2)}",
    )

    private fun view(vararg names: String, requested: String?, truncated: Boolean = false) =
        SdCardView.of(names.map(::item), requested, truncated)
}
