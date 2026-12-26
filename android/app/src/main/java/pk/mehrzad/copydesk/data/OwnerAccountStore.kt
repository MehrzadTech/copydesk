package pk.mehrzad.copydesk.data

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import pk.mehrzad.copydesk.core.owner.CloudSession
import pk.mehrzad.copydesk.core.owner.CloudShop
import pk.mehrzad.copydesk.core.owner.Plan
import pk.mehrzad.copydesk.core.owner.SnapshotCache
import java.time.LocalDate

/** The signed-in owner, as kept on this phone. */
data class OwnerAccount(
    val token: String,
    val email: String,
    val name: String,
    val shops: List<CloudShop>,
    val selectedShopId: String?,
    val isAdmin: Boolean = false,
) {
    val selectedShop: CloudShop? get() = shops.firstOrNull { it.id == selectedShopId } ?: shops.firstOrNull()
}

/**
 * Owner sign-in on this phone: the CopyDesk session token, the shop list and the last snapshot of
 * each shop (so owner mode opens offline). Private app storage; backups are off for the app.
 */
class OwnerAccountStore(context: Context) : SnapshotCache {
    private val sp = context.getSharedPreferences("copydesk_owner", Context.MODE_PRIVATE)
    private val _account = MutableStateFlow(read())
    val account: StateFlow<OwnerAccount?> = _account.asStateFlow()

    val token: String? get() = _account.value?.token
    val selectedShopId: String? get() = _account.value?.selectedShop?.id

    fun save(session: CloudSession) {
        val keep = _account.value?.selectedShopId?.takeIf { id -> session.shops.any { it.id == id } }
        sp.edit()
            .putString(K_TOKEN, session.token)
            .putString(K_EMAIL, session.email)
            .putString(K_NAME, session.name)
            .putString(K_SHOPS, session.shops.joinToString("\n") { encode(it) })
            .putString(K_SELECTED, keep ?: session.shops.firstOrNull()?.id)
            .putBoolean(K_ADMIN, session.isAdmin)
            .apply()
        _account.value = read()
    }

    fun select(shopId: String) {
        sp.edit().putString(K_SELECTED, shopId).apply()
        _account.value = read()
    }

    fun signOut() {
        val shops = _account.value?.shops.orEmpty()
        val e = sp.edit().remove(K_TOKEN).remove(K_EMAIL).remove(K_NAME).remove(K_SHOPS).remove(K_SELECTED).remove(K_ADMIN)
        shops.forEach { e.remove(K_SNAP + it.id) }
        e.apply()
        _account.value = null
    }

    /** Payments taken at the counter with no internet, until they reach the cloud. */
    val collectQueue = object : pk.mehrzad.copydesk.core.owner.CollectQueueStore {
        override fun read(): String? = sp.getString("collect_queue", null)
        override fun write(json: String) { sp.edit().putString("collect_queue", json).apply() }
    }

    override fun read(shopId: String): String? = sp.getString(K_SNAP + shopId, null)

    override fun write(shopId: String, json: String) {
        sp.edit().putString(K_SNAP + shopId, json).apply()
    }

    private fun read(): OwnerAccount? {
        val token = sp.getString(K_TOKEN, null) ?: return null
        val shops = sp.getString(K_SHOPS, "").orEmpty().lines().filter { it.isNotBlank() }.mapNotNull { decode(it) }
        return OwnerAccount(token, sp.getString(K_EMAIL, "").orEmpty(), sp.getString(K_NAME, "").orEmpty(), shops,
            sp.getString(K_SELECTED, null), sp.getBoolean(K_ADMIN, false))
    }

    // One shop per line, fields separated by a tab (names never hold tabs or new lines).
    private fun encode(s: CloudShop): String = listOf(
        s.id, s.name.clean(), s.city.clean(), s.plan.name, if (s.ledgerSync) "1" else "0", s.validUntil?.toString().orEmpty(),
    ).joinToString("\t")

    private fun decode(line: String): CloudShop? {
        val f = line.split("\t")
        if (f.size < 6) return null
        return CloudShop(f[0], f[1], f[2], runCatching { Plan.valueOf(f[3]) }.getOrDefault(Plan.COUNTER), f[4] == "1",
            f[5].takeIf { it.isNotBlank() }?.let { runCatching { LocalDate.parse(it) }.getOrNull() })
    }

    private fun String.clean() = replace('\t', ' ').replace('\n', ' ')

    private companion object {
        const val K_TOKEN = "token"
        const val K_EMAIL = "email"
        const val K_NAME = "name"
        const val K_SHOPS = "shops"
        const val K_SELECTED = "selected_shop"
        const val K_SNAP = "snapshot_"
        const val K_ADMIN = "is_admin"
    }
}
