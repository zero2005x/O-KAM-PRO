package com.okampro.replace

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.util.Log
import android.view.WindowManager
import androidx.annotation.OptIn
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.isVisible
import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.Tracks
import androidx.media3.common.VideoSize
import androidx.media3.common.util.UnstableApi
import androidx.media3.datasource.HttpDataSource
import androidx.media3.exoplayer.DecoderReuseEvaluation
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.exoplayer.analytics.AnalyticsListener
import com.okampro.replace.cloud.CloudContainerHint
import com.okampro.replace.cloud.CloudFailureStage
import com.okampro.replace.cloud.CloudPlaybackDiagnostics
import com.okampro.replace.databinding.ActivityCloudVideoBinding

/**
 * Plays one cloud event clip.
 *
 * The vendor's cloud serves these as **HLS**, which is why the build carries
 * `media3-exoplayer-hls`: the base player cannot open a playlist on its own.
 * The timeline and the playable URL come from separate endpoints, the usual
 * shape when the URL is signed and short-lived, so the URL is resolved per clip
 * rather than stored.
 *
 * Two things this screen must never do again
 * -----------------------------------------
 * 1. **Hide a failure.** The status line used to be visible only while the
 *    player was buffering, so `STATE_IDLE` cleared it. A player that has just
 *    failed is *in* `STATE_IDLE`, and media3 dispatches `onPlayerError` before
 *    the state change (verified in `ExoPlayerImpl.updatePlaybackInfo` of
 *    media3 1.4.1: the error events are queued ahead of the playback-state
 *    event, and `ListenerSet` runs its queue in order). The message was
 *    therefore written and then wiped in the same batch, leaving an empty
 *    surface with no explanation. A terminal message is now sticky.
 * 2. **Stall silently.** A playlist that never yields a segment keeps the
 *    player in `STATE_BUFFERING` and produces no callback that says so. The
 *    watchdog turns that into a message.
 *
 * What it deliberately does *not* do is decide the container or attach
 * credentials. No `/UCS/video` response has ever been captured, so the resolved
 * URL's shape is unknown; [CloudPlaybackDiagnostics] reads only what the path
 * declares and says so in the log, and the request carries no header beyond
 * what the URL itself carries (see the class note on the repository).
 *
 * `@OptIn(UnstableApi::class)` is the documented handling for media3's
 * `@UnstableApi` markers; opting in states a knowing choice at a small, isolated
 * call site. It is not a suppression -- if media3 changes the signature this
 * file stops compiling.
 */
@OptIn(UnstableApi::class)
class CloudVideoPlayerActivity : AppCompatActivity() {

    companion object {
        private const val TAG = "CloudVideoPlayer"

        const val EXTRA_URL = "video_url"
        const val EXTRA_TITLE = "video_title"

        /**
         * How long the screen may sit on "loading" with no rendered frame
         * before it says so.
         *
         * Cloud clips are a few seconds long; a manifest that has not produced a
         * frame in thirty is not going to. The point is not the exact number --
         * it is that a stall ends in a sentence instead of an empty surface.
         */
        const val LOAD_BUDGET_MS = 30_000L

        fun intent(context: Context, url: String, title: String): Intent =
            Intent(context, CloudVideoPlayerActivity::class.java)
                .putExtra(EXTRA_URL, url)
                .putExtra(EXTRA_TITLE, title)
    }

    private lateinit var binding: ActivityCloudVideoBinding
    private var player: ExoPlayer? = null

    /**
     * Set once a message describes a final state. Nothing may hide it
     * afterwards -- that is the whole point of the field.
     */
    private var terminalMessage: String? = null

    /** Set by `onRenderedFirstFrame`, i.e. when there is really a picture. */
    private var firstFrameRendered = false

    private val handler = Handler(Looper.getMainLooper())
    private val stallCheck = Runnable { onLoadBudgetExpired() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityCloudVideoBinding.inflate(layoutInflater)
        setContentView(binding.root)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        val url = intent.getStringExtra(EXTRA_URL).orEmpty()
        binding.toolbar.title = intent.getStringExtra(EXTRA_TITLE) ?: "雲端影片"
        binding.toolbar.setNavigationOnClickListener { finish() }
        if (url.isEmpty()) {
            Log.e(TAG, "no url supplied")
            finish()
            return
        }
        binding.tvStatus.text = CloudPlaybackDiagnostics.redactUrl(url)
    }

    override fun onStart() {
        super.onStart()
        play(intent.getStringExtra(EXTRA_URL).orEmpty())
    }

    override fun onStop() {
        super.onStop()
        handler.removeCallbacks(stallCheck)
        binding.playerView.player = null
        player?.release()
        player = null
    }

    private fun play(url: String) {
        // onStart can run again after onStop (returning from the background),
        // and play() builds a new player each time: per-play state must not
        // survive into the next attempt, or a previous failure would mask the
        // new one's messages.
        terminalMessage = null
        firstFrameRendered = false
        handler.removeCallbacks(stallCheck)

        val container = CloudPlaybackDiagnostics.containerHintFor(url)
        Log.i(
            TAG,
            "prepare url=${CloudPlaybackDiagnostics.redactUrl(url)} " +
                "hasQuery=${CloudPlaybackDiagnostics.hasQuery(url)} container=$container",
        )

        val exo = ExoPlayer.Builder(this).build()
        exo.addListener(object : Player.Listener {
            override fun onPlaybackStateChanged(state: Int) {
                // A terminal message is never cleared here: STATE_IDLE is both
                // "nothing has been prepared yet" and "the player just failed".
                if (terminalMessage != null) return
                when (state) {
                    Player.STATE_BUFFERING -> setStatus("載入中…")
                    Player.STATE_ENDED -> setStatus("播放結束")
                    // READY is not proof of a picture; onRenderedFirstFrame is.
                    else -> Unit
                }
            }

            override fun onRenderedFirstFrame() {
                firstFrameRendered = true
                handler.removeCallbacks(stallCheck)
                Log.i(TAG, "first frame rendered")
                if (terminalMessage == null) hideStatus()
            }

            override fun onVideoSizeChanged(videoSize: VideoSize) {
                Log.i(TAG, "video size ${videoSize.width}x${videoSize.height}")
            }

            override fun onTracksChanged(tracks: Tracks) {
                logTracks(tracks)
                // A playlist can resolve, load and report READY while carrying
                // no video at all. Saying so beats an empty surface.
                if (terminalMessage == null && !tracks.isEmpty() &&
                    !tracks.containsType(C.TRACK_TYPE_VIDEO)
                ) {
                    failWith("這段影片沒有影像軌\n${hostOf(url)}")
                }
            }

            override fun onPlayerError(error: PlaybackException) {
                val stage = CloudPlaybackDiagnostics.stageOf(error.errorCode)
                Log.w(
                    TAG,
                    "playback failed stage=$stage [${error.errorCodeName}] " +
                        "on ${CloudPlaybackDiagnostics.redactUrl(url)}: ${error.message}",
                )
                failWith(messageFor(stage, error.errorCodeName, url))
            }
        })

        exo.addAnalyticsListener(object : AnalyticsListener {
            override fun onLoadError(
                eventTime: AnalyticsListener.EventTime,
                loadEventInfo: androidx.media3.exoplayer.source.LoadEventInfo,
                mediaLoadData: androidx.media3.exoplayer.source.MediaLoadData,
                error: java.io.IOException,
                wasCanceled: Boolean,
            ) {
                // The one place the HTTP status and the server's own
                // Content-Type are both visible. Both are needed to tell "the
                // URL needs a credential" from "the URL returned HTML".
                val http = error as? HttpDataSource.InvalidResponseCodeException
                val contentType = http?.headerFields?.entries
                    ?.firstOrNull { it.key.equals("Content-Type", ignoreCase = true) }
                    ?.value?.firstOrNull()
                Log.w(
                    TAG,
                    "load failed type=${mediaLoadData.dataType} " +
                        "dataType=${mediaLoadData.trackType} " +
                        "url=${CloudPlaybackDiagnostics.redactUrl(loadEventInfo.uri.toString())} " +
                        "http=${http?.responseCode ?: "-"} contentType=${contentType ?: "-"} " +
                        "bodyBytes=${http?.responseBody?.size ?: 0} " +
                        "error=${error.javaClass.simpleName}",
                )
            }

            override fun onLoadCompleted(
                eventTime: AnalyticsListener.EventTime,
                loadEventInfo: androidx.media3.exoplayer.source.LoadEventInfo,
                mediaLoadData: androidx.media3.exoplayer.source.MediaLoadData,
            ) {
                // Manifests only: one line per playlist fetch, not per segment.
                if (mediaLoadData.dataType != C.DATA_TYPE_MANIFEST) return
                val contentType = loadEventInfo.responseHeaders.entries
                    .firstOrNull { it.key.equals("Content-Type", ignoreCase = true) }
                    ?.value?.firstOrNull()
                Log.i(
                    TAG,
                    "manifest loaded url=${CloudPlaybackDiagnostics.redactUrl(loadEventInfo.uri.toString())} " +
                        "contentType=${contentType ?: "-"} bytes=${loadEventInfo.bytesLoaded} " +
                        "status=ok",
                )
            }

            override fun onVideoInputFormatChanged(
                eventTime: AnalyticsListener.EventTime,
                format: Format,
                decoderReuseEvaluation: DecoderReuseEvaluation?,
            ) {
                Log.i(
                    TAG,
                    "video format mime=${format.sampleMimeType} ${format.width}x${format.height} " +
                        "codecs=${format.codecs ?: "-"}",
                )
            }

            override fun onVideoDecoderInitialized(
                eventTime: AnalyticsListener.EventTime,
                decoderName: String,
                initializedTimestampMs: Long,
                initializationDurationMs: Long,
            ) {
                Log.i(TAG, "video decoder=$decoderName")
            }
        })

        binding.playerView.player = exo
        player = exo

        // HlsMediaSource is selected by the factory from the URI, and for a
        // playlist that inference reads the path's extension. Passing the MIME
        // type when the path declares one makes the choice the same one the log
        // reports; when it does not, no MIME type is set and media3 sniffs,
        // which is what happened before and is the honest answer for an
        // uncaptured URL shape.
        val item = MediaItem.Builder().setUri(url).apply {
            if (container == CloudContainerHint.HLS) setMimeType(MimeTypes.APPLICATION_M3U8)
        }.build()
        exo.setMediaItem(item)
        exo.prepare()
        exo.playWhenReady = true

        handler.postDelayed(stallCheck, LOAD_BUDGET_MS)
    }

    private fun logTracks(tracks: Tracks) {
        for (group in tracks.groups) {
            for (i in 0 until group.length) {
                val format = group.getTrackFormat(i)
                Log.i(
                    TAG,
                    "track type=${group.type} selected=${group.isSelected} " +
                        "supported=${group.isTrackSupported(i)} mime=${format.sampleMimeType} " +
                        "codecs=${format.codecs ?: "-"} ${format.width}x${format.height}",
                )
            }
        }
    }

    /**
     * The player never produced a picture inside its budget and did not raise an
     * error either -- the classic shape of a playlist that reloads forever.
     */
    private fun onLoadBudgetExpired() {
        if (firstFrameRendered || terminalMessage != null) return
        Log.w(TAG, "no frame and no error after ${LOAD_BUDGET_MS}ms; reporting a stall")
        failWith("載入超時：${LOAD_BUDGET_MS / 1000} 秒內沒有畫面\n${hostOf(currentUrl())}")
    }

    private fun currentUrl(): String = intent.getStringExtra(EXTRA_URL).orEmpty()

    private fun messageFor(stage: CloudFailureStage, codeName: String, url: String): String =
        when (stage) {
            CloudFailureStage.LOAD ->
                "無法載入影片（$codeName）\n請確認網路後重試\n${hostOf(url)}"
            CloudFailureStage.DECODE ->
                "影片已載入，但無法解碼（$codeName）\n可能是這台裝置不支援此編碼格式"
            CloudFailureStage.OTHER ->
                "無法播放（$codeName）\n${hostOf(url)}"
        }

    private fun setStatus(message: String) {
        binding.tvStatus.isVisible = true
        binding.tvStatus.text = message
    }

    /** Show a message that describes a final state and may not be replaced. */
    private fun failWith(message: String) {
        handler.removeCallbacks(stallCheck)
        terminalMessage = message
        setStatus(message)
    }

    private fun hideStatus() {
        binding.tvStatus.isVisible = false
    }

    /** Host only: enough to identify the endpoint, never the signed path. */
    private fun hostOf(url: String): String {
        val redacted = CloudPlaybackDiagnostics.redactUrl(url)
        val schemeEnd = redacted.indexOf("://")
        val afterScheme = if (schemeEnd < 0) redacted else redacted.substring(schemeEnd + 3)
        return afterScheme.substringBefore('/').ifEmpty { "-" }
    }
}
