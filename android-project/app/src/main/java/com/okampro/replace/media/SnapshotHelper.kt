package com.okampro.replace.media

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.util.Log
import android.view.PixelCopy
import android.view.SurfaceView
import java.io.OutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Captures the current decoded frame from a SurfaceView and exports it as a
 * JPEG to DCIM/O-KAM via MediaStore.
 */
object SnapshotHelper {

    private const val TAG = "Snapshot"
    private const val QUALITY = 92

    /** Asynchronously capture [view]'s surface; [onResult] receives the saved path (or null). */
    fun capture(context: Context, view: SurfaceView, onResult: (String?) -> Unit) {
        val width = view.width
        val height = view.height
        if (width <= 0 || height <= 0) {
            Log.w(TAG, "surface has no size yet")
            onResult(null)
            return
        }
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        try {
            PixelCopy.request(view.holder.surface, bitmap, { result ->
                if (result == PixelCopy.SUCCESS) {
                    val path = saveJpeg(context, bitmap)
                    bitmap.recycle()
                    onResult(path)
                } else {
                    Log.w(TAG, "PixelCopy result=$result")
                    bitmap.recycle()
                    onResult(null)
                }
            }, Handler(Looper.getMainLooper()))
        } catch (e: Exception) {
            Log.w(TAG, "capture failed: ${e.message}")
            bitmap.recycle()
            onResult(null)
        }
    }

    private fun saveJpeg(context: Context, bitmap: Bitmap): String? {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
        val displayName = "OKAM_$stamp.jpg"
        val values = ContentValues().apply {
            put(MediaStore.Images.Media.DISPLAY_NAME, displayName)
            put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg")
            if (Build.VERSION.SDK_INT >= 29) {
                put(MediaStore.Images.Media.RELATIVE_PATH, "DCIM/O-KAM")
                put(MediaStore.Images.Media.IS_PENDING, 1)
            }
        }
        val resolver = context.contentResolver
        val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
            ?: return null
        return try {
            resolver.openOutputStream(uri)?.use { out: OutputStream ->
                bitmap.compress(Bitmap.CompressFormat.JPEG, QUALITY, out)
            }
            if (Build.VERSION.SDK_INT >= 29) {
                resolver.update(uri, ContentValues().apply { put(MediaStore.Images.Media.IS_PENDING, 0) }, null, null)
            }
            Log.i(TAG, "snapshot saved: $displayName")
            displayName
        } catch (e: Exception) {
            Log.w(TAG, "save failed: ${e.message}")
            null
        }
    }
}
