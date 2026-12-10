package com.okampro.replace.cloud

/**
 * The decision logic behind the cloud clip player, kept out of the Activity so
 * it can be exercised on the JVM.
 *
 * Why this exists as its own object
 * ---------------------------------
 * A cloud clip is a signed URL handed to media3 with no MIME type, and when it
 * fails the screen used to say nothing at all. Three decisions have to be made
 * before the player can show an honest message, and all three are pure
 * functions of strings and integers:
 *
 *  * which container is this URL (or is it unknowable?),
 *  * did the failure happen while *fetching* the clip or while *decoding* it,
 *  * what may be written to a log about a URL that carries a signature.
 *
 * Nothing here imports an Android type, so `:app:testDebugUnitTest` covers it.
 */
enum class CloudFailureStage {
    /**
     * The media never arrived, or arrived and could not be opened: network,
     * HTTP status, timeout, and the parsing/manifest family. The decoder was
     * never the problem, and the surface stays empty — which on many devices
     * looks like a green or black rectangle rather than an error.
     */
    LOAD,

    /** The media was fetched and understood; the decoder could not render it. */
    DECODE,

    /** Anything else, including failures that carry no useful code. */
    OTHER,
}

/**
 * What the URL's path says the container is.
 *
 * [UNKNOWN] is a real answer, not a failure: the caller then passes no MIME
 * type and lets media3 sniff, which is what it already did. Guessing a
 * container here would be worse than admitting the URL does not say.
 */
enum class CloudContainerHint { HLS, UNKNOWN }

object CloudPlaybackDiagnostics {

    /**
     * media3 `PlaybackException.ERROR_CODE_*` families.
     *
     * The ranges are the declared numbering, read out of
     * `androidx.media3:media3-common:1.4.1` — the version this build pins — so
     * they describe the artifact that is actually linked, not a remembered API.
     */
    private val IO_RANGE = 2000..2999
    private val PARSING_RANGE = 3000..3999
    private val DECODING_RANGE = 4000..4999
    private val DRM_RANGE = 6000..6999

    /** `ERROR_CODE_TIMEOUT`: the fetch stalled out; the decoder is not involved. */
    const val ERROR_CODE_TIMEOUT = 1003

    /**
     * Which half of the pipeline failed.
     *
     * The parsing/manifest family counts as [CloudFailureStage.LOAD] on purpose.
     * A playlist that is not a playlist, or a container the extractor cannot
     * open, means the media never started — the same user-visible situation as
     * a 403, and the opposite of "it played but the picture was wrong".
     */
    fun stageOf(errorCode: Int): CloudFailureStage = when (errorCode) {
        in IO_RANGE, in PARSING_RANGE, ERROR_CODE_TIMEOUT -> CloudFailureStage.LOAD
        in DECODING_RANGE, in DRM_RANGE -> CloudFailureStage.DECODE
        else -> CloudFailureStage.OTHER
    }

    /**
     * The container the URL's **path** declares, if it declares one.
     *
     * Only the path is read. The query string is where a signature lives and it
     * is not a container declaration, so `.../getURL?type=m3u8` must not be
     * read as HLS. The vendor serves playback through both a playlist endpoint
     * and a `getURL` endpoint, and until a real response is captured the shape
     * of the resolved URL is not settled — so an unrecognised path yields
     * [CloudContainerHint.UNKNOWN] and media3's own inference is left alone.
     */
    fun containerHintFor(url: String): CloudContainerHint =
        when (pathExtension(url)) {
            "m3u8", "m3u" -> CloudContainerHint.HLS
            else -> CloudContainerHint.UNKNOWN
        }

    /** Lower-case extension of the URL's path, or "" when it has none. */
    private fun pathExtension(url: String): String {
        val path = url.substringBefore('#').substringBefore('?')
        val lastSegment = path.substringAfterLast('/')
        val dot = lastSegment.lastIndexOf('.')
        if (dot < 0 || dot == lastSegment.length - 1) return ""
        return lastSegment.substring(dot + 1).lowercase()
    }

    /**
     * `scheme://host/path` — everything that identifies *where* the request
     * went and nothing that authenticates it.
     *
     * A resolved cloud URL is signed, so the query string is a credential and
     * must never reach a log. Any `user:password@` component is stripped for
     * the same reason. This is deliberately string surgery rather than
     * `java.net.URI`: it must not throw on a malformed capture, because the
     * one place it is called is the error path.
     */
    fun redactUrl(url: String): String {
        val withoutFragmentOrQuery = url.substringBefore('#').substringBefore('?')
        val schemeEnd = withoutFragmentOrQuery.indexOf("://")
        if (schemeEnd < 0) return withoutFragmentOrQuery
        val afterScheme = withoutFragmentOrQuery.substring(schemeEnd + 3)
        val at = afterScheme.indexOf('@')
        if (at < 0) return withoutFragmentOrQuery
        val slash = afterScheme.indexOf('/')
        // An '@' after the first '/' belongs to the path, not to userinfo.
        if (slash in 0..<at) return withoutFragmentOrQuery
        return withoutFragmentOrQuery.substring(0, schemeEnd + 3) + afterScheme.substring(at + 1)
    }

    /**
     * Whether the URL carries a query string at all.
     *
     * Logged as a bare yes/no: it is the one fact about the signature that is
     * safe to record, and it is what settles whether the resolved URL is
     * pre-signed (query present) or expects an auth header.
     */
    fun hasQuery(url: String): Boolean = '?' in url.substringBefore('#')
}
