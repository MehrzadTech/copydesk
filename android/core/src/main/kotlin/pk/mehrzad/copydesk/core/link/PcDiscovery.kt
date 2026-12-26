package pk.mehrzad.copydesk.core.link

import com.google.gson.JsonParser
import pk.mehrzad.copydesk.core.pairing.PairingCode
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException

/** A CopyDesk PC that answered on the shop Wi-Fi. */
data class FoundPc(val host: String, val port: Int, val pcId: String, val name: String, val shop: String)

/**
 * Finds CopyDesk PCs on the shop network: one UDP broadcast ("COPYDESK_DISCOVER") to port 8766 on
 * each local network, then the PCs' JSON replies for [timeoutMs]. Only shop-network (private)
 * addresses are kept. No internet is used.
 */
class PcDiscovery(private val timeoutMs: Int = 1500, private val port: Int = DISCOVERY_PORT) {

    /**
     * [targets]: broadcast addresses of the phone's networks (255.255.255.255 is added). [prepare]
     * can bind the socket to the Wi-Fi network on Android before anything is sent.
     */
    fun discover(targets: List<InetAddress>, prepare: (DatagramSocket) -> Unit = {}, allowLoopback: Boolean = false): List<FoundPc> {
        val found = linkedMapOf<String, FoundPc>()
        DatagramSocket().use { s ->
            prepare(s)
            s.broadcast = true
            s.soTimeout = 250
            val ask = ASK.toByteArray()
            val all = (targets + InetAddress.getByName("255.255.255.255")).distinct()
            for (t in all) {
                runCatching { s.send(DatagramPacket(ask, ask.size, t, port)) }
            }
            val until = System.currentTimeMillis() + timeoutMs
            val buf = ByteArray(2048)
            while (System.currentTimeMillis() < until) {
                val p = DatagramPacket(buf, buf.size)
                try {
                    s.receive(p)
                } catch (e: SocketTimeoutException) {
                    continue
                }
                val host = p.address.hostAddress ?: continue
                val pc = parseReply(String(p.data, 0, p.length, Charsets.UTF_8), host, allowLoopback) ?: continue
                found[pc.pcId.ifBlank { host }] = pc
            }
        }
        return found.values.toList()
    }

    companion object {
        const val DISCOVERY_PORT = 8766
        const val ASK = "COPYDESK_DISCOVER"

        fun parseReply(json: String, fromHost: String, allowLoopback: Boolean = false): FoundPc? {
            if (!PairingCode.isLanAddress(fromHost) && !(allowLoopback && fromHost.startsWith("127."))) return null
            val o = runCatching { JsonParser.parseString(json).asJsonObject }.getOrNull() ?: return null
            if (o.get("app")?.asString != "copydesk") return null
            val port = runCatching { o.get("port").asInt }.getOrDefault(PairingCode.DEFAULT_PORT)
            if (port !in 1..65535) return null
            fun str(k: String) = runCatching { o.get(k).asString }.getOrDefault("").take(80)
            return FoundPc(fromHost, port, str("pc_id"), str("name").ifBlank { fromHost }, str("shop"))
        }
    }
}
