package pk.mehrzad.copydesk.link

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import pk.mehrzad.copydesk.core.link.FoundPc
import pk.mehrzad.copydesk.core.link.LinkStatus
import pk.mehrzad.copydesk.core.link.PairResult
import pk.mehrzad.copydesk.core.link.PcClient
import pk.mehrzad.copydesk.core.link.PcDiscovery
import java.net.Inet4Address
import java.net.InetAddress
import java.net.NetworkInterface
import pk.mehrzad.copydesk.core.link.SendOutcome
import pk.mehrzad.copydesk.core.pairing.PairingCode
import pk.mehrzad.copydesk.core.queue.QueueItem
import pk.mehrzad.copydesk.data.Prefs

sealed interface LinkState {
    data object NotPaired : LinkState
    data object Checking : LinkState
    data class Online(val pc: String, val route: String) : LinkState
    data class Expired(val message: String) : LinkState
    data class Offline(val message: String) : LinkState
}

/** Result of connecting to the PC from the Connect to Desktop screen. */
sealed interface ConnectResult {
    data class Connected(val pc: String) : ConnectResult
    data class Failed(val message: String) : ConnectResult
}

/**
 * Finds a route to the shop PC. A phone on a Wi-Fi with no internet may send traffic over
 * mobile data, so the Wi-Fi network is tried first with a socket bound to it, then the
 * default route (which covers the phone being the hotspot, and USB tethering).
 */
class LinkManager(context: Context, private val prefs: Prefs) {
    private val cm = context.getSystemService(ConnectivityManager::class.java)
    private val base: OkHttpClient = PcClient.baseHttp()
    private val defaultClient = PcClient(base)
    private val bound = mutableMapOf<Network, PcClient>()
    @Volatile private var preferWifi = true

    private val _state = MutableStateFlow<LinkState>(if (prefs.pairing.value == null) LinkState.NotPaired else LinkState.Checking)
    val state: StateFlow<LinkState> = _state.asStateFlow()

    private data class Route(val name: String, val client: PcClient)

    @Suppress("DEPRECATION")
    private fun localNetworks(): List<Network> {
        val m = cm ?: return emptyList()
        return try {
            m.allNetworks.filter { n ->
                val caps = m.getNetworkCapabilities(n)
                caps != null && (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))
            }
        } catch (e: SecurityException) {
            emptyList()
        }
    }

    private fun routes(): List<Route> {
        val wifi = localNetworks().map { n ->
            Route("Wi-Fi", synchronized(bound) { bound.getOrPut(n) { PcClient(PcClient.forSocketFactory(base, n.socketFactory)) } })
        }
        val def = Route("Hotspot / USB", defaultClient)
        return if (preferWifi) wifi + def else listOf(def) + wifi
    }

    /** Checks the saved pairing (or [code]) and updates [state]. If the PC moved to a new address, finds it again. */
    suspend fun check(code: PairingCode? = prefs.pairing.value): LinkState = withContext(Dispatchers.IO) {
        if (code == null) {
            _state.value = LinkState.NotPaired
            return@withContext LinkState.NotPaired
        }
        if (_state.value !is LinkState.Online) _state.value = LinkState.Checking
        var result = probe(code)
        if (result is LinkState.Offline && code.pcId.isNotBlank() && code == prefs.pairing.value) {
            // The PC's Wi-Fi address may have changed (router restart). Look for the same PC id.
            val moved = discover().firstOrNull { it.pcId == code.pcId && (it.host != code.host || it.port != code.port) }
            if (moved != null) {
                val updated = code.movedTo(moved.host, moved.port).copy(pcName = moved.name, shop = moved.shop)
                val again = probe(updated)
                if (again is LinkState.Online) {
                    prefs.savePairing(updated)
                    result = again
                }
            }
        }
        if (prefs.pairing.value == null || prefs.pairing.value?.key == code.key) _state.value = result
        result
    }

    private fun probe(code: PairingCode): LinkState {
        var result: LinkState = LinkState.Offline(PcClient.UNREACHABLE)
        for (r in routes()) {
            when (val s = r.client.status(code)) {
                is LinkStatus.Online -> {
                    preferWifi = r.name == "Wi-Fi"
                    return LinkState.Online(code.display, r.name)
                }
                is LinkStatus.Expired -> return LinkState.Expired(s.message)
                is LinkStatus.Failed -> result = LinkState.Offline(s.message)
                is LinkStatus.Unreachable -> Unit
            }
        }
        return result
    }

    /** QR from the PC: swaps its key for this phone's own lasting token (older PCs: keeps the key). */
    suspend fun connectQr(code: PairingCode): ConnectResult = withContext(Dispatchers.IO) {
        connect(code.host, code.port, key = code.key, digits = null, fallback = code)
    }

    /** A PC found on the Wi-Fi plus the 6-digit code shown in Connect phone on the PC. */
    suspend fun connectWithCode(pc: FoundPc, digits: String): ConnectResult = withContext(Dispatchers.IO) {
        if (digits.filter { it.isDigit() }.length != 6) return@withContext ConnectResult.Failed("Type the 6 digits shown on the PC.")
        connect(pc.host, pc.port, key = null, digits = digits, fallback = null)
    }

    private suspend fun connect(host: String, port: Int, key: String?, digits: String?, fallback: PairingCode?): ConnectResult {
        var last: ConnectResult = ConnectResult.Failed(PcClient.UNREACHABLE)
        for (r in routes()) {
            when (val out = r.client.pair(host, port, key, digits, prefs.phoneName.value)) {
                is PairResult.Paired -> {
                    preferWifi = r.name == "Wi-Fi"
                    prefs.savePairing(out.code)
                    _state.value = LinkState.Online(out.code.display, r.name)
                    return ConnectResult.Connected(out.code.display)
                }
                PairResult.NotSupported -> {
                    if (fallback == null) return ConnectResult.Failed("Update CopyDesk on the PC to use codes, or scan the QR.")
                    return when (val s = pair(fallback)) {
                        is LinkState.Online -> ConnectResult.Connected(s.pc)
                        is LinkState.Expired -> ConnectResult.Failed("This QR code has expired. Make a new QR on the PC and scan again.")
                        is LinkState.Offline -> ConnectResult.Failed(s.message)
                        else -> ConnectResult.Failed("The PC didn't answer. Try again.")
                    }
                }
                is PairResult.Refused -> return ConnectResult.Failed(out.message)
                is PairResult.Unreachable -> last = ConnectResult.Failed(out.reason)
            }
        }
        return last
    }

    /** Looks for CopyDesk PCs on every local network of the phone (Wi-Fi, hotspot, USB). */
    suspend fun discover(): List<FoundPc> = withContext(Dispatchers.IO) {
        val targets = broadcastAddresses()
        val found = runCatching { PcDiscovery(1500).discover(targets) }.getOrDefault(emptyList()).toMutableList()
        // On a Wi-Fi with no internet, Android may route the broadcast elsewhere: ask again bound to Wi-Fi.
        if (found.isEmpty()) {
            for (n in localNetworks()) {
                found += runCatching { PcDiscovery(1200).discover(targets, prepare = { s -> n.bindSocket(s) }) }.getOrDefault(emptyList())
            }
        }
        found.distinctBy { it.pcId.ifBlank { it.host } }
    }

    private fun broadcastAddresses(): List<InetAddress> = try {
        NetworkInterface.getNetworkInterfaces().toList()
            .filter { runCatching { it.isUp && !it.isLoopback }.getOrDefault(false) }
            .flatMap { it.interfaceAddresses }
            .filter { it.address is Inet4Address && PairingCode.isLanAddress(it.address.hostAddress ?: "") }
            .mapNotNull { it.broadcast }
    } catch (e: Exception) {
        emptyList()
    }

    /** Tries a new code from the QR; saves it only if the PC answers. */
    suspend fun pair(code: PairingCode): LinkState {
        val s = check(code)
        if (s is LinkState.Online) {
            prefs.savePairing(code)
            _state.value = s
        }
        return s
    }

    fun unpair() {
        prefs.clearPairing()
        _state.value = LinkState.NotPaired
    }

    /** The owner's phone sends an activation key to the connected shop PC, which activates online. */
    suspend fun sendActivationKey(key: String): Pair<Boolean, String> = withContext(Dispatchers.IO) {
        val code = prefs.pairing.value ?: return@withContext false to "This phone isn't connected to a shop PC yet."
        var last = false to PcClient.UNREACHABLE
        for (r in routes()) {
            last = r.client.sendActivationKey(code, key)
            if (last.second != PcClient.UNREACHABLE) return@withContext last
        }
        last
    }

    /** Called by the send queue for each photo. */
    suspend fun upload(item: QueueItem): SendOutcome = withContext(Dispatchers.IO) {
        val code = prefs.pairing.value ?: return@withContext SendOutcome.Failed("This phone isn't paired with a PC. Scan the QR on the PC.")
        var last: SendOutcome = SendOutcome.Failed(PcClient.UNREACHABLE)
        for (r in routes()) {
            val out = r.client.upload(code, item.file, item.side, prefs.phoneName.value, item.batch)
            when (out) {
                is SendOutcome.Sent -> {
                    preferWifi = r.name == "Wi-Fi"
                    _state.value = LinkState.Online(code.display, r.name)
                    return@withContext out
                }
                is SendOutcome.Expired -> {
                    _state.value = LinkState.Expired(out.message)
                    return@withContext out
                }
                is SendOutcome.Failed -> {
                    last = out
                    // A reply from the PC (wrong format, too large) won't change on another route.
                    if (out.message != PcClient.UNREACHABLE) return@withContext out
                }
            }
        }
        _state.value = LinkState.Offline(PcClient.UNREACHABLE)
        last
    }
}
