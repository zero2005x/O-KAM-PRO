package com.okampro.replace.auth

import android.content.Context
import android.util.Log
import com.okampro.replace.AppSession
import com.okampro.replace.cloud.Eye4Api
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException

/**
 * Cloud account sign-in, on top of [Eye4Api].
 *
 * A successful sign-in is defined as "the cloud issued a session token for
 * these credentials". The token itself is not needed for P2P — device
 * enumeration re-authenticates with the MD5 password — but requiring it makes
 * a wrong password fail here, at the login screen, instead of surfacing later
 * as an empty device list.
 *
 * On success, credentials are always placed into [AppSession] for the lifetime
 * of this process, and only persisted to disk when "remember me" is enabled
 * and the encrypted store is available.
 */
class AuthRepository(context: Context) {

    companion object {
        private const val TAG = "AuthRepository"
    }

    private val api = Eye4Api(context.applicationContext)
    val credentials = CredentialStore(context.applicationContext)

    /** Active account name: prefers the in-memory session over disk. */
    val activeUsername: String? get() = AppSession.accountName ?: credentials.username

    /** Active account password: prefers the in-memory session over disk. */
    val activePassword: String? get() = AppSession.sessionPassword ?: credentials.password

    /** What went wrong, in terms the login screen can show the user. */
    sealed class Failure(val message: String) {
        object BadCredentials : Failure("Incorrect account or password")
        object Network : Failure("Cannot reach the O-KAM cloud — check your connection")
        class Cloud(detail: String) : Failure(detail)
    }

    sealed class Result {
        data class Success(val username: String, val token: String) : Result()
        data class Error(val failure: Failure) : Result()
    }

    /**
     * Sign in, populate the in-memory [AppSession], and when [remember] is set,
     * persist the credentials for silent sign-in on the next launch.
     */
    suspend fun signIn(username: String, password: String, remember: Boolean): Result =
        withContext(Dispatchers.IO) {
            if (username.isBlank() || password.isEmpty()) {
                return@withContext Result.Error(Failure.BadCredentials)
            }
            try {
                val token = api.loginToken(username, password)
                AppSession.setAccountSession(username, password)
                credentials.save(username, password, remember)
                Log.i(TAG, "sign-in ok for ${username.take(3)}*** (remember=$remember encrypted=${credentials.isEncrypted})")
                Result.Success(username, token)
            } catch (e: IOException) {
                Log.w(TAG, "sign-in network failure: ${e.message}")
                Result.Error(Failure.Network)
            } catch (e: IllegalArgumentException) {
                // Eye4Api uses require() for "credentials rejected" / missing id.
                Log.w(TAG, "sign-in rejected: ${e.message}")
                Result.Error(Failure.BadCredentials)
            } catch (e: Exception) {
                Log.w(TAG, "sign-in failed: ${e.message}")
                Result.Error(Failure.Cloud(e.message ?: "Sign-in failed"))
            }
        }

    /** Silent sign-in from stored credentials; null when nothing is stored. */
    suspend fun signInFromStore(): Result? {
        if (!credentials.hasSession) return null
        val user = credentials.username ?: return null
        val pass = credentials.password ?: return null
        Log.i(TAG, "attempting stored sign-in for ${user.take(3)}***")
        return signIn(user, pass, remember = true)
    }

    fun signOut() {
        AppSession.clearAccountSession()
        credentials.signOut()
        Log.i(TAG, "signed out (in-memory session and stored password cleared)")
    }
}
