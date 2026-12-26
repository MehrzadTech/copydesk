package pk.mehrzad.copydesk.core.link

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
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

/** Answer to POST /pair. */
sealed interface PairResult {
    /** Connected: [code] holds this phone's lasting token and the PC's id and name. */
    data class Paired(val code: PairingCode) : PairResult
    data class Refused(val message: String) : PairResult
    /** An older desktop without /pair: the QR key itself is used. */
    data object NotSupported : PairResult
    data class Unreachable(val reason: String) : PairResult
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

    /**
     * Exchanges the QR key ([key]) or the 6-digit [digits] shown on the PC for this phone's own token.
     * [host] must be a shop-network address.
     */
    fun pair(host: String, port: Int, key: String?, digits: String?, deviceName: String): PairResult {
        if (!PairingCode.isLanAddress(host) && host != "127.0.0.1") return PairResult.Refused("This address is outside the shop network.")
        val payload = JsonObject().apply {
            if (!key.isNullOrBlank()) addProperty("key", key)
            if (!digits.isNullOrBlank()) addProperty("code", digits.filter { it.isDigit() })
            addProperty("device_name", deviceName.take(40))
        }
        val req = Request.Builder().url("http://$host:$port/pair")
            .post(payload.toString().toRequestBody(JSON)).build()
        return try {
            http.newCall(req).execute().use { r ->
                val text = r.body?.string().orEmpty()
                val obj = runCatching { JsonParser.parseString(text).asJsonObject }.getOrNull()
                when {
                    r.code == 404 -> PairResult.NotSupported
                    r.isSuccessful && obj != null && obj.str("token").isNotBlank() -> {
                        val token = obj.str("token")
                        PairResult.Paired(PairingCode(host, obj.int("port") ?: port, token, obj.str("pc_id"), obj.str("name"), obj.str("shop")))
                    }
                    r.code == 429 -> PairResult.Refused(obj?.str("error")?.ifBlank { null } ?: "Too many wrong tries. Wait a minute.")
                    else -> PairResult.Refused(obj?.str("error")?.ifBlank { null } ?: "The PC answered with error ${r.code}.")
                }
            }
        } catch (e: IOException) {
            PairResult.Unreachable(UNREACHABLE)
        }
    }

    fun upload(code: PairingCode, file: File, side: String, device: String, batch: String = ""): SendOutcome {
        if (!file.exists()) return SendOutcome.Failed("The photo is no longer on the phone. Take it again.")
        val mb = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            // side, device and batch must come before the file: the PC names the file as it reads.
            .addFormDataPart("side", side.take(10))
            .addFormDataPart("device", device.take(40))
        if (batch.isNotBlank()) mb.addFormDataPart("batch", batch.take(60))
        val body = mb.addFormDataPart("file", uploadName(side, file), file.asRequestBody(mimeFor(file))).build()
        val req = Request.Builder().url(code.uploadUrl).post(body).build()
        return try {
            http.newCall(req).execute().use { r ->
                val text = r.body?.string().orEmpty()
                when {
                    r.isSuccessful && jsonBool(text, "ok") == true ->
                        SendOutcome.Sent(jsonInt(text, "count") ?: 1)
                    r.isSuccessful -> SendOutcome.Failed("The PC didn't accept the photo. Try again.")
                    r.code == 403 -> SendOutcome.Expired(EXPIRED)
                    r.code == 413 -> SendOutcome.Failed("This file is too large for the PC (50 MB limit).")
                    r.code == 404 && side == SIDE_FILE -> SendOutcome.Failed("Update CopyDesk on the PC to receive files.")
                    r.code == 415 -> SendOutcome.Failed(jsonString(text, "error") ?: "The PC needs a JPG photo.")
                    else -> SendOutcome.Failed("The PC answered with error ${r.code}.")
                }
            }
        } catch (e: IOException) {
            SendOutcome.Failed(UNREACHABLE)
        }
    }

    /** The owner's phone sends an activation key to this PC, which activates online with it. */
    fun sendActivationKey(code: PairingCode, key: String): Pair<Boolean, String> {
        val body = JsonObject().apply { addProperty("activation_key", key) }.toString().toRequestBody(JSON)
        val req = Request.Builder().url("${code.baseUrl}/a/${code.key}").post(body).build()
        return try {
            http.newCall(req).execute().use { r ->
                val text = r.body?.string().orEmpty()
                when {
                    r.code == 404 -> false to "Update CopyDesk on the PC to activate it from the phone."
                    r.code == 403 -> false to EXPIRED
                    else -> (r.isSuccessful && jsonBool(text, "ok") == true) to (jsonString(text, "message") ?: "The PC answered ${r.code}.")
                }
            }
        } catch (e: IOException) {
            false to UNREACHABLE
        }
    }

    companion object {
        const val EXPIRED = "The PC no longer knows this phone. Connect again: scan the QR or type the code shown in Connect phone."
        const val UNREACHABLE = "Can't reach the PC. Check the phone is on the shop Wi-Fi or hotspot and CopyDesk is open on the PC."
        private val JPEG = "image/jpeg".toMediaType()
        private val JSON = "application/json".toMediaType()

        private fun JsonObject.str(k: String): String =
            get(k)?.takeIf { it.isJsonPrimitive }?.asString.orEmpty()

        private fun JsonObject.int(k: String): Int? =
            get(k)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

        fun uploadName(side: String) = "copydesk-${side.take(10)}-${System.currentTimeMillis()}.jpg"

        /** A document from the phone keeps the customer's file name (stored as "<time>__<name>"). */
        fun uploadName(side: String, file: File): String =
            if (side == SIDE_FILE) file.name.substringAfter("__").ifBlank { file.name } else uploadName(side)

        const val SIDE_FILE = "file"

        fun mimeFor(file: File) = when (file.extension.lowercase()) {
            "pdf" -> "application/pdf"
            "png" -> "image/png"
            "webp" -> "image/webp"
            "doc" -> "application/msword"
            "docx" -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            "xls" -> "application/vnd.ms-excel"
            "xlsx" -> "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            "pptx" -> "application/vnd.openxmlformats-officedocument.presentationml.presentation"
            "txt" -> "text/plain"
            else -> "image/jpeg"
        }.toMediaType()

        /** File types the PC's Print inbox takes. */
        val DOCUMENT_EXTENSIONS = setOf("pdf", "jpg", "jpeg", "png", "webp", "bmp", "doc", "docx", "xls", "xlsx", "pptx", "txt")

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
