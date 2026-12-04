package com.example.mockpayments

/** Who is signed in. Kept in memory only: when the app's process ends, the user signs in again. */
object Session {
    var token: String? = null
    var userId: String? = null
    var name: String = ""
    var accountType: String = ""

    val signedIn: Boolean get() = token != null && userId != null

    fun clear() {
        token = null
        userId = null
        name = ""
        accountType = ""
    }
}
