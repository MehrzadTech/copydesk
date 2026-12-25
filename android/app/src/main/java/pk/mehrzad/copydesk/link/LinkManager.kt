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
import pk.mehrzad.copydesk.core.link.LinkStatus
import pk.mehrzad.copydesk.core.link.PcClient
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

    /** Checks the saved pairing (or [code]) and updates [state]. */
    suspend fun check(code: PairingCode? = prefs.pairing.value): LinkState = withContext(Dispatchers.IO) {
        if (code == null) {
            _state.value = LinkState.NotPaired
            return@withContext LinkState.NotPaired
        }
        if (_state.value !is LinkState.Online) _state.value = LinkState.Checking
        var result: LinkState = LinkState.Offline(PcClient.UNREACHABLE)
        for (r in routes()) {
            when (val s = r.client.status(code)) {
                is LinkStatus.Online -> {
                    preferWifi = r.name == "Wi-Fi"
                    result = LinkState.Online(code.display, r.name)
                    break
                }
                is LinkStatus.Expired -> {
                    result = LinkState.Expired(s.message)
                    break
                }
                is LinkStatus.Failed -> result = LinkState.Offline(s.message)
                is LinkStatus.Unreachable -> Unit
            }
        }
        if (prefs.pairing.value == code || prefs.pairing.value == null) _state.value = result
        result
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

    /** Called by the send queue for each photo. */
    suspend fun upload(item: QueueItem): SendOutcome = withContext(Dispatchers.IO) {
        val code = prefs.pairing.value ?: return@withContext SendOutcome.Failed("This phone isn't paired with a PC. Scan the QR on the PC.")
        var last: SendOutcome = SendOutcome.Failed(PcClient.UNREACHABLE)
        for (r in routes()) {
            val out = r.client.upload(code, item.file, item.side, prefs.phoneName.value)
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
