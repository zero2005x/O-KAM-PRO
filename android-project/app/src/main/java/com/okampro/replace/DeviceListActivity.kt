package com.okampro.replace

import android.content.Intent
import android.os.Bundle
import android.util.Log
import android.view.View
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import com.okampro.replace.auth.AuthRepository
import com.okampro.replace.databinding.ActivityDeviceListBinding
import com.okampro.replace.device.CameraDevice
import com.okampro.replace.device.DeviceAdapter
import com.okampro.replace.device.DeviceRepository
import com.okampro.replace.prefs.AppPreferences
import kotlinx.coroutines.launch

/**
 * The signed-in account's cameras. Tapping one stores it in [AppSession] and
 * opens the live monitor.
 */
class DeviceListActivity : AppCompatActivity() {

    companion object {
        private const val TAG = "DeviceList"
        private const val STATE_AUTO_OPEN_HANDLED = "auto_open_handled"
    }

    private lateinit var binding: ActivityDeviceListBinding
    private val auth by lazy { AuthRepository(this) }
    private val devices by lazy { DeviceRepository(this) }
    private val adapter = DeviceAdapter(::openDevice)

    /**
     * Set once this instance has auto-opened a camera, so returning from the live
     * view (which resumes this activity) does not immediately open it again.
     */
    private var autoOpenHandled = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityDeviceListBinding.inflate(layoutInflater)
        setContentView(binding.root)

        binding.toolbar.subtitle = null
        binding.swipeRefresh.setColorSchemeColors(getColor(R.color.ci_accent))
        binding.swipeRefresh.setProgressBackgroundColorSchemeColor(getColor(R.color.ci_surface))
        binding.toolbar.inflateMenu(R.menu.menu_device_list)
        binding.toolbar.setOnMenuItemClickListener { item ->
            when (item.itemId) {
                R.id.action_refresh -> { refresh(); true }
                R.id.action_sign_out -> { signOut(); true }
                else -> false
            }
        }

        binding.listDevices.layoutManager = LinearLayoutManager(this)
        binding.listDevices.adapter = adapter
        binding.swipeRefresh.setOnRefreshListener { refresh() }

        Log.i(TAG, "auto-open live view on launch = ${AppPreferences.autoOpenLiveView(this)}")
        // Carried across a rotation so a recreation is not treated as a launch.
        autoOpenHandled = savedInstanceState?.getBoolean(STATE_AUTO_OPEN_HANDLED) ?: false
        refresh()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putBoolean(STATE_AUTO_OPEN_HANDLED, autoOpenHandled)
        super.onSaveInstanceState(outState)
    }

    private fun refresh() {
        val username = auth.activeUsername
        val password = auth.activePassword
        if (username.isNullOrBlank() || password.isNullOrBlank()) {
            // No usable credentials in memory or store (e.g. "remember me" off
            // and the process was restarted) — sign in again.
            Log.i(TAG, "no active credentials for listing; returning to sign-in")
            signOut()
            return
        }
        binding.swipeRefresh.isRefreshing = true
        lifecycleScope.launch {
            when (val result = devices.listDevices(username, password)) {
                is DeviceRepository.Result.Success -> {
                    binding.swipeRefresh.isRefreshing = false
                    adapter.submitList(result.devices)
                    binding.tvEmpty.text = getString(R.string.devices_empty)
                    binding.tvEmpty.visibility =
                        if (result.devices.isEmpty()) View.VISIBLE else View.GONE
                    Log.i(TAG, "showing ${result.devices.size} device(s)")
                    maybeAutoOpenLiveView(result.devices)
                }
                is DeviceRepository.Result.Error -> {
                    binding.swipeRefresh.isRefreshing = false
                    binding.tvEmpty.text = "無法載入相機\n請確認網路後下拉重新整理"
                    binding.tvEmpty.visibility =
                        if (adapter.itemCount == 0) View.VISIBLE else View.GONE
                }
            }
        }
    }

    /**
     * Open the live view for the camera the user last used, if — and only if —
     * the launch setting is on.
     *
     * This *is* the "open the live view on launch" behaviour: the app starts on
     * this list, so with the setting off nothing here creates a P2P session and
     * the camera is left alone until the user taps a camera. With it on, the
     * remembered camera is preferred, then the first camera the cloud gave us a
     * P2P key for; a camera that cannot be connected to is never auto-opened,
     * because a failed automatic connection is exactly what the setting exists to
     * avoid.
     *
     * Runs at most once per instance, so pressing Back from the live view returns
     * to the list rather than bouncing straight back into the camera.
     */
    private fun maybeAutoOpenLiveView(devices: List<CameraDevice>) {
        if (autoOpenHandled) return
        if (!AppPreferences.autoOpenLiveView(this)) return
        if (devices.isEmpty()) return
        val remembered = AppPreferences.lastDeviceUid(this)
        val device = devices.firstOrNull { it.uid == remembered && it.connectable }
            ?: devices.firstOrNull { it.connectable }
        if (device == null) {
            Log.w(TAG, "auto-open live view is on, but no camera has a P2P key to connect with")
            return
        }
        autoOpenHandled = true
        Log.i(
            TAG,
            "auto-open live view: opening ${device.nickname} " +
                "(remembered=${device.uid == remembered})",
        )
        openDevice(device)
    }

    private fun openDevice(device: CameraDevice) {
        Log.i(TAG, "selected ${device.nickname} (${device.uidPreview})")
        AppSession.selectedDevice = device
        // Remembered for the "open the live view on launch" setting. Only the
        // identifier and the display name are stored; the P2P key is not, and is
        // re-resolved from the cloud on the next launch.
        AppPreferences.rememberDevice(this, device.uid, device.nickname)
        startActivity(Intent(this, MainActivity::class.java))
    }

    private fun signOut() {
        auth.signOut()
        // The remembered camera belonged to the account that just signed out.
        // The launch setting itself is a choice about this phone and is kept.
        AppPreferences.forgetDevice(this)
        startActivity(
            Intent(this, LoginActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP),
        )
        finish()
    }
}
