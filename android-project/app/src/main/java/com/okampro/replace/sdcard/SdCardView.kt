package com.okampro.replace.sdcard

/**
 * What one walk of the card should put on the SD screen.
 *
 * Why this exists
 * ---------------
 * The screen used to open on *today* and, when today held nothing, say
 * "未取得這天的錄影，請確認相機連線或選擇其他日期" — which blames the
 * connection for a card that answered perfectly and simply has no recording
 * from that day. On 2026-09-19 the card held 10,396 recordings across 52 pages
 * and 16 of them were from that day, so the message was wrong in both
 * directions: a full card could report "no recordings", and a genuinely absent
 * camera produced the same words.
 *
 * The camera's own listing is the only thing that knows which days exist, and
 * the walk that lists a day already reads every page — the dates are free. So
 * the screen asks for a day, and takes the newest day that actually has
 * recordings when the requested one has none, saying so on screen instead of
 * showing an empty list.
 *
 * [recordsOnCard] and [dates] exist so "the card is empty" and "the camera did
 * not answer" stop being the same screen: with a listing in hand the first is
 * a fact, and only the second deserves a connection warning.
 *
 * Pure Kotlin, no Android types, so `:app:debugUnitTest` covers the selection
 * without a camera.
 */
data class SdCardView(
    /** The day whose recordings are in [items]; null only when the card is empty. */
    val date: String?,

    /** Recordings of [date], oldest first. Durations are filled by the repository. */
    val items: List<SdMediaItem>,

    /** Every day present on the card, newest first. */
    val dates: List<String>,

    /** Every recording the walk found, on every day. */
    val recordsOnCard: Int,

    /** True when the walk did not reach the end the camera advertised. */
    val truncated: Boolean,

    /** True when [date] is not the day the caller asked for. */
    val fellBack: Boolean,
) {
    /** True when the camera answered and the card really has no recordings. */
    val cardIsEmpty: Boolean get() = recordsOnCard == 0 && !truncated

    /** True when the walk could not read the card at all. */
    val unreadable: Boolean get() = recordsOnCard == 0 && truncated

    companion object {
        /** `YYYYMMDD` — the only shape a recording date may have. */
        private val DATE = Regex("^\\d{8}$")

        /**
         * Select what to show from a completed walk.
         *
         * [allItems] is every recording the walk found, in any order. A blank
         * or absent [requestedDate] means "whatever is newest"; an unknown day
         * falls back to the newest day present, with [fellBack] set so the
         * caller can say which day it is actually showing rather than leaving
         * the user to notice.
         */
        fun of(allItems: List<SdMediaItem>, requestedDate: String?, truncated: Boolean): SdCardView {
            val dates = allItems
                .map { it.date }
                .filter { DATE.matches(it) }
                .distinct()
                .sortedDescending()
            val requested = requestedDate?.trim()?.takeIf { DATE.matches(it) }
            val shown = when {
                requested != null && requested in dates -> requested
                else -> dates.firstOrNull()
            }
            val items = if (shown == null) {
                emptyList()
            } else {
                allItems.filter { it.date == shown }.sortedBy { it.name }
            }
            return SdCardView(
                date = shown,
                items = items,
                dates = dates,
                recordsOnCard = allItems.size,
                truncated = truncated,
                fellBack = requested != null && shown != null && shown != requested,
            )
        }
    }
}
