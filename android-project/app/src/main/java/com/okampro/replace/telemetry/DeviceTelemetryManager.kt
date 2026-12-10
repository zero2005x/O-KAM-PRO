package com.okampro.replace.telemetry

import android.util.Log
import com.okampro.replace.p2p.CommandResponse
import com.okampro.replace.p2p.P2PClient

/**
 * Polls camera health via P2P CGI queries and maps the key=value response
 * text into [DeviceTelemetry].
 */
class DeviceTelemetryManager(private val client: P2PClient) {

    companion object {
        private const val TAG = "Telemetry"
        const val CGI_PARAMS = "get_params.cgi?"
        const val CGI_STATUS = "get_status.cgi?"
    }

    /** One-shot query. */
    suspend fun query(): DeviceTelemetry {
        val params = client.queryCgi(CGI_PARAMS)?.payload
        val map = parseKeyValues(params)
        val status = client.queryCgi(CGI_STATUS)?.payload
        val merged = parseKeyValues(status) + map
        return build(merged)
    }

    /** Parse a CGI text body ("var k=v;\r\n...") into a key/value map. */
    fun parseKeyValues(payload: ByteArray?): Map<String, String> {
        if (payload == null || payload.isEmpty()) return emptyMap()
        val text = payload.toString(Charsets.ISO_8859_1)
        val result = LinkedHashMap<String, String>()
        for (rawToken in text.split('\n', '\r', ';')) {
            var token = rawToken.trim()
            if (token.startsWith("var ")) token = token.substring(4).trim()
            val eq = token.indexOf('=')
            if (eq <= 0) continue
            val key = token.substring(0, eq).trim()
            var value = token.substring(eq + 1).trim()
            if (value.startsWith("\"") && value.endsWith("\"")) value = value.substring(1, value.length - 1)
            if (key.isNotEmpty()) result[key] = value
        }
        if (result.isNotEmpty()) Log.i(TAG, "keys(${result.size}): ${result.keys.joinToString(",")}")
        return result
    }

    fun build(map: Map<String, String>): DeviceTelemetry {
        fun first(vararg keys: String): String? = keys.firstNotNullOfOrNull { map[it]?.takeIf { v -> v.isNotEmpty() } }
        fun int(vararg keys: String): Int? = first(*keys)?.let { it.filter { c -> c.isDigit() || c == '-' }.toIntOrNull() }
        fun long(vararg keys: String): Long? = first(*keys)?.let { it.filter { c -> c.isDigit() }.toLongOrNull() }
        fun bool(vararg keys: String): Boolean? = first(*keys)?.let { it.equals("1", true) || it.equals("true", true) || it.equals("on", true) }
        fun float(vararg keys: String): Float? = first(*keys)?.toFloatOrNull()

        return DeviceTelemetry(
            batteryPercent = int("batteryRate", "battery", "battery_level", "electricity"),
            charging = bool("isCharge", "is_charge", "charging", "ac_power"),
            solarCharging = bool("solar", "solar_charge", "solar_power"),
            wifiRssi = int("wifi_signal", "wifisignal", "rssi", "signal", "wifi_rssi"),
            networkMode = first("network_mode", "net_mode", "link_mode", "wifi_mode", "mode"),
            sdTotalMb = long("sdtotal", "sd_total", "sdcard_total"),
            sdFreeMb = long("sdfree", "sd_free", "sdcard_free"),
            sdStatus = first("sdstatus", "sd_status", "sdlevel", "record_sd_status"),
            firmwareVersion = first("sys_ver", "firmware", "firmware_version", "version", "soft_version"),
            temperatureCelsius = float("temperature", "temp", "cpu_temp", "sensor_temp", "temp_c"),
            model = first("devicetype", "model", "deviceid"),
            raw = map,
        )
    }

    private fun CommandResponse.text(): String = payload.toString(Charsets.ISO_8859_1)
}
