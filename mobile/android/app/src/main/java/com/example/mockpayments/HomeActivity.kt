package com.example.mockpayments

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.EditText
import android.widget.RadioGroup
import android.widget.TextView
import org.json.JSONObject

class HomeActivity : Activity() {
    private lateinit var txType: RadioGroup
    private lateinit var recipient: EditText
    private lateinit var recipientError: TextView
    private lateinit var amount: EditText
    private lateinit var amountError: TextView
    private lateinit var send: Button
    private lateinit var result: TextView
    private lateinit var txError: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!Session.signedIn) return signOut()       // e.g. the process was restarted: the session is gone
        setContentView(R.layout.activity_home)

        findViewById<TextView>(R.id.welcome).text = "Hi, ${Session.name}"
        findViewById<TextView>(R.id.account_type).text =
            "${Session.accountType.replaceFirstChar { it.uppercase() }} account · ID ${Session.userId}"
        txType = findViewById(R.id.tx_type)
        recipient = findViewById(R.id.recipient_id)
        recipientError = findViewById(R.id.recipient_error)
        amount = findViewById(R.id.amount)
        amountError = findViewById(R.id.amount_error)
        send = findViewById(R.id.send)
        result = findViewById(R.id.tx_result)
        txError = findViewById(R.id.tx_error)

        txType.setOnCheckedChangeListener { _, _ -> showRecipientField() }
        send.setOnClickListener { send() }
        findViewById<Button>(R.id.history).setOnClickListener {
            startActivity(Intent(this, HistoryActivity::class.java))
        }
        findViewById<Button>(R.id.sign_out).setOnClickListener { signOut() }
        showRecipientField()
    }

    // The fields keep what was typed on rotation by themselves (they have ids); the messages below are restored here.
    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        for ((key, view) in messages()) outState.putString(key, view.text.toString())
    }

    override fun onRestoreInstanceState(savedInstanceState: Bundle) {
        super.onRestoreInstanceState(savedInstanceState)
        for ((key, view) in messages()) view.show(savedInstanceState.getString(key))
        showRecipientField()
    }

    private fun messages() = listOf(
        "result" to result, "txError" to txError, "amountError" to amountError, "recipientError" to recipientError,
    )

    private fun selectedType(): String = when (txType.checkedRadioButtonId) {
        R.id.type_deposit -> "deposit"
        R.id.type_withdrawal -> "withdrawal"
        else -> "transfer"
    }

    private fun showRecipientField() {
        val visible = if (selectedType() == "transfer") View.VISIBLE else View.GONE
        recipient.visibility = visible
        if (visible == View.GONE) recipientError.show(null)
    }

    private fun send() {
        val type = selectedType()
        val typed = amount.text.toString().trim()
        val body = JSONObject()
            .put("userId", Session.userId)
            .put("type", type)
            // a number when it is one; otherwise as typed, so the API's validation message is shown
            .put("amount", typed.toDoubleOrNull() ?: typed)
        if (type == "transfer") body.put("recipientId", recipient.text.toString().trim())

        for ((_, view) in messages()) view.show(null)
        send.isEnabled = false
        background({ Api.createTransaction(Session.token!!, body) }) { outcome ->
            send.isEnabled = true
            outcome.onSuccess { tx ->
                result.show("Transaction ${tx.getString("status")}: ${tx.getString("type")} of ${money(tx.getDouble("amount"))}")
                amount.text.clear()
            }.onFailure { e ->
                if (e is ApiError && e.status == 401) return@onFailure signOut()
                val details = (e as? ApiError)?.details.orEmpty()
                amountError.show(details["amount"])
                recipientError.show(details["recipientId"])
                txError.show(Api.describe(e as Exception))
            }
        }
    }

    /** Back to sign-in, with nothing behind it: Back from there leaves the app. */
    private fun signOut() {
        Session.clear()
        startActivity(Intent(this, LoginActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK))
        finish()
    }
}
