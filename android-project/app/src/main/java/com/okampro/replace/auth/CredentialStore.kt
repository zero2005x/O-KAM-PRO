package com.okampro.replace.auth

import android.content.Context
import android.content.SharedPreferences
import android.util.Log
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

/**
 * Persisted account credentials for "remember me" / auto sign-in.
 *
 * Backed by [EncryptedSharedPreferences] (AES-256, key held in the Android
 * keystore). Keystore initialisation can fail on some OEM builds and after a
 * device restore, so a plain-preferences fallback keeps the app usable; the
 * fallback never stores the password, only the username, so a failure degrades
 * to "you have to type your password" rather than to plaintext-on-disk.
 */
class CredentialStore(context: Context) {

    companion object {
        private const val TAG = "CredentialStore"
        private const val FILE_SECURE = "okam_credentials"
        private const val FILE_PLAIN = "okam_prefs"

        private const val KEY_USERNAME = "username"
        private const val KEY_PASSWORD = "password"
        private const val KEY_REMEMBER = "remember"
    }

    /** True when the encrypted store is available; false when degraded. */
    val isEncrypted: Boolean

    private val prefs: SharedPreferences

    init {
        var encrypted: SharedPreferences? = null
        try {
            val masterKey = MasterKey.Builder(context)
                .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
                .build()
            encrypted = EncryptedSharedPreferences.create(
                context,
                FILE_SECURE,
                masterKey,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
        } catch (e: Exception) {
            Log.w(TAG, "encrypted store unavailable, falling back: ${e.message}")
        }
        isEncrypted = encrypted != null
        prefs = encrypted ?: context.getSharedPreferences(FILE_PLAIN, Context.MODE_PRIVATE)
    }

    var rememberMe: Boolean
        get() = prefs.getBoolean(KEY_REMEMBER, false)
        set(value) = prefs.edit().putBoolean(KEY_REMEMBER, value).apply()

    val username: String? get() = prefs.getString(KEY_USERNAME, null)

    /** Null when nothing is stored, or when the store is degraded. */
    val password: String? get() = if (isEncrypted) prefs.getString(KEY_PASSWORD, null) else null

    /** True when a full credential pair is available for silent sign-in. */
    val hasSession: Boolean get() = rememberMe && !username.isNullOrBlank() && !password.isNullOrBlank()

    fun save(username: String, password: String, remember: Boolean) {
        val edit = prefs.edit()
            .putBoolean(KEY_REMEMBER, remember)
            .putString(KEY_USERNAME, username)
        if (remember && isEncrypted) edit.putString(KEY_PASSWORD, password) else edit.remove(KEY_PASSWORD)
        edit.apply()
        if (remember && !isEncrypted) {
            Log.w(TAG, "remember-me kept username only: encrypted store unavailable")
        }
    }

    /** Forget the stored password (and the remember flag); keeps the username. */
    fun signOut() {
        prefs.edit().remove(KEY_PASSWORD).putBoolean(KEY_REMEMBER, false).apply()
    }
}
