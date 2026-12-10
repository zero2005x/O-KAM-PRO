package com.okampro.replace.prefs

import android.content.SharedPreferences
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The launch setting's default, and its persistence.
 *
 * The requirement this pins down is the one that is easy to get wrong: a user who
 * has never touched the switch — a fresh install, or an install upgraded from a
 * build that did not have the key — must get **off**, i.e. no live session at
 * launch. Reading the stored value through [AppPreferences.autoOpenLiveView] with
 * an empty preferences file is the closest thing to that user that a JVM test can
 * set up, and it is the actual code path the app uses.
 */
class AppPreferencesTest {

    @Test
    fun `an untouched preferences file means do not auto-open`() {
        val fresh = FakeSharedPreferences()
        assertFalse("a fresh install must not auto-open the live view", AppPreferences.autoOpenLiveView(fresh))
        assertFalse(AppPreferences.DEFAULT_AUTO_OPEN_LIVE_VIEW)
        assertFalse("an upgraded install has no key either", fresh.contains(AppPreferences.KEY_AUTO_OPEN_LIVE_VIEW))
    }

    @Test
    fun `the choice round-trips and persists`() {
        val store = FakeSharedPreferences()
        assertFalse(AppPreferences.autoOpenLiveView(store))

        store.edit().putBoolean(AppPreferences.KEY_AUTO_OPEN_LIVE_VIEW, true).apply()
        assertTrue("once the user turns it on it must stay on", AppPreferences.autoOpenLiveView(store))

        store.edit().putBoolean(AppPreferences.KEY_AUTO_OPEN_LIVE_VIEW, false).apply()
        assertFalse("and turning it back off must stick", AppPreferences.autoOpenLiveView(store))
    }

    @Test
    fun `the last camera is remembered without the key`() {
        val store = FakeSharedPreferences()
        assertNull(AppPreferences.lastDeviceUid(store))

        store.edit()
            .putString(AppPreferences.KEY_LAST_DEVICE_UID, "TEST-0000-0000")
            .putString(AppPreferences.KEY_LAST_DEVICE_NICKNAME, "door")
            .apply()

        assertEquals("TEST-0000-0000", store.getString(AppPreferences.KEY_LAST_DEVICE_UID, null))
        assertEquals("door", store.getString(AppPreferences.KEY_LAST_DEVICE_NICKNAME, null))
        assertNull("no P2P key is ever stored here", store.getString("password", null))
    }

    @Test
    fun `client_uuid is generated once and persisted across reads`() {
        val store = FakeSharedPreferences()
        assertFalse(store.contains(AppPreferences.KEY_CLIENT_UUID))

        val first = AppPreferences.clientUuid(store)
        val second = AppPreferences.clientUuid(store)

        assertEquals(36, first.length)
        assertEquals(first, second)
        assertEquals(first, store.getString(AppPreferences.KEY_CLIENT_UUID, null))
        assertEquals(first, java.util.UUID.fromString(first).toString())
    }

    @Test
    fun `existing client_uuid is preserved`() {
        val store = FakeSharedPreferences()
        val preset = "11111111-2222-4333-8444-555555555555"
        store.edit().putString(AppPreferences.KEY_CLIENT_UUID, preset).apply()

        assertEquals(preset, AppPreferences.clientUuid(store))
    }

    /**
     * Enough of [SharedPreferences] for the settings object: a map, plus an editor
     * that behaves like the real one for the operations the app performs.
     */
    private class FakeSharedPreferences : SharedPreferences {
        private val values = mutableMapOf<String, Any?>()

        override fun getAll(): MutableMap<String, *> = values.toMutableMap()

        override fun getString(key: String, defValue: String?): String? =
            if (values.containsKey(key)) values[key] as? String else defValue

        @Suppress("UNCHECKED_CAST")
        override fun getStringSet(key: String, defValues: MutableSet<String>?): MutableSet<String>? =
            if (values.containsKey(key)) values[key] as? MutableSet<String> else defValues

        override fun getInt(key: String, defValue: Int): Int =
            if (values.containsKey(key)) values[key] as? Int ?: defValue else defValue

        override fun getLong(key: String, defValue: Long): Long =
            if (values.containsKey(key)) values[key] as? Long ?: defValue else defValue

        override fun getFloat(key: String, defValue: Float): Float =
            if (values.containsKey(key)) values[key] as? Float ?: defValue else defValue

        override fun getBoolean(key: String, defValue: Boolean): Boolean =
            if (values.containsKey(key)) values[key] as? Boolean ?: defValue else defValue

        override fun contains(key: String): Boolean = values.containsKey(key)

        override fun edit(): SharedPreferences.Editor = FakeEditor()

        override fun registerOnSharedPreferenceChangeListener(
            listener: SharedPreferences.OnSharedPreferenceChangeListener?,
        ) = Unit

        override fun unregisterOnSharedPreferenceChangeListener(
            listener: SharedPreferences.OnSharedPreferenceChangeListener?,
        ) = Unit

        private inner class FakeEditor : SharedPreferences.Editor {
            private val pending = mutableMapOf<String, Any?>()
            private val removed = mutableSetOf<String>()
            private var cleared = false

            override fun putString(key: String, value: String?): SharedPreferences.Editor {
                pending[key] = value
                return this
            }

            override fun putStringSet(
                key: String,
                values: MutableSet<String>?,
            ): SharedPreferences.Editor {
                pending[key] = values
                return this
            }

            override fun putInt(key: String, value: Int): SharedPreferences.Editor {
                pending[key] = value
                return this
            }

            override fun putLong(key: String, value: Long): SharedPreferences.Editor {
                pending[key] = value
                return this
            }

            override fun putFloat(key: String, value: Float): SharedPreferences.Editor {
                pending[key] = value
                return this
            }

            override fun putBoolean(key: String, value: Boolean): SharedPreferences.Editor {
                pending[key] = value
                return this
            }

            override fun remove(key: String): SharedPreferences.Editor {
                removed += key
                return this
            }

            override fun clear(): SharedPreferences.Editor {
                cleared = true
                return this
            }

            override fun commit(): Boolean {
                apply()
                return true
            }

            override fun apply() {
                if (cleared) values.clear()
                removed.forEach { values.remove(it) }
                values.putAll(pending)
            }
        }
    }
}
