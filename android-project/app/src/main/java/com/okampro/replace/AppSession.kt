package com.okampro.replace

import com.okampro.replace.audio.AudioEngine
import com.okampro.replace.p2p.P2PClient
import com.okampro.replace.sdcard.SdMediaRepository
import com.okampro.replace.telemetry.DeviceTelemetryManager

/**
 * Process-wide singletons shared across activities. The P2P session is kept
 * open for the app's lifetime so activities can attach to the same camera.
 */
object AppSession {
    val client = P2PClient()
    val telemetry: DeviceTelemetryManager by lazy { DeviceTelemetryManager(client) }
    val sdMedia: SdMediaRepository by lazy { SdMediaRepository(client) }
    val audio: AudioEngine by lazy { AudioEngine() }

    /**
     * The camera the user picked in the device list.
     *
     * MainActivity reads its UID and P2P password from here rather than from
     * intent extras, so the live screen carries no credentials across the
     * activity boundary and needs no ADB injection to start.
     */
    @Volatile
    var selectedDevice: com.okampro.replace.device.CameraDevice? = null

    /** Signed-in account name, for the device list's app bar. */
    @Volatile
    var accountName: String? = null

    /**
     * Process-lifetime password for the active sign-in session.
     *
     * Held in memory only (never written to disk or intent extras) so users who
     * leave "remember me" unchecked — or run on a device where Android Keystore
     * / EncryptedSharedPreferences is unavailable — can still enumerate devices
     * and load cloud events instead of being bounced back to [LoginActivity].
     */
    @Volatile
    var sessionPassword: String? = null

    /** Most recent Eye4 cloud/gateway session obtained in this process. */
    @Volatile
    var cloudSession: com.okampro.replace.cloud.Eye4Api.Session? = null

    fun setAccountSession(username: String, password: String) {
        accountName = username
        sessionPassword = password
    }

    /** Clear all in-memory account & selected-camera state on sign-out. */
    fun clearAccountSession() {
        selectedDevice = null
        accountName = null
        sessionPassword = null
        cloudSession = null
    }

    /**
     * Stream arbitration: PlaybackActivity clears this while it owns channel 1
     * for SD playback, so MainActivity's keep-alive loop stops refreshing the
     * live stream.
     */
    val liveStreamingEnabled = java.util.concurrent.atomic.AtomicBoolean(true)
}
