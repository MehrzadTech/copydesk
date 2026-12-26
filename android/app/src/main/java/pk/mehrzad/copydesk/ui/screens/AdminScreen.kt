package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.compose.ui.Alignment
import androidx.compose.material3.FilterChip
import android.net.Uri
import android.content.Intent
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.core.owner.AdminOrder
import pk.mehrzad.copydesk.core.owner.AdminOverview
import pk.mehrzad.copydesk.core.owner.AdminShop
import pk.mehrzad.copydesk.core.owner.IssuedKey
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.ui.components.Banner
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.components.Stat
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.theme.Cd

private val METHOD = mapOf("jazzcash" to "JazzCash", "easypaisa" to "Easypaisa", "bank" to "Bank", "raast" to "Raast", "cash" to "Cash")
private val PLAN = mapOf("counter" to "Basic", "id_desk" to "ID desk", "pro" to "Pro", "trial" to "Trial")

/** Admin for Mehrzad Technologies: payments to approve, shops, licences and activation keys. The server checks the email. */
@Composable
fun AdminScreen(container: AppContainer, onBack: () -> Unit, onOwner: () -> Unit) {
    val account by container.ownerAccount.account.collectAsStateWithLifecycle()
    val token = account?.token
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var tab by remember { mutableIntStateOf(0) }
    var overview by remember { mutableStateOf<AdminOverview?>(null) }
    var orders by remember { mutableStateOf<List<AdminOrder>>(emptyList()) }
    var shops by remember { mutableStateOf<List<AdminShop>>(emptyList()) }
    var error by remember { mutableStateOf<String?>(null) }
    var info by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf<Pair<AdminOrder, Boolean>?>(null) }
    var monthsFor by remember { mutableStateOf<Pair<AdminShop, Boolean>?>(null) } // shop, issue (false = renew)
    var key by remember { mutableStateOf<IssuedKey?>(null) }

    fun load() {
        val t = token ?: return
        loading = true
        scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    overview = container.cloud.adminOverview(t)
                    orders = container.cloud.adminOrders(t)
                    shops = container.cloud.adminShops(t)
                }
                error = null
            } catch (e: CloudException) {
                error = e.message
            } catch (e: java.io.IOException) {
                error = "No internet. Connect and try again."
            }
            loading = false
        }
    }

    fun act(block: suspend (String) -> String) {
        val t = token ?: return
        scope.launch {
            try {
                info = withContext(Dispatchers.IO) { block(t) }
                error = null
                load()
            } catch (e: CloudException) {
                error = e.message
            } catch (e: java.io.IOException) {
                error = "No internet. Connect and try again."
            }
        }
    }

    LaunchedEffect(token) { load() }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(title = "Admin", subtitle = account?.email ?: "", onBack = onBack, actions = {
            TextButton(onClick = { load() }) { Text(if (loading) "Loading…" else "Refresh", color = Color.White) }
        })
        error?.let { Banner(it, bad = true) }
        info?.let { Banner(it) }
        TabRow(selectedTabIndex = tab, containerColor = Color.White) {
            listOf("Payments", "Shops", "Shops' day").forEachIndexed { i, t ->
                Tab(selected = tab == i, onClick = { if (i == 2) onOwner() else tab = i }, text = { Text(t) })
            }
        }
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            overview?.let { o ->
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Stat("To check", "${o.pendingOrders}", Modifier.weight(1f), if (o.pendingOrders > 0) Cd.Warn else Cd.Text)
                    Stat("Shops", "${o.shops}", Modifier.weight(1f))
                    Stat("Active", "${o.activeLicences}", Modifier.weight(1f))
                }
            }
            if (tab == 0) {
                if (orders.isEmpty() && !loading) Text(tr("No payments are waiting for a check."), style = MaterialTheme.typography.bodyMedium)
                orders.forEach { o ->
                    CdCard(title = o.shopName, sub = o.shopId) {
                        Text("${o.packageName} · ${o.periodLabel} · ${o.pcs} PC${if (o.pcs > 1) "s" else ""} · Rs ${"%,d".format(o.amount)}", style = MaterialTheme.typography.titleSmall)
                        Text("${METHOD[o.method] ?: o.method} · ref ${o.reference}", style = MaterialTheme.typography.bodyMedium)
                        Text("${o.ownerEmail} · ${o.createdAt.replace('T', ' ').take(16)} UTC", style = MaterialTheme.typography.bodySmall)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            CdButton("Approve", { confirm = o to true }, Modifier.weight(1f), Kind.Primary)
                            CdButton("Reject", { confirm = o to false }, Modifier.weight(1f))
                        }
                    }
                }
            } else {
                shops.forEach { s ->
                    CdCard(title = s.name, sub = s.id) {
                        Text(listOf(s.city, s.ownerEmail).filter { it.isNotBlank() }.joinToString(" · "), style = MaterialTheme.typography.bodySmall)
                        Row {
                            if (s.licenceId == null) {
                                StatusChip("No licence", Cd.Muted)
                            } else {
                                StatusChip(
                                    if (s.status == "revoked") "Stopped" else "${PLAN[s.plan] ?: s.plan} until ${s.validUntil}",
                                    if (s.status == "revoked") Cd.Bad else Cd.Ok,
                                )
                            }
                        }
                        if (s.licenceId != null) {
                            Text("${s.pcsUsed} of ${s.pcs} PC${if (s.pcs > 1) "s" else ""} activated" + (s.lastCheckin?.let { " · seen ${it.take(10)}" } ?: ""),
                                style = MaterialTheme.typography.bodySmall)
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (s.licenceId == null || s.status == "revoked") {
                                CdButton("Issue licence", { monthsFor = s to true }, Modifier.weight(1f), Kind.Primary)
                            } else {
                                CdButton("Renew", { monthsFor = s to false }, Modifier.weight(1f))
                                CdButton("Extra key", { monthsFor = s to true }, Modifier.weight(1f))
                            }
                        }
                    }
                }
                Text(tr("Client records, key log, freeing a PC, prices and rules: copydesk.mehrzad.pk/admin"), style = MaterialTheme.typography.bodySmall)
            }
            Text(tr(" "), modifier = Modifier.navigationBarsPadding())
        }
    }

    confirm?.let { (o, approve) ->
        AlertDialog(
            onDismissRequest = { confirm = null },
            title = { Text(if (approve) "Approve this payment?" else "Reject this payment?") },
            text = {
                Text(
                    if (approve) "${o.shopName}: ${o.packageName}, ${o.periodLabel}, ${o.pcs} PC(s), Rs ${"%,d".format(o.amount)}. Check that reference ${o.reference} reached your ${METHOD[o.method] ?: o.method} account first."
                    else "The owner sees \"No payment found with this reference\" on My account.",
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirm = null
                    act { t -> container.cloud.decideOrder(t, o.id, approve, if (approve) "" else "No payment found with this reference.") }
                }) { Text(if (approve) "Approve" else "Reject", color = if (approve) Cd.Pri else Cd.Bad) }
            },
            dismissButton = { TextButton(onClick = { confirm = null }) { Text(tr("Cancel")) } },
            containerColor = Color.White,
        )
    }

    monthsFor?.let { (s, issue) ->
        var pcs by remember(s.id) { mutableIntStateOf(s.pcs.coerceAtLeast(1)) }
        var reason by remember(s.id) { mutableStateOf(if (s.licenceId != null && s.status != "revoked") "extra" else "new") }
        AlertDialog(
            onDismissRequest = { monthsFor = null },
            title = { Text(if (issue) "Key for ${s.name}" else "Renew ${s.name}") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        if (issue) "Pick the PCs and the time. The key is made at once, logged, and shows on the shop's My account and phone app."
                        else "How much time to add? The PC picks it up at its next check-in.",
                    )
                    if (issue) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(tr("PCs"), modifier = Modifier.weight(1f))
                            TextButton(onClick = { if (pcs > 1) pcs-- }) { Text(tr("−")) }
                            Text("$pcs", fontWeight = FontWeight.Bold)
                            TextButton(onClick = { if (pcs < 20) pcs++ }) { Text(tr("+")) }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            listOf("new" to "New", "extra" to "Extra", "free" to "Free", "replacement" to "Replace").forEach { (id, label) ->
                                FilterChip(selected = reason == id, onClick = { reason = id }, label = { Text(label, fontSize = 12.sp) })
                            }
                        }
                    }
                }
            },
            confirmButton = {
                Row {
                    listOf(1, 3, 12).forEach { m ->
                        TextButton(onClick = {
                            monthsFor = null
                            if (issue) {
                                val t = token
                                if (t != null) scope.launch {
                                    try {
                                        key = withContext(Dispatchers.IO) { container.cloud.issueLicence(t, s.id, m, pcs, reason) }
                                        load()
                                    } catch (e: CloudException) {
                                        error = e.message
                                    } catch (e: java.io.IOException) {
                                        error = "No internet. Connect and try again."
                                    }
                                }
                            } else {
                                act { t -> "Renewed until " + container.cloud.renewLicence(t, s.licenceId!!, m) + "." }
                            }
                        }) { Text(if (m == 12) "1 year" else "$m mo") }
                    }
                }
            },
            dismissButton = { TextButton(onClick = { monthsFor = null }) { Text(tr("Cancel")) } },
            containerColor = Color.White,
        )
    }

    key?.let { k ->
        AlertDialog(
            onDismissRequest = { key = null },
            title = { Text("Key for ${k.shopName.ifBlank { "the shop" }}") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(k.key, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.Bold, fontSize = 18.sp)
                    Text("${k.pcs} PC${if (k.pcs > 1) "s" else ""}" + (if (k.validUntil.isNotBlank()) " · until ${k.validUntil}" else ""), style = MaterialTheme.typography.bodySmall)
                    Text(tr("It also shows on the shop's My account and in their phone app."), style = MaterialTheme.typography.bodySmall)
                }
            },
            confirmButton = {
                Row {
                    k.whatsAppUrl()?.let { url ->
                        TextButton(onClick = {
                            try {
                                context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                            } catch (e: android.content.ActivityNotFoundException) {
                                info = "WhatsApp isn't installed. Use Copy."
                            }
                        }) { Text(tr("WhatsApp")) }
                    }
                    TextButton(onClick = {
                        (context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("CopyDesk key", k.key))
                        key = null
                        info = "Key copied."
                    }) { Text(tr("Copy and close")) }
                }
            },
            containerColor = Color.White,
        )
    }
}
