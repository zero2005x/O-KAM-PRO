package com.okampro.replace.sdcard

import android.util.Log
import com.okampro.replace.p2p.P2PClient
import com.okampro.replace.telemetry.DeviceTelemetryManager
import kotlinx.coroutines.delay

/** One SD-card media record. */
enum class SdMediaType { EVENT, CONTINUOUS, PHOTO }

data class SdMediaItem(
    val name: String,
    val date: String,       // YYYYMMDD
    val startTime: String,  // HH:MM:SS
    val durationSec: Int = 0,
    val sizeBytes: Long = 0,
    val type: SdMediaType = SdMediaType.CONTINUOUS,
)

/**
 * Queries the camera's on-board storage index via P2P CGI.
 *
 * The camera records directly to MP4 files named `YYYYMMDDHHMMSS_100.mp4`
 * (timestamp + channel suffix). The listing CGI returns key=value entries of
 * the form `record_name<N>[<F>]=<filename>` / `record_size<N>[<F>]=<bytes>`.
 */
class SdMediaRepository(private val client: P2PClient) {

    companion object {
        private const val TAG = "SdMedia"
        private val NAME_REGEX = Regex("^record_name(\\d*)\\[(\\d+)\\]$", RegexOption.IGNORE_CASE)

        /** playback.cgi `status` selector. */
        const val STATUS_PAUSE = 0
        const val STATUS_PLAY = 1
        const val STATUS_SEEK = 2

        /** Longest clip we will ever attribute to a continuous recording. */
        private const val MAX_CLIP_SEC = 900

        /**
         * Entries per listing page. 200 is what the vendor app uses (and what
         * the counter block below was measured at); `100` also works on this
         * firmware but `500` returns an empty body, which would read as "the
         * card is empty" (docs/P2P_SD_PLAYBACK.md §1).
         */
        private const val LISTING_PAGE_SIZE = 200

        /**
         * Listing warm-up: a cold session answers empty for the first few calls.
         *
         * Measured on this hardware at "the first two or three calls … roughly
         * seven seconds" (docs/P2P_SD_PLAYBACK.md §1), and re-measured against
         * the camera on 2026-09-19: one connect answered the first page with a
         * 0-byte body while the next connect answered immediately. The
         * reference reader that is verified against this camera retries the
         * first page twelve times with a 3 s pause; the four attempts with a
         * 2 s pause this used to do ran out at t≈6 s — inside the measured
         * warm-up — and a listing that never settled then fell through to the
         * legacy CGI and reached the user as "no recordings for this day".
         *
         * Eight attempts with a 2.5 s pause tolerates about 17.5 s of silence:
         * past the measured warm-up with margin, and still bounded, with the
         * screen saying it is reading throughout.
         */
        private const val LISTING_TRIES = 8
        private const val LISTING_RETRY_MS = 2_500L

        /**
         * How long the camera may take to acknowledge one listing page.
         *
         * `writeCgi` returns false on timeout, and the SDK's default here was
         * 5 s — while the client this protocol was verified with
         * (`tools/okam-watch/lib/sdclip.py`) waits **25 s** for the same call.
         * Measured 2026-09-20: the app's listing failed with `writeCgi failed`
         * on every attempt while the Pi listed the same card in the same minute,
         * and the camera had just written a recording — card I/O is exactly what
         * makes it slow to answer. A timeout that is shorter than the reference
         * client's turns "slow" into "unreachable".
         */
        private const val LISTING_TIMEOUT_MS = 20_000

        /**
         * Attempts for an empty page *during* the walk.
         *
         * The warm-up is documented for a cold session, but the same empty
         * answer mid-walk would end the scan and drop every older page, which
         * is the silent truncation this class was just fixed for. One retry is
         * enough to tell a transient empty body from the end of the card, and
         * it is only spent when the camera's own counters say more pages
         * should follow.
         */
        private const val LISTING_MID_TRIES = 2

        /**
         * Command that both opens the camera's file-playback context and stops
         * it: the vendor app sends `livestream.cgi?streamid=17&` before the
         * replay request and again when it is done.
         *
         * The literal lives in [P2PClient.REPLAY_CONTEXT_CGI] because the live
         * path needs it too: it is the only thing that releases a replay the app
         * abandoned, and without it the camera serves neither the live stream nor
         * new commands (docs/P2P_SD_PLAYBACK.md §1, §4.2).
         */
        val STREAM_REPLAY_CGI = P2PClient.REPLAY_CONTEXT_CGI

        /**
         * True when [name] is the bare file name exactly as the listing returned
         * it, e.g. `20260908112628_100.mp4`.
         *
         * A date-directory prefix or any other path separator makes the camera
         * stop acknowledging, so a name that contains one is rejected before it
         * reaches a command string (docs/P2P_SD_PLAYBACK.md §1).
         */
        fun isBareFileName(name: String): Boolean =
            name.isNotEmpty() && '/' !in name && '\\' !in name
    }

    private val parser = DeviceTelemetryManager(client)

    /** All recording dates (YYYYMMDD) present on the SD card. */
    suspend fun queryDates(): List<String> {
        val listing = queryAllPaged()
        if (listing.items.isNotEmpty()) {
            val dates = listing.items.map { it.date }.distinct().sortedDescending()
            Log.i(TAG, "queryDates paged=${dates.size} ${dates.take(5)}")
            if (listing.truncated) {
                Log.w(TAG, "queryDates: the walk stopped before the advertised end of the card; older dates may be missing")
            }
            return dates
        }
        // Legacy form: this firmware answers nothing to `GetType=date&`
        // (docs/P2P_SD_PLAYBACK.md §1), kept only as a fallback for other builds.
        val direct = queryFileList("get_record_file.cgi?GetType=date&")
        return direct.map { it.date }.distinct().sortedDescending()
    }

    /**
     * One walk of the card, answering both "which days have recordings" and
     * "what is on this day" — the two questions the SD screen asks on entry.
     *
     * They used to be two calls ([queryDates] then [queryFiles]), and each of
     * them walked all 52 pages, so opening the screen paid for the listing
     * twice. The dates come out of the same walk for free.
     *
     * When [preferredDate] has no recordings, the newest day that does is
     * returned instead and [SdCardView.fellBack] is set: the camera is the only
     * thing that knows which days exist, and showing "no recordings" for a day
     * the card never recorded is what made a full card look unreachable.
     *
     * [onProgress] is called with `(pagesRead, pagesPlanned)` from the calling
     * thread after each page, so a screen can say how far along a ~15-30 s walk
     * is instead of showing one unchanging line.
     */
    suspend fun queryCard(
        preferredDate: String? = null,
        onProgress: ((Int, Int) -> Unit)? = null,
    ): SdCardView {
        val listing = queryAllPaged(onProgress = onProgress)
        val view = SdCardView.of(listing.items, preferredDate, listing.truncated)
        Log.i(
            TAG,
            "queryCard asked=${preferredDate ?: "-"} showing=${view.date ?: "-"} " +
                "items=${view.items.size} days=${view.dates.size} onCard=${view.recordsOnCard} " +
                "truncated=${view.truncated} fellBack=${view.fellBack}",
        )
        return view.copy(items = withDurations(view.items))
    }

    /** Media files under a specific date directory, with durations filled in. */
    suspend fun queryFiles(date: String): List<SdMediaItem> {
        val paged = queryFilesPaged(date)
        if (paged != null) return withDurations(paged)
        val legacy = queryFileList("get_record_file.cgi?GetType=file&dirname=$date&")
            .filter { it.date == date }
        Log.i(TAG, "queryFiles legacy date=$date -> ${legacy.size}")
        return withDurations(legacy)
    }

    /**
     * Every page of the listing, oldest-first content in newest-first page
     * order, plus whether the walk actually reached the end of the card.
     *
     * **How many pages** is the camera's answer, not a constant. The response's
     * own `PageCount` decides, with `RecordCount`/`PageSize` as the fallback and
     * [SdPaging.MAX_LISTING_PAGES] as the guard against a malformed or hostile
     * response; see [SdPaging] for why the old `for (idx in 0..50)` was wrong
     * and what happens when the guard is hit. `tools/okam-watch/lib/sdclip.py`
     * walks the advertised count the same way.
     *
     * **When the walk ends early.** A page that answers with neither
     * recordings nor counters is retried ([LISTING_MID_TRIES]) and then ends
     * the scan, and so does a response whose `PageIndex` is not the page that
     * was asked for (a camera ignoring `PageIndex` would otherwise return page
     * 0 fifty-two times). Either way the result is flagged
     * [SdListing.truncated] and logged as a warning — a short listing must
     * never be presented as the whole card, which is the failure this method
     * was rewritten to remove.
     *
     * **A short page does not end the walk** when the camera advertised a
     * length, because it did so silently before: on this card the last page is
     * normally short (112 of 200), and a transient short page mid-walk would
     * have discarded every older recording without an error.
     *
     * A cold session answers an empty body for the first two or three calls —
     * about seven seconds of warm-up on this hardware — so the first page is
     * retried more times than the others (docs/P2P_SD_PLAYBACK.md §1).
     */
    private suspend fun queryAllPaged(
        pageSize: Int = LISTING_PAGE_SIZE,
        onProgress: ((Int, Int) -> Unit)? = null,
    ): SdListing {
        // Keyed by name so a camera that repeats a page cannot duplicate
        // entries; sdclip.py's `found.setdefault(name, ...)` does the same.
        val found = LinkedHashMap<String, SdMediaItem>()
        var plan: SdPaging.Plan? = null
        var pagesRead = 0
        var truncated = false

        var idx = 0
        while (idx < (plan?.pages ?: SdPaging.MAX_LISTING_PAGES)) {
            val tries = if (idx == 0) LISTING_TRIES else LISTING_MID_TRIES
            val page = fetchListingPage(idx, pageSize, tries)
            if (page == null) {
                // Nothing at all came back. On page 0 that is the cold-session
                // warm-up the retries above already covered, so the card is
                // unreadable rather than empty; further in, it is a listing
                // that stops short of what the camera advertised. Both are
                // truncation: the walk did not reach the end the camera
                // advertised, and a caller that reads "no recordings" off an
                // unanswered walk tells the user their card is empty when the
                // camera never spoke. Measured 2026-09-19: the camera stopped
                // acknowledging channel 0 (`writeCgi failed`) and the screen
                // said "相機記憶卡上沒有錄影" while the card held 10,396 files.
                truncated = true
                if (idx == 0) {
                    Log.w(TAG, "paged idx=0 never answered after $tries attempt(s); the card was not read")
                } else {
                    Log.w(TAG, "paged idx=$idx no answer after $tries attempt(s) -> stop; listing is incomplete")
                }
                break
            }
            if (plan == null) {
                plan = SdPaging.planFor(page.counters, pageSize)
                Log.i(
                    TAG,
                    "paged listing advertises records=${plan.advertisedRecords ?: "?"} " +
                        "pages=${plan.advertisedPages ?: "?"} -> walking ${plan.pages} page(s) " +
                        "by ${plan.rule}${if (plan.capped) " (CAPPED at ${SdPaging.MAX_LISTING_PAGES})" else ""}",
                )
                if (plan.capped) truncated = true
            }
            // The camera's own page number is a fact about which page this is:
            // a different one means PageIndex is being ignored, and walking on
            // would just fetch the same entries again.
            val echoed = page.counters.pageIndex
            if (echoed != null && echoed != idx) {
                truncated = true
                Log.w(TAG, "paged asked for PageIndex=$idx, camera answered PageIndex=$echoed -> stop; listing is incomplete")
                break
            }
            pagesRead++
            for (item in page.items) {
                if (!found.containsKey(item.name)) found[item.name] = item
            }
            Log.i(TAG, "paged idx=$idx got ${page.items.size} total=${found.size}")
            onProgress?.invoke(pagesRead, plan.pages)
            if (page.items.isEmpty()) {
                // Counters but no recordings: the card is exhausted before the
                // advertised count, so what we have is not the whole card.
                truncated = true
                Log.w(TAG, "paged idx=$idx empty before the advertised ${plan.pages} page(s) -> stop; listing is incomplete")
                break
            }
            if (plan.stopOnShortPage && page.items.size < pageSize) {
                // No counter was advertised, so this is the only end-of-card
                // signal there is. Nothing claims otherwise, so this is a
                // normal end rather than a truncation.
                Log.i(TAG, "paged idx=$idx short (${page.items.size} < $pageSize) and no counters advertised -> end of card")
                break
            }
            idx++
        }

        val records = plan?.advertisedRecords
        if (!truncated && records != null && found.size < records) {
            // Walked every advertised page and still came up short: the counters
            // and the pages disagree. Say so rather than letting the total imply
            // completeness.
            Log.w(TAG, "paged read $pagesRead page(s) but ${found.size} recordings < advertised $records")
        }
        Log.i(TAG, "paged scan pages=$pagesRead total=${found.size} truncated=$truncated")
        return SdListing(found.values.toList(), pagesRead, plan, truncated)
    }

    /**
     * One listing page, or null when the camera answered nothing at all.
     *
     * A body carrying counters but no recordings is a real answer — the end of
     * the card — and is returned as an empty page; only a missing or empty body
     * is retried, because only that is the camera failing to answer.
     *
     * A camera with no card, or an empty one, says so in words instead:
     * `### Totol File Num is 0` (the firmware's own spelling, from
     * `research/firmware/rootfs_extract/enc_strings.txt`). That is a real
     * answer too, and retrying it eight times only delays telling the user the
     * truth — so it is returned as an empty page with no counters, which the
     * walk reads as the end of a card that holds nothing.
     *
     * Every silent attempt is logged with its byte count. Without that, a
     * cold-session warm-up and a camera that is not answering produce the same
     * log line, and "the listing was empty" cannot be told from "nobody ever
     * replied".
     */
    private suspend fun fetchListingPage(index: Int, pageSize: Int, tries: Int): ListingPage? {
        repeat(tries) { attempt ->
            if (attempt > 0) {
                delay(LISTING_RETRY_MS)
                Log.i(TAG, "paged idx=$index retry ${attempt + 1}/$tries")
            }
            val resp = client.queryCgi(
                "get_record_file.cgi?PageSize=$pageSize&PageIndex=$index&",
                LISTING_TIMEOUT_MS,
            )
            val payload = resp?.payload
            val map = parser.parseKeyValues(payload)
            if (map.isEmpty()) {
                if (isEmptyCardAnswer(payload)) {
                    Log.i(TAG, "listing idx=$index: camera reports no recordings on the card")
                    return ListingPage(emptyList(), SdListingCounters())
                }
                Log.i(
                    TAG,
                    "listing idx=$index attempt ${attempt + 1}/$tries: no counters " +
                        "(${payload?.size ?: -1} byte(s), ${if (resp == null) "no reply" else "no keys"})",
                )
                return@repeat
            }
            if (attempt > 0) Log.i(TAG, "listing idx=$index settled after ${attempt + 1} attempt(s)")
            return ListingPage(parseItems(map), SdListingCounters.parse(map))
        }
        return null
    }

    /**
     * True when the camera answered "there are no recordings" rather than
     * answering nothing: the firmware prints `### Totol File Num is 0` (its own
     * spelling) when the card holds no files.
     */
    private fun isEmptyCardAnswer(payload: ByteArray?): Boolean {
        if (payload == null || payload.isEmpty()) return false
        val text = payload.toString(Charsets.ISO_8859_1)
        return text.contains("File Num is 0", ignoreCase = true)
    }

    private suspend fun queryFilesPaged(date: String): List<SdMediaItem>? {
        val listing = queryAllPaged()
        if (listing.items.isEmpty()) return null
        val filtered = listing.items.filter { it.date == date }
        Log.i(TAG, "paged filter date=$date -> ${filtered.size}/${listing.items.size} truncated=${listing.truncated}")
        return if (filtered.isNotEmpty()) filtered else null
    }

    /**
     * Clip length in seconds, or 0 when it cannot be established.
     *
     * The camera's index CGI is tried first ([queryRecordIndex]); when it does
     * not name the clip, the length is inferred from the listing — continuous
     * recordings are back-to-back, so the next clip's start timestamp is this
     * clip's end.
     */
    suspend fun queryClipDuration(filename: String): Int {
        val date = filename.take(8)
        val idx = queryRecordIndex(date)
        indexDuration(idx, filename)?.let {
            Log.i(TAG, "duration($filename) = ${it}s from get_record_idx.cgi")
            return it
        }
        val fromListing = queryFiles(date).firstOrNull { it.name == filename }?.durationSec ?: 0
        Log.i(TAG, "duration($filename) = ${fromListing}s from listing (0 = unknown)")
        return fromListing
    }

    /**
     * Raw `get_record_idx.cgi` key/value response for a date directory. The
     * exact key set is firmware-specific, so the whole map is logged once and
     * mined by [indexDuration].
     */
    suspend fun queryRecordIndex(date: String): Map<String, String> {
        val resp = client.queryCgi("get_record_idx.cgi?dirname=$date&")
        val map = parser.parseKeyValues(resp?.payload)
        Log.i(TAG, "record_idx($date) keys=${map.size}: ${map.entries.take(12).joinToString(",") { "${it.key}=${it.value}" }}")
        return map
    }

    /**
     * Pull a duration out of a `get_record_idx.cgi` map: find the index slot
     * whose name/file value is [filename], then read the matching
     * `*_time`/`*_duration`/`*_len` entry in that slot.
     */
    private fun indexDuration(idx: Map<String, String>, filename: String): Int? {
        if (idx.isEmpty()) return null
        val slotKey = idx.entries.firstOrNull { it.value.contains(filename) }?.key ?: return null
        val slot = Regex("\\[(\\d+)\\]").find(slotKey)?.value ?: return null
        val candidate = idx.entries.firstOrNull { (k, _) ->
            k.endsWith(slot) && (k.contains("time", true) || k.contains("dur", true) || k.contains("len", true))
        } ?: return null
        return candidate.value.filter { it.isDigit() }.toIntOrNull()?.takeIf { it in 1..MAX_CLIP_SEC }
    }

    /** Fill [SdMediaItem.durationSec] from the gap to the next clip on the same day. */
    private fun withDurations(items: List<SdMediaItem>): List<SdMediaItem> {
        val sorted = items.sortedBy { it.name }
        return sorted.mapIndexed { i, item ->
            val next = sorted.getOrNull(i + 1) ?: return@mapIndexed item
            val a = epochSec(item.name) ?: return@mapIndexed item
            val b = epochSec(next.name) ?: return@mapIndexed item
            val gap = (b - a).toInt()
            if (gap in 1..MAX_CLIP_SEC) item.copy(durationSec = gap) else item
        }
    }

    /** `YYYYMMDDHHMMSS_100.mp4` -> epoch seconds (device-local, only deltas are used). */
    private fun epochSec(name: String): Long? {
        val stamp = name.takeWhile { it.isDigit() }
        if (stamp.length < 14) return null
        return runCatching {
            val c = java.util.Calendar.getInstance()
            c.clear()
            c.set(
                stamp.substring(0, 4).toInt(), stamp.substring(4, 6).toInt() - 1,
                stamp.substring(6, 8).toInt(), stamp.substring(8, 10).toInt(),
                stamp.substring(10, 12).toInt(), stamp.substring(12, 14).toInt(),
            )
            c.timeInMillis / 1000
        }.getOrNull()
    }

    /** Fetch one listing response and parse its key/value body. */
    private suspend fun queryFileMap(cgi: String): Map<String, String> {
        val resp = client.queryCgi(cgi)
        val map = parser.parseKeyValues(resp?.payload)
        Log.i(TAG, "queryFileList(${cgi.take(40)}) keys=${map.size}")
        return map
    }

    private suspend fun queryFileList(cgi: String): List<SdMediaItem> = parseItems(queryFileMap(cgi))

    /**
     * The recordings on one listing page.
     *
     * The counter lines (`PageIndex`, `PageSize`, `RecordCount`, `PageCount`)
     * share the body with the records but match no name here, so they are read
     * separately by [SdListingCounters.parse] and never turn into items.
     */
    private fun parseItems(map: Map<String, String>): List<SdMediaItem> {
        val items = mutableListOf<SdMediaItem>()
        for ((key, name) in map) {
            val m = NAME_REGEX.matchEntire(key) ?: continue
            val d = m.groupValues[1]          // date-group index (may be empty)
            val f = m.groupValues[2]          // file index
            if (name.isBlank() || !name.contains('.')) continue
            val size = map["record_size${d}[$f]"]?.filter { it.isDigit() }?.toLongOrNull() ?: 0L
            val date = name.take(8)
            val time = name.drop(8).take(6)
            items += SdMediaItem(
                name = name,
                date = date,
                startTime = "${time.take(2)}:${time.drop(2).take(2)}:${time.drop(4).take(2)}",
                sizeBytes = size,
                type = classify(name),
            )
        }
        Log.i(TAG, "parsed ${items.size} files: ${items.take(3).joinToString(",") { it.name }}")
        return items
    }

    private fun classify(name: String): SdMediaType = when {
        name.contains("jpg", true) || name.contains("jpeg", true) -> SdMediaType.PHOTO
        name.contains("alarm", true) || name.contains("event", true) || name.contains("pvd", true) -> SdMediaType.EVENT
        else -> SdMediaType.CONTINUOUS
    }

    /**
     * Start the camera replaying a recorded SD file.
     *
     * This is the command the vendor app sends, captured live in
     * `research/analysis/intercept/session_20260901_231203/cgi.log` and verified
     * end-to-end since (docs/P2P_SD_PLAYBACK.md §1):
     *
     *   livestream.cgi?streamid=17&                                        (open playback context)
     *   livestream.cgi?streamid=4&filename=<bare>&offset=<sec>&download=1&  (start replay)
     *
     * The media does **not** come back on the live channel: it arrives on P2P
     * channel 4 ([P2PClient.CHANNEL_SD_REPLAY]), which is why the reader is
     * routed there before the request is sent.
     *
     * Two traps this method exists to close:
     *  - `streamid=4` **without** `download=1` silently relays the LIVE feed,
     *    ignores `filename`, and still answers `result= 0;` with real 2304x1296
     *    frames. "We got frames" is not success; see [startPlayback].
     *  - a `filename` carrying a directory prefix makes the camera stop
     *    acknowledging entirely, so only a bare name is accepted.
     *
     * @param filepath bare file name from the listing (no path separators).
     * @param offsetSec playback start offset in **seconds**, not bytes.
     */
    suspend fun startDownload(
        filepath: String,
        offsetSec: Int = 0,
        preamble: Boolean = true,
    ): Boolean {
        if (!isBareFileName(filepath)) {
            Log.e(TAG, "startDownload refused: filename must be bare (no path separators)")
            return false
        }
        // Channel first: the reply is only reachable on channel 4, and selecting
        // it after the request would race the first packets.
        client.prepareTimelineDownloadChannel()
        val channel = client.readChannel
        if (channel != P2PClient.CHANNEL_SD_REPLAY) {
            Log.e(TAG, "startDownload refused: media reader is on channel $channel, expected ${P2PClient.CHANNEL_SD_REPLAY}")
            return false
        }
        if (preamble) client.queryCgi(STREAM_REPLAY_CGI)
        // Recorded before the request is sent, not after: what matters to the
        // caller is that this session has *asked* the camera to replay, whether
        // or not the answer carried media.
        client.markReplayRequested()
        return client.queryCgi(
            "livestream.cgi?streamid=4&filename=$filepath&offset=$offsetSec&download=1&",
        ) != null
    }

    /** Re-assert the replay channel without resetting a stream that is running. */
    fun ensureReplayChannel() = client.ensureSdReplayChannel()

    /**
     * Stop an SD replay: `livestream.cgi?streamid=17&`, the counterpart of the
     * preamble in [startDownload]. Leaving it unsent leaves the camera holding
     * the channel, and the next command fails to be acknowledged.
     *
     * The client's replay bookkeeping is cleared here whatever the camera
     * answers: the stop has been sent, and the live path must not keep paying for
     * a release attempt on every entry.
     */
    suspend fun stopReplay(): Boolean {
        client.markReplayContextClosed()
        return client.queryCgi(STREAM_REPLAY_CGI) != null
    }

    /**
     * Start remote SD-card file playback for the player UI.
     *
     * Same verified sequence and channel as [startDownload] — an earlier version
     * of this method sent `livestream.cgi?streamid=4&filename=<f>&` with no
     * `download=1`, which the camera answers by relaying the LIVE feed and
     * ignoring the file name. The screen then showed live video while claiming to
     * play a recording, which is the failure mode
     * docs/P2P_SD_PLAYBACK.md §5 describes.
     */
    suspend fun startPlayback(filepath: String): Boolean = startDownload(filepath, offsetSec = 0)

    /**
     * Periodic keep-alive pulse that keeps the SD stream flowing.
     *
     * Re-issues the replay request, not the bare `streamid=4` form: the bare form
     * would drop the download flag and switch the camera to the live relay.
     */
    suspend fun keepAlivePlayback(filepath: String): Boolean =
        startDownload(filepath, offsetSec = 0, preamble = false)

    /** Stop the SD file stream and the live stream. */
    suspend fun stopPlayback(): Boolean =
        client.queryCgi("livestream.cgi?streamid=16&substream=0&") != null

    /**
     * `record_fastplay.cgi`: **dead on this firmware**, which answers
     * `resuvar cgi="not support";`. It is not the app's playback command
     * (docs/P2P_SD_PLAYBACK.md §5); kept only so the rejection stays testable.
     */
    suspend fun startFastPlay(filepath: String): Boolean =
        client.queryCgi("record_fastplay.cgi?ctrl=1&playlist=$filepath&") != null

    /** Clear the SD fast-play selection (see [startFastPlay]: unsupported here). */
    suspend fun stopFastPlay(): Boolean =
        client.queryCgi("record_fastplay.cgi?ctrl=0&") != null

    /** Pause (status=0) / resume (status=1) / seek (status=2, offset seconds). */
    suspend fun controlPlayback(filepath: String, status: Int, offsetSec: Int = 0): Boolean =
        client.queryCgi(playbackCgi(filepath, status, offsetSec)) != null

    /**
     * The `playback.cgi` timeline command in literal form. Exposed so the
     * stepped downloader can send it fire-and-forget (a blocking `queryCgi`
     * per GOP would spend the whole download budget waiting on timeouts).
     */
    fun playbackCgi(filepath: String, status: Int, offsetSec: Int): String =
        "playback.cgi?streamid=10&filepath=$filepath&status=$status&offset=$offsetSec&"

    suspend fun pausePlayback(filepath: String): Boolean = controlPlayback(filepath, STATUS_PAUSE)
    suspend fun resumePlayback(filepath: String): Boolean = controlPlayback(filepath, STATUS_PLAY)
    suspend fun seekPlayback(filepath: String, offsetSec: Int): Boolean =
        controlPlayback(filepath, STATUS_SEEK, offsetSec)

    /** Delete a file from the SD card. */
    suspend fun deleteFile(name: String): Boolean =
        client.queryCgi("del_file.cgi?name=$name&") != null

    /**
     * The camera's own view of its network, from `get_params.cgi`.
     *
     * This is what answers "is the camera on my LAN, and at what address": it
     * reports `ip`, `mask`, `gateway`, `port` and the MACs, and the caller can
     * compare the address with the phone's own.
     *
     * The RTSP keys are read too, and logged, because they are the evidence
     * that this firmware has no RTSP server: `rtsp_port` is **absent** from the
     * 141 keys, `rtsp_auth_enable` is 0, and `rtsp_user`/`rtsp_pwd` are empty.
     * An earlier version of this app treated that empty block as a working
     * server on the default port and offered a player that could only fail.
     * Values are logged except the RTSP password, reported as present/absent.
     */
    suspend fun queryNetworkInfo(): Map<String, String> {
        val resp = client.queryCgi("get_params.cgi?", 8_000)
        val all = parser.parseKeyValues(resp?.payload)
        val wanted = listOf(
            "ip", "mask", "gateway", "port", "dhcpen", "mac", "wifimac",
            "rtsp_auth_enable", "rtsp_user", "rtsp_port", "upnp_enable", "p2p_upnp_enable",
            "wifi_ssid", "wifi_channel",
        )
        val picked = LinkedHashMap<String, String>()
        for (k in wanted) all[k]?.let { picked[k] = it }
        Log.i(TAG, "netinfo: ${picked.entries.joinToString(", ") { "${it.key}=${it.value}" }}")
        Log.i(TAG, "netinfo: rtsp_pwd ${if (all["rtsp_pwd"].isNullOrEmpty()) "absent/empty" else "present"}")
        return picked
    }

    // --- trans_cmd_string cmd=4120 investigation --------------------------------

    /**
     * Read back every getter in the `cmd=4120` family and log what it reports.
     *
     * The family follows the VStarcam odd/even convention — odd `command`
     * numbers set a parameter, the next even number reads it back — so the
     * getters name their own fields in the response. That settles what this
     * family actually controls without guessing from decompiled string
     * adjacency, which puts `play_mode` next to a *global settings* page and
     * `switch_flag` next to a lamp/music page rather than anything playback.
     *
     * Returns the merged key/value map, and logs each response separately.
     */
    suspend fun probeCommandFamily4120(): Map<String, String> {
        val merged = LinkedHashMap<String, String>()
        for (command in intArrayOf(2, 4, 6, 8, 10, 12, 14, 16)) {
            val cgi = "trans_cmd_string.cgi?cmd=4120&command=$command&"
            val resp = client.queryCgi(cgi, 2_000)
            val body = resp?.payload?.toString(Charsets.ISO_8859_1)
                ?.take(240)?.replace('\n', ' ')?.replace('\r', ' ')
            Log.i(TAG, "4120 probe command=$command -> ${body ?: "<no response>"}")
            merged += parser.parseKeyValues(resp?.payload)
        }
        Log.i(TAG, "4120 family keys: ${merged.keys.joinToString(",")}")
        return merged
    }

    /**
     * Ask the camera to switch into SD file playback for [filename].
     *
     * Sends the `cmd=4120` setters that plausibly select a playback source
     * (`command=9&list=`, `command=11&play_mode=`, `command=3/5&switch_flag=`)
     * and logs each answer. Every one of these is a hypothesis, not an attested
     * playback command — the response bodies are the evidence.
     */
    suspend fun switchToFilePlaybackMode(filename: String): Map<String, String> {
        val results = LinkedHashMap<String, String>()
        val attempts = listOf(
            "trans_cmd_string.cgi?cmd=4120&command=9&list=$filename&",
            "trans_cmd_string.cgi?cmd=4120&command=11&play_mode=1&",
            "trans_cmd_string.cgi?cmd=4120&command=3&switch_flag=1&",
            "trans_cmd_string.cgi?cmd=4120&command=5&switch_flag=1&",
            "trans_cmd_string.cgi?cmd=4120&command=1&switch=1&",
            "trans_cmd_string.cgi?cmd=4120&command=13&switch=1&",
            "trans_cmd_string.cgi?cmd=4120&command=15&switch=1&",
        )
        for (cgi in attempts) {
            val resp = client.queryCgi(cgi, 2_000)
            val body = resp?.payload?.toString(Charsets.ISO_8859_1)
                ?.take(200)?.replace('\n', ' ')?.replace('\r', ' ')
            Log.i(TAG, "4120 switch \"${cgi.substringAfter("cmd=4120&")}\" -> ${body ?: "<no response>"}")
            results[cgi] = body ?: ""
        }
        return results
    }
}

/** One parsed listing page: its recordings and its advertised counters. */
private data class ListingPage(
    val items: List<SdMediaItem>,
    val counters: SdListingCounters,
)

/**
 * A completed (or knowingly incomplete) walk of the card listing.
 *
 * [truncated] is the field that exists so a short listing cannot pass for the
 * whole card: it is true when the camera advertised more pages than were read,
 * when a page failed to answer mid-walk, or when the camera's `PageIndex` did
 * not match the page that was requested.
 */
private data class SdListing(
    val items: List<SdMediaItem>,
    val pagesRead: Int,
    val plan: SdPaging.Plan?,
    val truncated: Boolean,
)
