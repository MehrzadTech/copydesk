package pk.mehrzad.copydesk.core.link

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import pk.mehrzad.copydesk.core.pairing.PairingCode
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit
import javax.net.SocketFactory

/** What the PC said when the phone checked the link. */
sealed interface LinkStatus {
    data class Online(val prompt: String) : LinkStatus
    data class Expired(val message: String) : LinkStatus
    data class Unreachable(val reason: String) : LinkStatus
    data class Failed(val code: Int, val message: String) : LinkStatus
}

/** Result of sending one photo. */
sealed interface SendOutcome {
    data class Sent(val count: Int) : SendOutcome
    data class Failed(val message: String) : SendOutcome
    data class Expired(val message: String) : SendOutcome
}

/**
 * Client for the desktop phone server (desktop/app/devices/phone_server.py).
 * Blocking calls: run them off the main thread.
 */
class PcClient(private val http: OkHttpClient) {

    fun status(code: PairingCode): LinkStatus {
        val req = Request.Builder().url(code.statusUrl).get().build()
        return try {
            http.newCall(req).execute().use { r ->
                val body = r.body?.string().orEmpty()
                when {
                    r.isSuccessful -> LinkStatus.Online(jsonString(body, "prompt") ?: "front")
                    r.code == 403 -> LinkStatus.Expired(EXPIRED)
                    else -> LinkStatus.Failed(r.code, "The PC answered with error ${r.code}.")
                }
            }
        } catch (e: IOException) {
            LinkStatus.Unreachable(UNREACHABLE)
        }
    }

    fun upload(code: PairingCode, file: File, side: String, device: String): SendOutcome {
        if (!file.exists()) return SendOutcome.Failed("The photo is no longer on the phone. Take it again.")
        val body = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            // side and device must come before the file: the PC names the file as it reads.
            .addFormDataPart("side", side.take(10))
            .addFormDataPart("device", device.take(40))
            .addFormDataPart("file", uploadName(side), file.asRequestBody(JPEG))
            .build()
        val req = Request.Builder().url(code.uploadUrl).post(body).build()
        return try {
            http.newCall(req).execute().use { r ->
                val text = r.body?.string().orEmpty()
                when {
                    r.isSuccessful && jsonBool(text, "ok") == true ->
                        SendOutcome.Sent(jsonInt(text, "count") ?: 1)
                    r.isSuccessful -> SendOutcome.Failed("The PC didn't accept the photo. Try again.")
                    r.code == 403 -> SendOutcome.Expired(EXPIRED)
                    r.code == 413 -> SendOutcome.Failed("The photo is too large for the PC (25 MB limit).")
                    r.code == 415 -> SendOutcome.Failed(jsonString(text, "error") ?: "The PC needs a JPG photo.")
                    else -> SendOutcome.Failed("The PC answered with error ${r.code}.")
                }
            }
        } catch (e: IOException) {
            SendOutcome.Failed(UNREACHABLE)
        }
    }

    companion object {
        const val EXPIRED = "The pairing code changed on the PC. Scan the new QR code."
        const val UNREACHABLE = "Can't reach the PC. Check the phone is on the shop Wi-Fi or hotspot and CopyDesk is open on the PC."
        private val JPEG = "image/jpeg".toMediaType()

        fun uploadName(side: String) = "copydesk-${side.take(10)}-${System.currentTimeMillis()}.jpg"

        /** Shared base client; per-network clients are made from it with [forSocketFactory]. */
        fun baseHttp(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(4, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(60, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .build()

        fun forSocketFactory(base: OkHttpClient, factory: SocketFactory?): OkHttpClient =
            if (factory == null) base else base.newBuilder().socketFactory(factory).build()

        internal fun jsonString(json: String, key: String): String? =
            Regex("\"" + Regex.escape(key) + "\"\\s*:\\s*\"((?:[^\"\\\\]|\\\\.)*)\"").find(json)
                ?.groupValues?.get(1)?.replace("\\\"", "\"")?.replace("\\\\", "\\")

        internal fun jsonBool(json: String, key: String): Boolean? =
            Regex("\"" + Regex.escape(key) + "\"\\s*:\\s*(true|false)").find(json)?.groupValues?.get(1)?.toBoolean()

        internal fun jsonInt(json: String, key: String): Int? =
            Regex("\"" + Regex.escape(key) + "\"\\s*:\\s*(-?\\d+)").find(json)?.groupValues?.get(1)?.toIntOrNull()
    }
}
