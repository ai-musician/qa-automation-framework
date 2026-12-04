package com.example.mockpayments

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.ProgressBar
import android.widget.TextView

class LoginActivity : Activity() {
    private lateinit var apiKey: EditText
    private lateinit var signIn: Button
    private lateinit var progress: ProgressBar
    private lateinit var error: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Session.signedIn) return openHome()
        setContentView(R.layout.activity_login)
        apiKey = findViewById(R.id.api_key)
        signIn = findViewById(R.id.sign_in)
        progress = findViewById(R.id.progress)
        error = findViewById(R.id.login_error)
        signIn.setOnClickListener { signIn() }
        savedInstanceState?.let { error.show(it.getString(KEY_ERROR)) }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString(KEY_ERROR, error.text.toString())
    }

    private fun signIn() {
        val key = apiKey.text.toString().trim()
        if (key.isEmpty()) return error.show("Enter your API key")
        busy(true)
        background({
            val login = Api.signIn(key)
            val token = login.getString("token")
            val userId = login.optString("userId").takeIf { !login.isNull("userId") && it.isNotEmpty() }
                ?: throw IllegalStateException("admin")
            val user = Api.user(token, userId)
            Triple(token, userId, user)
        }) { result ->
            busy(false)
            result.onSuccess { (token, userId, user) ->
                Session.token = token
                Session.userId = userId
                Session.name = user.getString("name")
                Session.accountType = user.getString("accountType")
                openHome()
            }.onFailure {
                error.show(if (it is IllegalStateException) "This app is for customers: use a customer API key"
                           else Api.describe(it as Exception))
            }
        }
    }

    private fun busy(on: Boolean) {
        signIn.isEnabled = !on
        progress.visibility = if (on) View.VISIBLE else View.GONE
        if (on) error.show(null)
    }

    /** Home replaces this screen: Back from Home leaves the app instead of returning to sign-in. */
    private fun openHome() {
        startActivity(Intent(this, HomeActivity::class.java))
        finish()
    }

    private companion object {
        const val KEY_ERROR = "error"
    }
}
