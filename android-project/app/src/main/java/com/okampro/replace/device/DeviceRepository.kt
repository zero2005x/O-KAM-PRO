package com.okampro.replace.device

import android.content.Context
import android.util.Log
import com.okampro.replace.cloud.Eye4Api
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException

/**
 * One camera as shown in the device list.
 *
 * [online] is only known once the camera has been contacted; the cloud listing
 * does not carry a reliable presence flag for every account shape, so it starts
 * as `null` ("unknown") rather than defaulting to offline and lying about it.
 */
data class CameraDevice(
    val uid: String,
    val nickname: String,
    val password: String,
    val model: String,
    val mode: String,
    val online: Boolean? = null,
    val batteryPercent: Int? = null,
) {
    /** First and last few characters only — the full UID is a credential. */
    val uidPreview: String
        get() = if (uid.length > 10) "${uid.take(4)}…${uid.takeLast(4)}" else uid

    /** A camera is usable when the cloud gave us a P2P password to connect with. */
    val connectable: Boolean get() = password.isNotEmpty()
}

/** Enumerates the signed-in account's cameras. */
class DeviceRepository(
    private val api: Eye4Api = Eye4Api(),
) {
    constructor(context: Context) : this(Eye4Api(context.applicationContext))

    companion object {
        private const val TAG = "DeviceRepository"
    }

    sealed class Result {
        data class Success(val devices: List<CameraDevice>) : Result()
        data class Error(val message: String) : Result()
    }

    suspend fun listDevices(username: String, password: String): Result =
        withContext(Dispatchers.IO) {
            try {
                val devices = api.listDevices(username, password).map {
                    CameraDevice(
                        uid = it.uid,
                        nickname = it.nickname,
                        password = it.password,
                        model = it.model,
                        mode = it.mode,
                    )
                }
                Log.i(TAG, "enumerated ${devices.size} device(s)")
                Result.Success(devices)
            } catch (e: IOException) {
                Log.w(TAG, "device list network failure: ${e.message}")
                Result.Error("Cannot reach the O-KAM cloud")
            } catch (e: Exception) {
                Log.w(TAG, "device list failed: ${e.message}")
                Result.Error(e.message ?: "Could not load devices")
            }
        }
}
