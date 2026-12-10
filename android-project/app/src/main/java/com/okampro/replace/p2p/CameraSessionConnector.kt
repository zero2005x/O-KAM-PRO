package com.okampro.replace.p2p

import android.util.Log
import com.okampro.replace.cloud.P2PDirectory
import com.okampro.replace.cloud.WakeClient
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Wake a camera and bring one P2P session up: resolve, connect, log in.
 *
 * Why this is not inside an Activity
 * ----------------------------------
 * The live screen used to own this sequence, which was fine while it was the
 * only screen that ever opened a session. The SD replay path cannot use a
 * reused session: this camera serves **one replay per P2P session**
 * (docs/P2P_SD_PLAYBACK.md §4.2) — measured on 2026-09-19 as 5 empty replays out
 * of 5 on a reused session, against a served replay on a session's first
 * attempt. `tools/okam-watch/lib/sdclip.py` gets this for free by connecting
 * fresh for every fetch, which is why the protocol was verified from the Pi
 * while the app, holding one session for its whole lifetime, showed a black
 * player.
 *
 * So the sequence now lives here, as one implementation with two callers:
 * [com.okampro.replace.MainActivity] for the live view and
 * [com.okampro.replace.PlaybackActivity] when a replay needs a session that has
 * not replayed yet. A second copy would drift, and the failure mode of a
 * drifted copy here is a camera that answers nothing.
 *
 * Every step is logged with what it resolved, because "no session" is the
 * precondition of every other failure on this screen and has to be
 * distinguishable from "the camera refused".
 */
object CameraSessionConnector {

    private const val TAG = "SessionConnector"

    /** The camera answers the login on its own schedule; 30 s is the old bound. */
    const val LOGIN_TIMEOUT_MS = 30_000L

    /**
     * How many times to call `connect` when the camera says it is not ready.
     *
     * `state=8` is what this camera answers when it cannot take the session: it
     * is still recovering from a replay, or it is already serving another P2P
     * client — it serves one at a time. Measured 2026-09-19: the phone could not
     * write a single CGI while `okam-watch` on the Pi held the camera, and
     * worked the moment that stopped; during the recovery window it answered
     * `state=8` and the app gave up on the first refusal. The request is not
     * queued, so the only cure is to ask again.
     */
    const val CONNECT_TRIES = 3

    /** Pause between those attempts: long enough for a replay recovery to end. */
    const val CONNECT_RETRY_MS = 5_000L

    /**
     * Bring [client] up against the camera with [uid] / [password], replacing
     * whatever session it held. The caller is responsible for closing the old
     * one first ([P2PClient.fullClose]) when it wants a *fresh* session.
     *
     * [log] receives human-readable progress for the screen that asked; the
     * same lines always go to logcat.
     */
    suspend fun establish(
        client: P2PClient,
        uid: String,
        password: String,
        log: (String) -> Unit = {},
    ): Result<Unit> = runCatching {
        val wakeStatus = withContext(Dispatchers.IO) { WakeClient.wake(uid) }
        Log.i(TAG, "wake status = $wakeStatus")

        val clientId = withContext(Dispatchers.IO) { P2PDirectory.resolveClientId(uid) }
        Log.i(TAG, "transport id resolved (len=${clientId.length})")

        val init = withContext(Dispatchers.IO) { P2PDirectory.getInitString(clientId) }
        Log.i(TAG, "init string resolved (len=${init.length})")

        val opened = withContext(Dispatchers.IO) { client.open(clientId, password) }
        Log.i(TAG, "JNIApi.create -> ${if (opened != 0L) "session opened" else "no session"}")
        check(opened != 0L) { "create() returned no session" }

        var state = 0
        for (attempt in 1..CONNECT_TRIES) {
            state = withContext(Dispatchers.IO) { client.connect(init) }
            Log.i(TAG, "JNIApi.connect -> state=$state (attempt $attempt/$CONNECT_TRIES)")
            if (state == P2PClient.STATE_ONLINE) break
            if (attempt == CONNECT_TRIES) break
            // The camera is busy or still recovering. Say so on the screen that
            // asked, then ask again.
            log("相機忙碌中，正在重試連線…（$attempt/$CONNECT_TRIES）")
            delay(CONNECT_RETRY_MS)
        }
        check(state == P2PClient.STATE_ONLINE) { "P2P not online (state=$state)" }

        // Installed before login() is sent: the reply is a command listener
        // callback, and one that arrives with nothing waiting for it is lost.
        val loginDeferred = CompletableDeferred<Boolean>()
        client.onCommand = { command ->
            if (command.commandId == P2PClient.LOGIN_RESPONSE) {
                loginDeferred.complete(parseResult(command) == 0)
            }
        }

        check(password.isNotEmpty()) { "cloud returned no P2P key for this camera" }
        val loginSent = withContext(Dispatchers.IO) { client.login("admin", password) }
        Log.i(TAG, "JNIApi.login -> sent=$loginSent")

        val ok = withTimeoutOrNull(LOGIN_TIMEOUT_MS) { loginDeferred.await() } ?: false
        check(ok) { "camera rejected login" }
        Log.i(TAG, "authenticated (login result=0)")
        log("session established")
    }

    /**
     * `result` out of a CGI response body, or null when the body does not say.
     *
     * The body is `var`-style text and the login answer is `result= 0;` with the
     * space this parser has to tolerate.
     */
    fun parseResult(command: CommandResponse): Int? {
        val text = command.payload.toString(Charsets.ISO_8859_1)
        val marker = text.indexOf("result")
        if (marker < 0) return null
        var i = marker + "result".length
        while (i < text.length && text[i] in " \t") i++
        if (i >= text.length || text[i] != '=') return null
        i++
        while (i < text.length && text[i] in " \t\"'") i++
        val sign = if (i < text.length && text[i] == '-') { i++; -1 } else 1
        val start = i
        while (i < text.length && text[i].isDigit()) i++
        return if (i > start) sign * text.substring(start, i).toInt() else null
    }
}
