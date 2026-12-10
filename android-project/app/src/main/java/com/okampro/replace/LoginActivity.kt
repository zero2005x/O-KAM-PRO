package com.okampro.replace

import android.content.Intent
import android.os.Bundle
import android.util.Log
import android.view.View
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.okampro.replace.auth.AuthRepository
import com.okampro.replace.databinding.ActivityLoginBinding
import kotlinx.coroutines.launch

/**
 * Cloud sign-in — the app's launcher activity and only exported entry point.
 *
 * On start it tries a silent sign-in from stored credentials and, if that
 * succeeds, goes straight to the device list. Otherwise it shows the form.
 */
class LoginActivity : AppCompatActivity() {

    companion object {
        private const val TAG = "Login"
    }

    private lateinit var binding: ActivityLoginBinding
    private val auth by lazy { AuthRepository(this) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityLoginBinding.inflate(layoutInflater)
        setContentView(binding.root)

        binding.cbRemember.isChecked = auth.credentials.rememberMe
        auth.credentials.username?.let { binding.etUsername.setText(it) }
        if (!auth.credentials.isEncrypted) {
            Log.w(TAG, "keystore unavailable — password will not be remembered")
        }

        binding.btnSignIn.setOnClickListener { submit() }
        binding.etPassword.setOnEditorActionListener { _, _, _ -> submit(); true }

        tryStoredSignIn()
    }

    /** Silent sign-in on launch; falls through to the form on any failure. */
    private fun tryStoredSignIn() {
        if (!auth.credentials.hasSession) return
        setBusy(true)
        lifecycleScope.launch {
            when (val result = auth.signInFromStore()) {
                is AuthRepository.Result.Success -> onSignedIn(result.username)
                is AuthRepository.Result.Error -> {
                    setBusy(false)
                    // Stored credentials no longer work (password changed, or
                    // offline) — show the form rather than a blocking error.
                    Log.i(TAG, "stored sign-in failed: ${result.failure.message}")
                    if (result.failure is AuthRepository.Failure.BadCredentials) auth.signOut()
                }
                null -> setBusy(false)
            }
        }
    }

    private fun submit() {
        val username = binding.etUsername.text?.toString()?.trim().orEmpty()
        val password = binding.etPassword.text?.toString().orEmpty()
        if (username.isEmpty() || password.isEmpty()) {
            showError("請輸入帳號與密碼")
            return
        }
        showError(null)
        setBusy(true)
        lifecycleScope.launch {
            when (val result = auth.signIn(username, password, binding.cbRemember.isChecked)) {
                is AuthRepository.Result.Success -> onSignedIn(result.username)
                is AuthRepository.Result.Error -> {
                    setBusy(false)
                    showError(when (result.failure) {
                        AuthRepository.Failure.BadCredentials -> "帳號或密碼不正確，請再確認"
                        AuthRepository.Failure.Network -> "暫時無法連上雲端，請確認網路"
                        is AuthRepository.Failure.Cloud -> "登入未完成，請稍後重試"
                    })
                }
            }
        }
    }

    private fun onSignedIn(username: String) {
        AppSession.accountName = username
        setBusy(false)
        startActivity(Intent(this, DeviceListActivity::class.java))
        finish()
    }

    private fun setBusy(busy: Boolean) {
        binding.progress.visibility = if (busy) View.VISIBLE else View.GONE
        binding.btnSignIn.text = if (busy) "" else getString(R.string.login_sign_in)
        binding.btnSignIn.isEnabled = !busy
        binding.etUsername.isEnabled = !busy
        binding.etPassword.isEnabled = !busy
    }

    private fun showError(message: String?) {
        binding.tvError.text = message.orEmpty()
        binding.tvError.visibility = if (message == null) View.GONE else View.VISIBLE
    }
}
