package com.okampro.replace.device

import android.content.res.ColorStateList
import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.ListAdapter
import androidx.recyclerview.widget.RecyclerView
import com.okampro.replace.databinding.ItemDeviceBinding

/** Renders [CameraDevice] cards and reports taps on connectable ones. */
class DeviceAdapter(
    private val onSelect: (CameraDevice) -> Unit,
) : ListAdapter<CameraDevice, DeviceAdapter.ViewHolder>(DIFF) {

    companion object {
        private const val COLOR_ONLINE = 0xFF164842.toInt()
        private const val COLOR_OFFLINE = 0xFF51303E.toInt()
        private const val COLOR_UNKNOWN = 0xFF283750.toInt()

        private val DIFF = object : DiffUtil.ItemCallback<CameraDevice>() {
            override fun areItemsTheSame(a: CameraDevice, b: CameraDevice) = a.uid == b.uid
            override fun areContentsTheSame(a: CameraDevice, b: CameraDevice) = a == b
        }
    }

    class ViewHolder(val binding: ItemDeviceBinding) : RecyclerView.ViewHolder(binding.root)

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int) = ViewHolder(
        ItemDeviceBinding.inflate(LayoutInflater.from(parent.context), parent, false),
    )

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        val device = getItem(position)
        val b = holder.binding

        b.tvName.text = device.nickname
        b.tvMeta.text = buildString {
            if (device.model.isNotEmpty()) append(device.model).append("  ")
            append(device.uidPreview)
            device.batteryPercent?.let { append("  ").append(it).append('%') }
        }

        // "Unknown" until the camera has actually been contacted — the cloud
        // listing does not carry reliable presence for every account shape, and
        // showing a confident "Online" we cannot back up would be a lie.
        val (label, colour) = when (device.online) {
            true -> "線上" to COLOR_ONLINE
            false -> "離線" to COLOR_OFFLINE
            null -> if (device.connectable) "待連線" to COLOR_UNKNOWN else "需授權" to COLOR_OFFLINE
        }
        b.tvStatus.text = label
        b.tvStatus.backgroundTintList = ColorStateList.valueOf(colour)

        b.root.alpha = if (device.connectable) 1f else 0.55f
        b.root.isEnabled = device.connectable
        b.root.setOnClickListener { if (device.connectable) onSelect(device) }
    }
}
