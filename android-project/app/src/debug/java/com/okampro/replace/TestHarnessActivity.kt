package com.okampro.replace

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.util.Log
import com.okampro.replace.device.CameraDevice

/** ADB entry point present only in debug APKs; production activities stay private. */
class TestHarnessActivity : Activity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handle(intent)
    }

    /**
     * ADB sends the next request while this activity is still in the task.
     *
     * `am start` then reports "intent has been delivered to currently running
     * top-most instance" and calls this instead of creating the activity again,
     * so a second `--es download` (or `--es play`, or a re-seed) silently did
     * nothing until the app was force-stopped. Measured 2026-09-19: the first
     * request after a cold start ran, every one after it was swallowed.
     */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handle(intent)
    }

    private fun handle(intent: Intent?) {
        if (intent == null) return
        val download = intent.getStringExtra(EXTRA_DOWNLOAD)
        if (download != null) {
            startActivity(
                Intent(this, PlaybackActivity::class.java)
                    .putExtra(EXTRA_DOWNLOAD, download)
                    .putExtra(EXTRA_SIZE, intent.getLongExtra(EXTRA_SIZE, 0L))
                    .putExtra(EXTRA_STEP, intent.getIntExtra(EXTRA_STEP, 1))
                    .putExtra(EXTRA_BUDGET, intent.getIntExtra(EXTRA_BUDGET, 0)),
            )
            Log.i(TAG, "forwarded download request")
            finish()
            return
        }

        // The SD screen's headless triggers (`test_mode`, `play`, `date`) live in
        // PlaybackActivity, which is not exported -- deliberately, so a release
        // build exposes nothing. Without this forwarding the SD screen could
        // only be driven by tapping the phone, which is how the replay defect
        // below stayed invisible: an empty replay and a correct one look the
        // same on a screenshot.
        val testMode = intent.getStringExtra(EXTRA_TEST_MODE)
        val play = intent.getStringExtra(EXTRA_PLAY)
        if (testMode != null || play != null) {
            val forward = Intent(this, PlaybackActivity::class.java)
            forward.putExtra(EXTRA_TEST_MODE, testMode)
            forward.putExtra(EXTRA_PLAY, play)
            forward.putExtra(EXTRA_DATE, intent.getStringExtra(EXTRA_DATE))
            startActivity(forward)
            Log.i(TAG, "forwarded playback request test_mode=$testMode play=$play")
            finish()
            return
        }

        val uid = intent.getStringExtra(EXTRA_UID).orEmpty()
        val password = intent.getStringExtra(EXTRA_PASSWORD).orEmpty()
        if (uid.isBlank() || password.isBlank()) {
            Log.e(TAG, "missing camera credentials")
            finish()
            return
        }

        AppSession.selectedDevice = CameraDevice(
            uid = uid,
            nickname = "ADB download test",
            password = password,
            model = "test",
            mode = "test",
        )
        Log.i(TAG, "seeded camera session for ${uid.take(4)}-****")
        startActivity(Intent(this, MainActivity::class.java))
        finish()
    }

    private companion object {
        const val TAG = "TestHarness"
        const val EXTRA_UID = "uid"
        const val EXTRA_PASSWORD = "pwd"
        const val EXTRA_DOWNLOAD = "download"
        const val EXTRA_SIZE = "size"
        const val EXTRA_STEP = "step"
        const val EXTRA_BUDGET = "budget"
        const val EXTRA_TEST_MODE = "test_mode"
        const val EXTRA_PLAY = "play"
        const val EXTRA_DATE = "date"
    }
}
