package com.okampro.replace.telemetry

/** Typed snapshot of camera health metrics parsed from CGI responses. */
data class DeviceTelemetry(
    val batteryPercent: Int? = null,
    val charging: Boolean? = null,
    val solarCharging: Boolean? = null,
    val wifiRssi: Int? = null,
    val networkMode: String? = null,
    val sdTotalMb: Long? = null,
    val sdFreeMb: Long? = null,
    val sdStatus: String? = null,
    val firmwareVersion: String? = null,
    val temperatureCelsius: Float? = null,
    val model: String? = null,
    val raw: Map<String, String> = emptyMap(),
) {
    val sdUsedMb: Long?
        get() = if (sdTotalMb != null && sdFreeMb != null) sdTotalMb - sdFreeMb else null

    val sdUsedFraction: Float?
        get() = if (sdTotalMb != null && sdTotalMb > 0) {
            (sdTotalMb - (sdFreeMb ?: 0L)).toFloat() / sdTotalMb.toFloat()
        } else null
}
