package com.okampro.replace.cloud

import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.util.Log
import java.io.File

/**
 * Pull frames out of a downloaded cloud clip, for face enrolment.
 *
 * Why this is worth having on its own
 * -----------------------------------
 * The cloud's event *photos* are 640x360, and that is not a resolution problem
 * that can be worked around: measured on this project's own gallery, two
 * 640x360 frames of the same person matched each other at 0.27, against 0.72 for
 * main-stream templates. Enrolling from them produces templates that match
 * nothing, including the person they came from.
 *
 * A five-second clip is a different proposition even at the same resolution,
 * because a person in front of a doorbell turns, leans and straightens up
 * within those seconds -- and the pose at the instant a single still was taken
 * decides whether the embedding is any good. Measured on the Pi: the same
 * person, same camera, one frame scored 0.463 (below the 0.55 match threshold,
 * so counted as a stranger) while a better-timed frame from the same event
 * scored 0.584. Frames are cheap; the choice among them is what matters.
 *
 * So this returns candidates and says what it knows about each one. It does not
 * decide which are usable -- that judgement belongs to the same quality gate the
 * rest of the app uses, so there is one definition of "usable" rather than two.
 *
 * API note: [MediaMetadataRetriever] is API 1, so this needs no dependency and
 * works across the app's whole minSdk 24 range.
 */
class CloudFrameExtractor {

    companion object {
        private const val TAG = "CloudFrames"

        /** Frames per second of clip to sample. A 5s clip yields ~10 candidates. */
        const val DEFAULT_SAMPLE_FPS = 2
    }

    /**
     * One extracted frame.
     *
     * @param timeMs position in the clip, so a caller can show or log where it
     *   came from and a human can find that moment again.
     * @param widthPx actual returned width; the retriever may not honour the
     *   requested size, so callers must read it rather than assume.
     */
    data class Frame(
        val bitmap: Bitmap,
        val timeMs: Long,
        val widthPx: Int,
        val heightPx: Int,
    ) {
        val pixels: Int get() = widthPx * heightPx
    }

    /**
     * Sample frames evenly across [video].
     *
     * Returns what it could get. A clip that yields nothing is a real outcome
     * (corrupt download, unsupported codec) and is reported by the empty list
     * rather than an exception, because the caller's next step -- telling the
     * user the clip produced no usable frames -- is the same either way.
     *
     * [maxFrames] bounds memory: each 640x360 ARGB_8888 frame is ~0.9 MB, and a
     * 5s clip at 2 fps is ten of them. The caller gets to decide the ceiling
     * instead of inheriting one.
     */
    fun extract(video: File, sampleFps: Int = DEFAULT_SAMPLE_FPS,
                maxFrames: Int = 20): List<Frame> {
        if (!video.isFile || video.length() == 0L) {
            Log.w(TAG, "no such video or empty: ${video.name}")
            return emptyList()
        }

        val retriever = MediaMetadataRetriever()
        try {
            retriever.setDataSource(video.absolutePath)
            val durationMs = retriever
                .extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)
                ?.toLongOrNull()
                ?: 0L
            if (durationMs <= 0L) {
                // A clip with no readable duration still usually has a frame at
                // zero; better to return that than nothing.
                Log.w(TAG, "clip reports no duration; trying a single frame at 0")
                return listOfNotNull(frameAt(retriever, 0L))
            }

            val stepMs = (1000L / sampleFps.coerceAtLeast(1)).coerceAtLeast(1L)
            val out = mutableListOf<Frame>()
            var t = 0L
            while (t < durationMs && out.size < maxFrames) {
                // OPTION_CLOSEST_SYNC returns key frames only, which for a 5s
                // clip can mean one or two frames total -- useless for picking a
                // better pose. OPTION_CLOSEST decodes to the requested time and
                // is the point of this class.
                frameAt(retriever, t)?.let { out += it }
                t += stepMs
            }
            Log.i(TAG, "extracted ${out.size} frame(s) from ${video.name} " +
                "(${durationMs}ms, ${sampleFps}fps request)")
            return out
        } catch (e: Exception) {
            Log.w(TAG, "frame extraction failed for ${video.name}: " +
                "${e.javaClass.simpleName}: ${e.message}")
            return emptyList()
        } finally {
            runCatching { retriever.release() }
        }
    }

    private fun frameAt(retriever: MediaMetadataRetriever, timeMs: Long): Frame? {
        val bmp = runCatching {
            retriever.getFrameAtTime(timeMs * 1000L,
                MediaMetadataRetriever.OPTION_CLOSEST)
        }.getOrNull() ?: return null
        return Frame(bmp, timeMs, bmp.width, bmp.height)
    }
}
