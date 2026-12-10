package com.okampro.replace.sdcard

/**
 * How much of the camera's SD listing to walk, decided from the counters the
 * camera advertises in the listing response itself.
 *
 * Why this exists
 * ---------------
 * The listing is paged and the card is far larger than one page. On 2026-09-15
 * this card advertised `RecordCount=10312` over `PageCount=52` at
 * `PageSize=200` — 2026-08-03 to 2026-09-15, roughly six weeks
 * (docs/P2P_SD_PLAYBACK.md §6).
 *
 * [SdMediaRepository] used to fetch it with `for (idx in 0..50)`: 51 requests,
 * whatever the card said. Page 51 was never requested, so the oldest 112
 * recordings — the start of the card's whole history — were unreachable from
 * the app. Nothing failed, nothing was logged, and the list simply ended
 * early. That is the same silent-truncation shape as the rest of this
 * project's failures.
 *
 * The replacement reads `PageCount` (falling back to `RecordCount`/`PageSize`
 * when the response does not carry it) and walks exactly that many pages, which
 * is what `tools/okam-watch/lib/sdclip.py` `SdReplay.recordings()` does.
 * [SdPaging.MAX_LISTING_PAGES] keeps a malformed or hostile response from
 * turning "walk what was advertised" into an unbounded number of requests.
 *
 * Pure Kotlin, no Android types, so `:app:testDebugUnitTest` covers it.
 */
object SdPaging {

    /**
     * Ceiling on the number of listing pages one walk may request.
     *
     * This is a guard against a malformed or hostile response, not a second
     * truncation point. It is deliberately far above anything this card can
     * reach: 200 pages × `PageSize=200` is 40,000 recordings, about four times
     * the 52 pages (10,312 recordings, six weeks of continuous 5-minute
     * segments) measured on 2026-09-15, and more than a card of that segment
     * size can hold. A card would have to grow fourfold before this bound can
     * be the reason a recording is missing.
     *
     * What happens when it is hit: the walk stops after this many requests,
     * logs a warning naming the advertised page count and this constant, and
     * returns a listing flagged as truncated — so the caller can say the list
     * is incomplete instead of presenting it as the whole card. It does **not**
     * throw: the pages already read are real, and a listing that is short but
     * says so is still useful. The wall clock is bounded too: one CGI at
     * `P2PClient.queryCgi`'s default 5 s timeout is 200 × 5 s ≈ 17 minutes in
     * the worst case, against an unbounded loop without this constant.
     */
    const val MAX_LISTING_PAGES = 200

    /**
     * The plan for one walk, from the counters of the first page.
     *
     * @param pages how many pages to request, `PageIndex` 0 until `pages - 1`.
     * @param advertisedPages `PageCount` exactly as advertised, or null when
     *   the response did not say (or said zero — see below).
     * @param advertisedRecords `RecordCount` as advertised, when present.
     * @param rule which counter produced [pages], for the log line.
     * @param capped true when [pages] is [MAX_LISTING_PAGES] because the card
     *   advertised more than that; the walk is then known to be incomplete.
     * @param stopOnShortPage true only when the response advertised nothing at
     *   all, so a page shorter than requested is the only end-of-card signal
     *   available. With a counter to check against, a short page is *not*
     *   treated as the end: on 2026-09-15 a mid-walk short page would have
     *   dropped every older recording without a word.
     */
    data class Plan(
        val pages: Int,
        val advertisedPages: Int?,
        val advertisedRecords: Int?,
        val rule: Rule,
        val capped: Boolean,
        val stopOnShortPage: Boolean,
    ) {
        enum class Rule {
            /** `PageCount` was advertised and sane. */
            ADVERTISED,

            /** `PageCount` was missing or zero; `RecordCount`/`PageSize` gave the length. */
            DERIVED,

            /** Nothing was advertised; walk until the camera stops answering. */
            UNKNOWN,
        }
    }

    /**
     * Decide the walk from [counters], the counters parsed out of the first
     * page's response. [requestedPageSize] is what the caller asked for and is
     * used only when the response does not echo `PageSize` back.
     *
     * A `PageCount` that is missing, zero or unparseable is treated as "not
     * advertised" rather than as "the card has no pages": a response saying
     * `RecordCount=10312` and `PageCount=0` is malformed, and reading zero
     * pages would just be the old silent truncation in a new place.
     */
    fun planFor(counters: SdListingCounters, requestedPageSize: Int): Plan {
        val advertised = counters.pageCount?.takeIf { it > 0 }
        if (advertised != null) {
            val capped = advertised > MAX_LISTING_PAGES
            return Plan(
                pages = if (capped) MAX_LISTING_PAGES else advertised,
                advertisedPages = advertised,
                advertisedRecords = counters.recordCount,
                rule = Plan.Rule.ADVERTISED,
                capped = capped,
                stopOnShortPage = false,
            )
        }

        val records = counters.recordCount?.takeIf { it > 0 }
        val pageSize = counters.pageSize?.takeIf { it > 0 } ?: requestedPageSize
        if (records != null && pageSize > 0) {
            // Long arithmetic: a hostile RecordCount near Int.MAX_VALUE must not
            // overflow into a negative page count (and then into zero pages).
            val derived = (records.toLong() + pageSize - 1) / pageSize
            val capped = derived > MAX_LISTING_PAGES
            return Plan(
                pages = if (capped) MAX_LISTING_PAGES else derived.toInt(),
                advertisedPages = null,
                advertisedRecords = records,
                rule = Plan.Rule.DERIVED,
                capped = capped,
                stopOnShortPage = false,
            )
        }

        return Plan(
            pages = MAX_LISTING_PAGES,
            advertisedPages = null,
            advertisedRecords = null,
            rule = Plan.Rule.UNKNOWN,
            capped = false,
            stopOnShortPage = true,
        )
    }
}

/**
 * The counters a `get_record_file.cgi` response advertises next to its page of
 * recordings.
 *
 * A paged response looks like this (measured 2026-09-15,
 * docs/P2P_SD_PLAYBACK.md §6):
 *
 * ```
 * var record_num0=200;
 * var PageIndex=0;
 * var PageSize=200;
 * var RecordCount=10312;
 * var PageCount=52;
 * ```
 *
 * The values are read with
 * [com.okampro.replace.telemetry.DeviceTelemetryManager.parseKeyValues], which has
 * already stripped the `var ` prefix, the trailing `;` and any quotes — hence
 * the map this parses.
 *
 * All four fields are nullable because a response that omits one is a fact
 * about the camera, not an error: callers decide what to do without it.
 */
data class SdListingCounters(
    val pageIndex: Int? = null,
    val pageSize: Int? = null,
    val recordCount: Int? = null,
    val pageCount: Int? = null,
) {
    companion object {
        /** Parse the counters out of a listing page's key/value map. */
        fun parse(page: Map<String, String>): SdListingCounters = SdListingCounters(
            pageIndex = int(page, "PageIndex"),
            pageSize = int(page, "PageSize"),
            recordCount = int(page, "RecordCount"),
            pageCount = int(page, "PageCount"),
        )

        private fun pick(page: Map<String, String>, key: String): String? =
            page[key] ?: page.entries.firstOrNull { it.key.equals(key, true) }?.value

        private fun int(page: Map<String, String>, key: String): Int? =
            pick(page, key)?.filter { it.isDigit() }?.toIntOrNull()
    }
}
