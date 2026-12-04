package com.example.mockpayments

import android.app.Activity
import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.widget.ArrayAdapter
import android.widget.ListView
import android.widget.TextView
import org.json.JSONObject

class HistoryActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (!Session.signedIn) return finish()
        setContentView(R.layout.activity_history)
        val count = findViewById<TextView>(R.id.history_count)
        val error = findViewById<TextView>(R.id.history_error)
        val list = findViewById<ListView>(R.id.history_list)

        count.text = "Loading…"
        background({ Api.transactions(Session.token!!, Session.userId!!) }) { result ->
            result.onSuccess { body ->
                val items = body.getJSONArray("transactions")
                val rows = (0 until items.length()).map { items.getJSONObject(it) }.reversed()     // newest first
                count.text = when (rows.size) {
                    0 -> getString(R.string.no_transactions)
                    1 -> "1 transaction"
                    else -> "${rows.size} transactions"
                }
                list.adapter = Rows(rows)
            }.onFailure {
                count.text = ""
                error.show(Api.describe(it as Exception))
            }
        }
    }

    private inner class Rows(rows: List<JSONObject>) :
        ArrayAdapter<JSONObject>(this, R.layout.item_transaction, rows) {
        override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
            val row = convertView ?: layoutInflater.inflate(R.layout.item_transaction, parent, false)
            val tx = getItem(position)!!
            val type = tx.getString("type")
            row.findViewById<TextView>(R.id.tx_row_type).text =
                if (type == "transfer") "transfer to ${tx.getString("recipientId")}" else type
            row.findViewById<TextView>(R.id.tx_row_amount).text = money(tx.getDouble("amount"))
            row.findViewById<TextView>(R.id.tx_row_status).text = tx.getString("status")
            return row
        }
    }
}
