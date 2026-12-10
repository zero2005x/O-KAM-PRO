package com.okampro.replace.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import com.okampro.replace.MainActivity
import com.okampro.replace.R

/**
 * Keeps the P2P session alive across screen-off by running in the foreground
 * with a partial wakelock. MIUI/HyperOS aggressively kills background apps,
 * so the live stream + any in-flight download must hold this service open.
 */
class P2PConnectionService : Service() {

    companion object {
        private const val TAG = "P2PConnService"
        private const val CHANNEL_ID = "p2p_connection"
        private const val NOTIFICATION_ID = 1
        private const val WAKE_TAG = "okampro:p2p"

        //: How long the wakelock may be held without being renewed.
        private const val WAKE_TIMEOUT_MS = 15 * 60 * 1000L
        //: Renew well before the timeout, so a slow main thread cannot let it
        //: lapse in the middle of a session.
        private const val WAKE_RENEW_MS = 5 * 60 * 1000L

        fun start(context: Context) {
            val intent = Intent(context, P2PConnectionService::class.java)
            if (Build.VERSION.SDK_INT >= 26) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, P2PConnectionService::class.java))
        }
    }

    private var wakeLock: PowerManager.WakeLock? = null
    private val main = Handler(Looper.getMainLooper())

    /**
     * Push the wakelock's expiry out while the service is alive.
     *
     * `acquire(timeout)` on an already-held lock replaces the pending release,
     * so this is a renewal rather than a second lock. Without a renewal the
     * timeout would fire mid-session and the stream would stall the moment the
     * CPU slept -- the timeout is a safety net, not a session limit.
     */
    private val renewWakeLock = object : Runnable {
        override fun run() {
            wakeLock?.let { if (it.isHeld) it.acquire(WAKE_TIMEOUT_MS) }
            main.postDelayed(this, WAKE_RENEW_MS)
        }
    }

    override fun onCreate() {
        super.onCreate()
        Log.i(TAG, "onCreate")
        createChannel()
        startForegroundCompat(buildNotification("Connecting…"))
        acquireWakeLock()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        Log.i(TAG, "onStartCommand")
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(
                CHANNEL_ID, "P2P Connection", NotificationManager.IMPORTANCE_LOW,
            ).apply { description = "Keeps the camera session alive" }
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    private fun startForegroundCompat(notification: Notification) {
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK or ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun buildNotification(text: String): Notification {
        val pi = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val builder = if (Build.VERSION.SDK_INT >= 26) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setContentTitle(getString(R.string.app_name))
            .setContentText(text)
            .setSmallIcon(R.drawable.ic_cloudiris_notification)
            .setContentIntent(pi)
            .setOngoing(true)
            .build()
    }

    private fun acquireWakeLock() {
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, WAKE_TAG).apply {
            setReferenceCounted(false)
            // With a timeout, so a wakelock cannot outlive its reason for
            // existing. onDestroy releases it, but onDestroy is not guaranteed:
            // this service exists precisely because MIUI kills background apps,
            // and a kill -- or a crash elsewhere in the process -- takes the
            // release path with it. Without a timeout the CPU stays awake until
            // the user notices the battery. The renewal above keeps an active
            // session from being cut short.
            acquire(WAKE_TIMEOUT_MS)
        }
        main.postDelayed(renewWakeLock, WAKE_RENEW_MS)
        Log.i(TAG, "PARTIAL_WAKE_LOCK acquired for ${WAKE_TIMEOUT_MS / 1000}s: "
                + "${wakeLock?.isHeld}")
    }

    fun updateStatus(text: String) {
        try {
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, buildNotification(text))
        } catch (e: Exception) {
            Log.w(TAG, "notify failed: ${e.message}")
        }
    }

    override fun onDestroy() {
        Log.i(TAG, "onDestroy; releasing wakelock + closing session")
        main.removeCallbacks(renewWakeLock)
        wakeLock?.let { if (it.isHeld) it.release() }
        wakeLock = null
        com.okampro.replace.AppSession.client.fullClose()
        super.onDestroy()
    }
}
