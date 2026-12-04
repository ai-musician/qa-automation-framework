package com.example.mockpayments

import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** An error reply from the API, in its one error shape: {"error": {"code", "message", "details": {field: problem}}} */
class ApiError(val status: Int, val code: String, message: String, val details: Map<String, String>) : Exception(message)

/** The mock-payments REST API. Blocking calls: run them off the main thread. */
object Api {
    private const val TIMEOUT_MS = 10_000

    fun signIn(apiKey: String): JSONObject =
        request("POST", "/api/auth/token", JSONObject().put("apiKey", apiKey), token = null)

    fun user(token: String, userId: String): JSONObject = request("GET", "/api/users/$userId", null, token)

    fun createTransaction(token: String, body: JSONObject): JSONObject = request("POST", "/api/transactions", body, token)

    fun transactions(token: String, userId: String): JSONObject = request("GET", "/api/transactions/$userId", null, token)

    private fun request(method: String, path: String, body: JSONObject?, token: String?): JSONObject {
        val connection = URL(BuildConfig.API_BASE_URL + path).openConnection() as HttpURLConnection
        try {
            connection.requestMethod = method
            connection.connectTimeout = TIMEOUT_MS
            connection.readTimeout = TIMEOUT_MS
            connection.setRequestProperty("Accept", "application/json")
            token?.let { connection.setRequestProperty("Authorization", "Bearer $it") }
            if (body != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json")
                connection.outputStream.use { it.write(body.toString().toByteArray()) }
            }
            val status = connection.responseCode
            val stream = if (status < 400) connection.inputStream else connection.errorStream
            val text = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
            val json = if (text.isBlank()) JSONObject() else JSONObject(text)
            if (status >= 400) throw toApiError(status, json)
            return json
        } finally {
            connection.disconnect()
        }
    }

    private fun toApiError(status: Int, json: JSONObject): ApiError {
        val error = json.optJSONObject("error") ?: return ApiError(status, "UNKNOWN", "Something went wrong", emptyMap())
        val details = error.optJSONObject("details")
        val fields = details?.keys()?.asSequence()?.associateWith { details.getString(it) }.orEmpty()
        return ApiError(status, error.optString("code"), error.optString("message", "Something went wrong"), fields)
    }

    /** The message to show for a failed call. */
    fun describe(e: Exception): String = when (e) {
        is ApiError -> e.message ?: "Something went wrong"
        is IOException -> "Can't reach the server"
        else -> "Something went wrong"
    }
}
