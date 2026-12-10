package com.okampro.replace

import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.TextView
import androidx.recyclerview.widget.RecyclerView
import com.okampro.replace.cloud.CloudEvent
import com.okampro.replace.cloud.CloudPhotoStore
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class CloudEventAdapter(
    private val scope: CoroutineScope,
    private val photos: CloudPhotoStore,
    private val onOpen: (CloudEvent) -> Unit,
) : RecyclerView.Adapter<CloudEventAdapter.Holder>() {
    private var items = emptyList<CloudEvent>()
    private val timeFmt = SimpleDateFormat("HH:mm:ss", Locale.US)
    fun submit(list: List<CloudEvent>) { items = list; notifyDataSetChanged() }
    override fun getItemCount() = items.size
    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int) = Holder(
        LayoutInflater.from(parent.context).inflate(R.layout.item_cloud_event, parent, false),
    )
    override fun onBindViewHolder(holder: Holder, position: Int) {
        holder.job?.cancel()
        val event = items[position]
        val url = event.photoUrl
        holder.image.setImageDrawable(null)
        holder.title.text = if (event.epochSec > 0) timeFmt.format(Date(event.epochSec * 1000)) else "事件時間未知"
        holder.status.text = if (url.isBlank()) "此事件沒有照片" else "正在載入照片…"
        holder.itemView.setOnClickListener { if (url.isNotBlank()) onOpen(event) }
        holder.itemView.isEnabled = url.isNotBlank()
        holder.job = scope.launch {
            if (url.isBlank()) return@launch
            try {
                val photo = photos.load(url)
                holder.image.setImageBitmap(photo.bitmap)
                holder.status.text = "${photo.bitmap.width}×${photo.bitmap.height} · 快照"
            } catch (e: CancellationException) { throw e
            } catch (_: Exception) { holder.status.text = "照片載入失敗 · 點擊重試" }
        }
    }
    override fun onViewRecycled(holder: Holder) {
        holder.job?.cancel()
        holder.image.setImageDrawable(null)
        super.onViewRecycled(holder)
    }
    class Holder(view: View) : RecyclerView.ViewHolder(view) {
        val image: ImageView = view.findViewById(R.id.ivCover)
        val title: TextView = view.findViewById(R.id.tvLine1)
        val status: TextView = view.findViewById(R.id.tvLine2)
        var job: Job? = null
    }
}

val CloudEvent.photoUrl: String get() = coverUrl.takeUnless { it.isBlank() || it == "null" }
    ?: payloadCover?.takeUnless { it.isBlank() || it == "null" }.orEmpty()
