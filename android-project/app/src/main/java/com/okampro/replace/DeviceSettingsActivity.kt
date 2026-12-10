package com.okampro.replace

import android.os.Bundle
import android.util.Log
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.okampro.replace.databinding.ActivityDeviceSettingsBinding
import com.okampro.replace.prefs.AppPreferences
import com.okampro.replace.telemetry.DeviceTelemetry
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/** Detailed telemetry, Wi-Fi diagnostics, firmware info, and SD storage bar. */
class DeviceSettingsActivity : AppCompatActivity() {

    companion object {
        private const val TAG = "DeviceSettings"
    }

    private lateinit var binding: ActivityDeviceSettingsBinding

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityDeviceSettingsBinding.inflate(layoutInflater)
        setContentView(binding.root)
        Log.i(TAG, "DeviceSettingsActivity.onCreate")

        binding.toolbar.setNavigationOnClickListener { finish() }
        binding.btnRefresh.setOnClickListener { refresh() }
        setUpLaunchBehaviour()
        refresh()
    }

    /**
     * The launch-behaviour preference: whether starting CloudIris opens the live
     * view straight away.
     *
     * Off unless the user turns it on — see
     * [AppPreferences.DEFAULT_AUTO_OPEN_LIVE_VIEW]. The listener is attached
     * *after* the switch is seeded, so seeding it can never be mistaken for a user
     * change and written back.
     */
    private fun setUpLaunchBehaviour() {
        val enabled = AppPreferences.autoOpenLiveView(this)
        binding.switchAutoOpenLiveView.isChecked = enabled
        Log.i(TAG, "auto-open live view = $enabled (persisted)")
        binding.switchAutoOpenLiveView.setOnCheckedChangeListener { _, checked ->
            AppPreferences.setAutoOpenLiveView(this, checked)
            Log.i(TAG, "auto-open live view set to $checked by the user")
        }
    }

    /**
     * One line: is this camera on the same network as the phone?
     *
     * This is the part of the removed RTSP section that was ever useful, kept
     * at the cost of one line instead of a player screen and eight media3
     * artifacts.
     *
     * Deliberately not a ping. An Android app cannot send ICMP without root,
     * and `InetAddress.isReachable` falls back to TCP echo on port 7 -- which
     * nothing answers, so it reports "unreachable" for a camera sitting on the
     * same switch. What *can* be established is whether the address the camera
     * reports for itself shares a subnet with the phone's own address, and that
     * is the fact that decides whether a direct LAN connection is possible at
     * all. It is also what distinguishes "the camera is on another network" from
     * "the camera is here but offers nothing on this port".
     */
    private fun renderLan(t: DeviceTelemetry) {
        val camIp = t.raw["ip"]?.trim().orEmpty()
        if (camIp.isEmpty() || camIp == "0.0.0.0") {
            binding.tvLan.text = "區網：相機未回報自己的 IP（可能只在 P2P 中繼下）"
            return
        }
        val phone = localIpv4()
        if (phone == null) {
            binding.tvLan.text = "區網：相機回報 $camIp；手機目前沒有 Wi-Fi IPv4 位址"
            return
        }
        val mask = t.raw["mask"]?.trim().orEmpty()
        binding.tvLan.text = if (sameSubnet(camIp, phone, mask)) {
            "區網：相機 $camIp、手機 $phone —— 同一網段"
        } else {
            "區網：相機 $camIp、手機 $phone —— 不同網段，無法直連"
        }
    }

    /** The phone's own IPv4 on its Wi-Fi/LAN interface, or null. */
    private fun localIpv4(): String? = runCatching {
        java.net.NetworkInterface.getNetworkInterfaces().toList()
            .filter { it.isUp && !it.isLoopback && !it.isVirtual }
            .flatMap { it.inetAddresses.toList() }
            .filterIsInstance<java.net.Inet4Address>()
            .firstOrNull { it.isSiteLocalAddress }
            ?.hostAddress
    }.getOrNull()

    /**
     * Same subnet? Compares the masked network prefixes when the camera reports
     * a mask, and falls back to the usual /24 when it does not -- a wrong mask
     * would otherwise make two addresses on one wire look like two networks.
     */
    private fun sameSubnet(a: String, b: String, mask: String): Boolean = runCatching {
        fun toInt(s: String) = s.split(".").fold(0L) { acc, part ->
            (acc shl 8) or (part.toLongOrNull() ?: throw IllegalArgumentException(s))
        }
        val prefix = mask.takeIf { it.count { c -> c == '.' } == 3 }
            ?.let { toInt(it) } ?: 0xFFFFFF00L
        (toInt(a) and prefix) == (toInt(b) and prefix)
    }.getOrDefault(false)

    private fun refresh() {
        binding.btnRefresh.isEnabled = false
        binding.tvRefreshStatus.text = "正在更新裝置資訊…"
        lifecycleScope.launch {
            runCatching {
                withContext(Dispatchers.IO) { AppSession.telemetry.query() }
            }.onSuccess { t ->
                binding.tvBattery.text = t.batteryPercent?.let { "$it%" + if (t.charging == true) " · 充電中" else "" } ?: "尚未取得電量"
                fun size(mb: Long?) = mb?.let { "%.1f GB".format(it / 1024.0) } ?: "—"
                binding.tvStorage.text = "可用 ${size(t.sdFreeMb)} / 共 ${size(t.sdTotalMb)}"
                binding.tvRefreshStatus.text = if (t.batteryPercent == null && t.sdTotalMb == null && t.firmwareVersion == null) "尚未取得資訊 · 請確認相機連線" else "已更新 · ${AppSession.selectedDevice?.nickname ?: "相機"}"
                val sb = StringBuilder()

                sb.appendLine("Wi-Fi 訊號： ${t.wifiRssi?.let { "$it dBm" } ?: "—"}")

                sb.appendLine("韌體版本： ${t.firmwareVersion ?: "—"}")
                sb.appendLine("溫度： ${t.temperatureCelsius?.let { "$it °C" } ?: "—"}")
                sb.appendLine("型號： ${AppSession.selectedDevice?.model?.takeIf { it.isNotBlank() } ?: t.model?.takeIf { it != "0" } ?: "—"}")
                binding.tvTelemetry.text = sb.toString()
                renderLan(t)
                val frac = t.sdUsedFraction
                binding.sdStorageBar.progress = ((frac ?: 0f) * 100).toInt().coerceIn(0, 100)
            }.onFailure { Log.w(TAG, "refresh failed: ${it.message}"); binding.tvRefreshStatus.text = "更新失敗，請重新整理" }
            binding.btnRefresh.isEnabled = true
        }
    }
}
