package com.example.mockpayments

import android.app.Activity
import android.view.View
import android.widget.TextView
import java.util.Locale
import kotlin.concurrent.thread

/** Shows the text, or hides the view when there is none. */
fun TextView.show(text: CharSequence?) {
    this.text = text ?: ""
    visibility = if (text.isNullOrEmpty()) View.GONE else View.VISIBLE
}

/** Runs [work] off the main thread, then [done] on it with the result or the exception. Skipped if the screen closed. */
fun <T> Activity.background(work: () -> T, done: (Result<T>) -> Unit) {
    thread {
        val result = runCatching(work)
        runOnUiThread { if (!isFinishing && !isDestroyed) done(result) }
    }
}

fun money(amount: Double): String = String.format(Locale.US, "$%,.2f", amount)
