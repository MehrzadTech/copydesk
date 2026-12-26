package pk.mehrzad.copydesk.core.pairing

import java.net.URI

/**
 * The pairing code the CopyDesk desktop shows as a QR: http://<pc-ip>:<port>/p/<key>.
 * Only private LAN addresses are accepted, so a photo can never be sent to the internet.
 *
 * After pairing, [key] holds this phone's own token from the PC (POST /pair), which lasts until
 * the shop removes the phone. [pcId] lets the phone find the same PC again when its address
 * changes; [pcName] and [shop] are for display.
 */
data class PairingCode(
    val host: String,
    val port: Int,
    val key: String,
    val pcId: String = "",
    val pcName: String = "",
    val shop: String = "",
) {
    val baseUrl: String get() = "http://$host:$port"
    val statusUrl: String get() = "$baseUrl/s/$key"
    val uploadUrl: String get() = "$baseUrl/u/$key"
    val pageUrl: String get() = "$baseUrl/p/$key"
    val display: String get() = if (pcName.isNotBlank()) "$pcName ($host)" else "$host:$port"

    fun movedTo(newHost: String, newPort: Int = port): PairingCode = copy(host = newHost, port = newPort)

    companion object {
        const val DEFAULT_PORT = 8765
        private val KEY = Regex("^[A-Za-z0-9_-]{8,64}$")
        private val IPV4 = Regex("^(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})$")

        fun parse(raw: String): ParseResult {
            var text = raw.trim()
            if (text.isEmpty()) return ParseResult.Invalid("Scan the QR code on the PC, or type the address shown under it.")
            if (!text.contains("://")) text = "http://$text"
            val uri = try {
                URI(text)
            } catch (e: Exception) {
                return ParseResult.Invalid("This isn't a CopyDesk pairing code.")
            }
            if (!uri.scheme.equals("http", ignoreCase = true)) {
                return ParseResult.Invalid("This isn't a CopyDesk pairing code.")
            }
            val host = uri.host ?: return ParseResult.Invalid("This isn't a CopyDesk pairing code.")
            if (!isLanAddress(host)) {
                return ParseResult.Invalid("This code points outside the shop network, so CopyDesk won't use it.")
            }
            val port = if (uri.port == -1) 80 else uri.port
            if (port !in 1..65535) return ParseResult.Invalid("The port in this code isn't valid.")
            val parts = (uri.rawPath ?: "").trim('/').split('/')
            if (parts.size != 2 || parts[0] != "p") {
                return ParseResult.Invalid("This isn't a CopyDesk pairing code.")
            }
            val key = parts[1]
            if (!KEY.matches(key)) return ParseResult.Invalid("The pairing key in this code isn't valid.")
            return ParseResult.Ok(PairingCode(host, port, key))
        }

        /** 10/8, 172.16/12, 192.168/16 and link-local 169.254/16, as IPv4 literals only. */
        fun isLanAddress(host: String): Boolean {
            val m = IPV4.matchEntire(host) ?: return false
            val o = m.groupValues.drop(1).map { it.toInt() }
            if (o.any { it > 255 }) return false
            return when {
                o[0] == 10 -> true
                o[0] == 172 && o[1] in 16..31 -> true
                o[0] == 192 && o[1] == 168 -> true
                o[0] == 169 && o[1] == 254 -> true
                else -> false
            }
        }
    }
}

sealed interface ParseResult {
    data class Ok(val code: PairingCode) : ParseResult
    data class Invalid(val reason: String) : ParseResult
}
