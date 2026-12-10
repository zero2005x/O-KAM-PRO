package com.okampro.replace.sdcard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The listing walk must cover the whole card, and must say so when it does not.
 *
 * On 2026-09-15 this card advertised `RecordCount=10312` over `PageCount=52` at
 * `PageSize=200` (docs/P2P_SD_PLAYBACK.md §6). `queryAllPaged()` looped
 * `for (idx in 0..50)`, so page 51 — 112 recordings, the oldest on the card,
 * starting `20260803214419_100.mp4` — was never requested. No error, no log
 * line, and a list that looked complete.
 *
 * The decision that fixes it is pure logic and is tested here without a camera:
 * the page count is parsed from the response and the walk is bounded by
 * [SdPaging.MAX_LISTING_PAGES].
 */
class SdPagingTest {

    // --- the regression -------------------------------------------------------

    @Test
    fun `the card measured on 2026-09-15 is walked to its last page`() {
        val plan = SdPaging.planFor(responseCounters(REAL_RESPONSE), requestedPageSize = 200)

        assertEquals(SdPaging.Plan.Rule.ADVERTISED, plan.rule)
        assertEquals(52, plan.advertisedPages)
        assertEquals(10_312, plan.advertisedRecords)
        assertEquals("every advertised page must be requested", 52, plan.pages)
        // The old loop asked for 0..50 and stopped one page short of the end:
        // the last page it reached was 50, and page 51 held the oldest 112 files.
        assertEquals("page 51 must be reachable", 51, plan.pages - 1)
        assertFalse(plan.capped)
    }

    @Test
    fun `the bound stays clear of a card several times this size`() {
        // The bound guards against a malformed or hostile PageCount; it must not
        // become the next silent truncation point. Three times today's card is
        // 156 pages, and a card twice today's size must not be capped.
        assertTrue(
            "MAX_LISTING_PAGES=${SdPaging.MAX_LISTING_PAGES} leaves too little headroom over 52 pages",
            SdPaging.MAX_LISTING_PAGES >= 3 * 52,
        )
        val doubled = SdPaging.planFor(counters(pageCount = 104), requestedPageSize = 200)
        assertEquals(104, doubled.pages)
        assertFalse(doubled.capped)
    }

    // --- PageCount missing, zero, or absurd ----------------------------------

    @Test
    fun `a missing PageCount falls back to RecordCount over PageSize`() {
        // Same card, response without the PageCount line.
        val plan = SdPaging.planFor(counters(recordCount = 10_312, pageSize = 200), 200)

        assertEquals(SdPaging.Plan.Rule.DERIVED, plan.rule)
        assertEquals("ceil(10312 / 200) = 52", 52, plan.pages)
        assertNull(plan.advertisedPages)
        assertFalse(plan.capped)
    }

    @Test
    fun `PageSize falls back to what the caller asked for`() {
        // If the response does not echo PageSize back, the size this caller used
        // is the only truthful value to divide by.
        assertEquals(52, SdPaging.planFor(counters(recordCount = 10_312), 200).pages)
        assertEquals(104, SdPaging.planFor(counters(recordCount = 10_312), 100).pages)
    }

    @Test
    fun `a zero PageCount is not read as a card with no pages`() {
        // `RecordCount=10312` with `PageCount=0` is a malformed response, not an
        // empty card. Reading zero pages would be the old silent truncation in a
        // new place: it would produce an empty list and no error.
        val plan = SdPaging.planFor(counters(pageCount = 0, recordCount = 10_312, pageSize = 200), 200)

        assertEquals(SdPaging.Plan.Rule.DERIVED, plan.rule)
        assertEquals(52, plan.pages)
        assertNull("zero is not a page count; it must not be reported as one", plan.advertisedPages)
    }

    @Test
    fun `a PageCount that is not a number is treated as missing`() {
        // The counter parser drops non-digits, so the key parses to null and the
        // RecordCount fallback decides — never "one page".
        val map = mapOf("RecordCount" to "10312", "PageCount" to "many")
        val plan = SdPaging.planFor(SdListingCounters.parse(map), 200)

        assertEquals(SdPaging.Plan.Rule.DERIVED, plan.rule)
        assertEquals(52, plan.pages)
    }

    @Test
    fun `an absurd PageCount is capped, reported, and not followed`() {
        val plan = SdPaging.planFor(counters(pageCount = 1_000_000), 200)

        assertEquals(SdPaging.MAX_LISTING_PAGES, plan.pages)
        assertEquals("what the camera claimed is kept for the warning", 1_000_000, plan.advertisedPages)
        assertTrue("the caller must be able to tell this listing is incomplete", plan.capped)
        assertEquals(SdPaging.Plan.Rule.ADVERTISED, plan.rule)
    }

    @Test
    fun `a hostile RecordCount cannot overflow the derived page count`() {
        val plan = SdPaging.planFor(counters(recordCount = Int.MAX_VALUE, pageSize = 200), 200)

        assertTrue("a derived count past the bound is capped like an advertised one", plan.capped)
        assertEquals(SdPaging.MAX_LISTING_PAGES, plan.pages)
    }

    @Test
    fun `a card of exactly the bound is not reported as capped`() {
        val plan = SdPaging.planFor(counters(pageCount = SdPaging.MAX_LISTING_PAGES), 200)

        assertEquals(SdPaging.MAX_LISTING_PAGES, plan.pages)
        assertFalse(plan.capped)
    }

    @Test
    fun `nothing advertised keeps the walk bounded and ends on a short page`() {
        // No counters at all: the camera's own "this page is short" is the only
        // end-of-card signal available, so that rule is kept for this case only.
        val plan = SdPaging.planFor(SdListingCounters(), 200)

        assertEquals(SdPaging.Plan.Rule.UNKNOWN, plan.rule)
        assertEquals(SdPaging.MAX_LISTING_PAGES, plan.pages)
        assertTrue(plan.stopOnShortPage)
        assertFalse(plan.capped)
    }

    @Test
    fun `with a length to check against, a short page does not end the walk`() {
        // The old code broke on `page.size < pageSize` before reaching its own
        // bound. On a card whose last page is 112 of 200 that is normal, but a
        // transient short page mid-walk silently dropped everything older.
        // sdclip.py only stops when a page carries no recordings at all.
        assertFalse(SdPaging.planFor(responseCounters(REAL_RESPONSE), 200).stopOnShortPage)
        assertFalse(SdPaging.planFor(counters(recordCount = 10_312, pageSize = 200), 200).stopOnShortPage)
    }

    // --- parsing the sibling counters ----------------------------------------

    @Test
    fun `the four advertised counters are parsed from the response body`() {
        val counters = responseCounters(REAL_RESPONSE)

        assertEquals(0, counters.pageIndex)
        assertEquals(200, counters.pageSize)
        assertEquals(10_312, counters.recordCount)
        assertEquals(52, counters.pageCount)
    }

    @Test
    fun `a counter that is absent stays null instead of becoming zero`() {
        val counters = SdListingCounters.parse(mapOf("record_num0" to "200"))

        assertNull(counters.pageIndex)
        assertNull(counters.pageSize)
        assertNull(counters.recordCount)
        assertNull(counters.pageCount)
    }

    @Test
    fun `a page past the end still parses its counters`() {
        // What the camera answers beyond the last page: counters, no recordings
        // (`record_num0=0`). The walk reads that as the end of the card rather
        // than as a failure, and the counters stay real values rather than
        // becoming "absent" just because the page carried no files.
        val counters = SdListingCounters.parse(
            mapOf(
                "record_num0" to "0", "PageIndex" to "52", "PageSize" to "200",
                "RecordCount" to "10312", "PageCount" to "52",
            ),
        )

        assertEquals(52, counters.pageIndex ?: -1)
        assertEquals(200, counters.pageSize ?: -1)
        assertEquals(10_312, counters.recordCount ?: -1)
        assertEquals(52, counters.pageCount ?: -1)
    }

    @Test
    fun `counter keys are matched whatever case the firmware uses`() {
        val counters = SdListingCounters.parse(mapOf("pagecount" to "52", "recordcount" to "10312"))

        assertEquals(52, counters.pageCount)
        assertEquals(10_312, counters.recordCount)
    }

    // --- helpers --------------------------------------------------------------

    private fun counters(
        pageIndex: Int? = null,
        pageSize: Int? = null,
        recordCount: Int? = null,
        pageCount: Int? = null,
    ) = SdListingCounters(pageIndex, pageSize, recordCount, pageCount)

    /**
     * The counters as `DeviceTelemetryManager.parseKeyValues` would produce
     * them: `var ` prefix, trailing `;` and quotes already stripped.
     */
    private fun responseCounters(body: String): SdListingCounters =
        SdListingCounters.parse(
            body.lineSequence()
                .map { it.trim().removePrefix("var ").removeSuffix(";").trim() }
                .mapNotNull { line ->
                    val eq = line.indexOf('=')
                    if (eq <= 0) null else line.substring(0, eq).trim() to line.substring(eq + 1).trim()
                }
                .toMap(),
        )

    private companion object {
        /** Captured response header, 2026-09-15 (docs/P2P_SD_PLAYBACK.md §6). */
        val REAL_RESPONSE = """
            var record_num0=200;
            var PageIndex=0;
            var PageSize=200;
            var RecordCount=10312;
            var PageCount=52;
        """.trimIndent()
    }
}
