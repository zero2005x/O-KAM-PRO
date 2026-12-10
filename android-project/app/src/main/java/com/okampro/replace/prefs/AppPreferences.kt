package com.okampro.replace.prefs

import android.content.Context
import android.content.SharedPreferences
import java.util.UUID

/**
 * Small, user-visible app settings that are not credentials.
 *
 * Deliberately plain `SharedPreferences` rather than the encrypted store in
 * `com.okampro.replace.auth`: nothing here is secret. The only device-related
 * values kept are the identifier of the camera the user last opened and its
 * display name, so the "open live view on launch" setting knows *which* camera
 * to open; the P2P key is never written here and is re-resolved from the cloud
 * on every launch.
 *
 * Every default is the value a fresh install must have, and it is the value an
 * install upgraded from a build that had no such key gets too — `getBoolean`
 * with a default cannot tell the two apart, which is exactly the required
 * behaviour for [DEFAULT_AUTO_OPEN_LIVE_VIEW].
 */
object AppPreferences {

    /** Preferences file name; separate from the credential stores. */
    const val FILE = "okam_settings"

    const val KEY_AUTO_OPEN_LIVE_VIEW = "auto_open_live_view"
    const val KEY_LAST_DEVICE_UID = "last_device_uid"
    const val KEY_LAST_DEVICE_NICKNAME = "last_device_nickname"
    const val KEY_CLIENT_UUID = "client_uuid"

    /**
     * Whether launching the app opens the live view immediately.
     *
     * **Off.** The camera is battery powered: every live session it did not ask
     * for costs power and bandwidth, and an automatic connection that fails at
     * launch is a failure the user did not ask for either. Off means the app
     * opens on the camera list and creates no P2P session until the user picks a
     * camera.
     */
    const val DEFAULT_AUTO_OPEN_LIVE_VIEW = false

    fun prefs(context: Context): SharedPreferences =
        context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    /**
     * The launch behaviour, read from [prefs].
     *
     * Split from the [Context] overload so the default can be asserted without
     * an Android runtime: an absent key must read as
     * [DEFAULT_AUTO_OPEN_LIVE_VIEW].
     */
    @JvmStatic
    fun autoOpenLiveView(prefs: SharedPreferences): Boolean =
        prefs.getBoolean(KEY_AUTO_OPEN_LIVE_VIEW, DEFAULT_AUTO_OPEN_LIVE_VIEW)

    fun autoOpenLiveView(context: Context): Boolean = autoOpenLiveView(prefs(context))

    fun setAutoOpenLiveView(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_AUTO_OPEN_LIVE_VIEW, enabled).apply()
    }

    /** Identifier of the camera the user last opened, or null. */
    @JvmStatic
    fun lastDeviceUid(prefs: SharedPreferences): String? =
        prefs.getString(KEY_LAST_DEVICE_UID, null)

    fun lastDeviceUid(context: Context): String? = lastDeviceUid(prefs(context))

    @JvmStatic
    fun lastDeviceNickname(prefs: SharedPreferences): String? =
        prefs.getString(KEY_LAST_DEVICE_NICKNAME, null)

    fun lastDeviceNickname(context: Context): String? = lastDeviceNickname(prefs(context))

    fun rememberDevice(context: Context, uid: String, nickname: String) {
        prefs(context).edit()
            .putString(KEY_LAST_DEVICE_UID, uid)
            .putString(KEY_LAST_DEVICE_NICKNAME, nickname)
            .apply()
    }

    /**
     * Forget the last camera without touching the launch setting: signing out
     * ends the account session, but "open the live view on launch" is a choice
     * about this phone and survives it.
     */
    fun forgetDevice(context: Context) {
        prefs(context).edit()
            .remove(KEY_LAST_DEVICE_UID)
            .remove(KEY_LAST_DEVICE_NICKNAME)
            .apply()
    }

    /**
     * Stable per-install `client_uuid` required by the Eye4 gateway
     * (`/user/login/auto`). Not a secret credential — generated once as a
     * random UUIDv4 and persisted in plain preferences so it survives restarts
     * and Android Keystore degradation.
     */
    @JvmStatic
    fun clientUuid(prefs: SharedPreferences): String = synchronized(this) {
        val existing = prefs.getString(KEY_CLIENT_UUID, null)?.trim()
        if (!existing.isNullOrEmpty()) return existing
        val generated = UUID.randomUUID().toString()
        prefs.edit().putString(KEY_CLIENT_UUID, generated).apply()
        generated
    }

    fun clientUuid(context: Context): String = clientUuid(prefs(context))
}
