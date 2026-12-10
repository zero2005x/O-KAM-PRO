package com.okampro.replace.cloud

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.media.MediaScannerConnection
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.util.LruCache
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.util.UUID
import java.util.concurrent.TimeUnit
import kotlin.coroutines.coroutineContext

/** Signed URLs stay in memory; saving preserves the original JPEG bytes. */
class CloudPhotoStore {
    class Photo(val bytes: ByteArray, val bitmap: Bitmap)
    private val client = OkHttpClient.Builder().callTimeout(25, TimeUnit.SECONDS).build()
    private val requests = Semaphore(4)
    private val cache = object : LruCache<String, Photo>(12 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Photo) = value.bytes.size + value.bitmap.byteCount
    }

    suspend fun load(url: String): Photo = withContext(Dispatchers.IO) {
        cache.get(url)?.let { return@withContext it }
        requests.withPermit {
            coroutineContext.ensureActive()
            cache.get(url)?.let { return@withPermit it }
            require(url.startsWith("https://")) { "照片網址無效，請重新查詢" }
            val bytes = client.newCall(Request.Builder().url(url).build()).execute().use { response ->
                if (!response.isSuccessful) throw IOException("照片已過期或下載失敗（HTTP ${response.code}），請重新查詢")
                val source = response.body?.source() ?: throw IOException("照片內容為空")
                val limit = 4L * 1024 * 1024
                source.request(limit + 1)
                if (source.buffer.size > limit) throw IOException("照片檔案過大")
                source.readByteArray()
            }
            coroutineContext.ensureActive()
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            require(bounds.outMimeType == "image/jpeg" && bounds.outWidth in 1..4096 && bounds.outHeight in 1..4096) {
                "無法讀取 JPEG 照片"
            }
            val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: throw IOException("無法顯示照片")
            Photo(bytes, bitmap).also { cache.put(url, it) }
        }
    }

    suspend fun save(context: Context, photo: Photo): String = withContext(Dispatchers.IO) {
        val name = "OKAM_CLOUD_${UUID.randomUUID()}.jpg"
        if (Build.VERSION.SDK_INT >= 29) {
            val resolver = context.contentResolver
            val values = ContentValues().apply {
                put(MediaStore.Images.Media.DISPLAY_NAME, name)
                put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg")
                put(MediaStore.Images.Media.RELATIVE_PATH, "DCIM/O-KAM")
                put(MediaStore.Images.Media.IS_PENDING, 1)
                put(MediaStore.Images.Media.WIDTH, photo.bitmap.width)
                put(MediaStore.Images.Media.HEIGHT, photo.bitmap.height)
            }
            val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
                ?: throw IOException("無法建立相簿照片")
            try {
                val output = resolver.openOutputStream(uri) ?: throw IOException("無法寫入照片")
                output.use { it.write(photo.bytes) }
                check(resolver.update(uri, ContentValues().apply {
                    put(MediaStore.Images.Media.IS_PENDING, 0)
                }, null, null) == 1) { "無法完成照片儲存" }
            } catch (e: Exception) {
                resolver.delete(uri, null, null)
                throw e
            }
        } else {
            @Suppress("DEPRECATION")
            val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DCIM), "O-KAM")
            if (!dir.isDirectory && !dir.mkdirs()) throw IOException("無法建立相簿資料夾")
            val file = File(dir, name)
            try {
                file.writeBytes(photo.bytes)
                MediaScannerConnection.scanFile(context, arrayOf(file.absolutePath), arrayOf("image/jpeg"), null)
            } catch (e: Exception) { file.delete(); throw e }
        }
        "DCIM/O-KAM/$name"
    }
}
