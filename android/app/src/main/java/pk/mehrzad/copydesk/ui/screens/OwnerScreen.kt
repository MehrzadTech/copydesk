package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.TabRowDefaults
import androidx.compose.material3.TabRowDefaults.tabIndicatorOffset
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.BuildConfig
import pk.mehrzad.copydesk.auth.GoogleResult
import pk.mehrzad.copydesk.auth.googleIdToken
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.core.owner.OwnerAlerts
import pk.mehrzad.copydesk.core.owner.OwnerRepository
import pk.mehrzad.copydesk.data.OwnerAccount
import pk.mehrzad.copydesk.core.owner.AlertLevel
import pk.mehrzad.copydesk.core.owner.JobLine
import pk.mehrzad.copydesk.core.owner.JobStatus
import pk.mehrzad.copydesk.core.owner.LicenceState
import pk.mehrzad.copydesk.core.owner.OwnerSnapshot
import pk.mehrzad.copydesk.core.util.Money
import pk.mehrzad.copydesk.ui.components.Banner
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.InfoRow
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.components.Stat
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.theme.Cd
import java.time.LocalDate
import java.time.format.DateTimeFormatter

private val DAY = DateTimeFormatter.ofPattern("d MMM yyyy")
private val CLOCK = DateTimeFormatter.ofPattern("h:mm a")

@Composable
fun OwnerScreen(container: AppContainer, onBack: () -> Unit, initialTab: Int = 0, startInDemo: Boolean = false) {
    val account by container.ownerAccount.account.collectAsState()
    var demo by rememberSaveable { mutableStateOf(startInDemo) }
    val acc = account
    when {
        demo -> OwnerDashboard(container, container.sampleOwner, null, onBack, initialTab,
            onLeaveDemo = { if (startInDemo) onBack() else demo = false })
        acc == null -> OwnerSignInScreen(container, onBack, onDemo = { demo = true })
        acc.shops.isEmpty() -> NoShopScreen(container, acc, onBack)
        else -> OwnerDashboard(container, container.cloudOwner, acc, onBack, initialTab, onLeaveDemo = null)
    }
}

/** Google sign-in for the shop owner. Only the owner's own Google email is checked against the shop. */
@Composable
private fun OwnerSignInScreen(container: AppContainer, onBack: () -> Unit, onDemo: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val configured = BuildConfig.GOOGLE_WEB_CLIENT_ID.isNotBlank()
    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(title = "Owner mode", subtitle = "Sign in to see your shop", onBack = onBack)
        if (!configured) Banner("Google sign-in isn't set up in this build yet. You can try owner mode with sample data.")
        error?.let { Banner(it.removePrefix("✓ "), bad = !it.startsWith("✓ ")) }
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            CdCard(title = "Your shop on your phone") {
                Text(
                    "See today's tokens, cash, digital payments and udhaar from the shop PC, plus your licence and devices. " +
                        "The PC sends totals only: customer names, phone numbers, ID cards and photos never leave the shop " +
                        "(names and balances only if you switch on ledger sync on the PC).",
                    style = MaterialTheme.typography.bodyMedium,
                )
                Text(tr("Sign in with the Google account whose email you gave Mehrzad Technologies for your shop."),
                    style = MaterialTheme.typography.bodySmall,
                )
                CdButton(
                    if (busy) "Signing in…" else "Sign in with Google",
                    onClick = {
                        error = null
                        busy = true
                        scope.launch {
                            when (val g = googleIdToken(context, BuildConfig.GOOGLE_WEB_CLIENT_ID)) {
                                is GoogleResult.Token -> try {
                                    val session = withContext(Dispatchers.IO) {
                                        container.cloud.signInWithGoogle(g.idToken, container.prefs.phoneName.value)
                                    }
                                    container.ownerAccount.save(session)
                                } catch (e: CloudException) {
                                    error = e.message
                                } catch (e: java.io.IOException) {
                                    error = "No internet. Connect and try again."
                                }
                                is GoogleResult.Failed -> error = g.message
                                GoogleResult.Cancelled -> Unit
                            }
                            busy = false
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                    kind = Kind.Primary,
                    enabled = configured && !busy,
                )
            }
            EmailSignInCard(
                container,
                onSignedIn = { container.ownerAccount.save(it) },
                onMessage = { text, bad -> error = text?.let { if (bad) it else "✓ $it" } },
            )
            CdButton("Try it with sample data", onClick = onDemo, modifier = Modifier.fillMaxWidth())
        }
    }
}

@Composable
private fun NoShopScreen(container: AppContainer, acc: OwnerAccount, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(title = "Owner mode", subtitle = acc.email, onBack = onBack)
        error?.let { Banner(it, bad = true) }
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            CdCard(title = "No shop on this account yet") {
                Text(
                    "You're signed in as ${acc.email}, but no CopyDesk shop lists this email as its owner. " +
                        "Ask Mehrzad Technologies to add this email to your shop, then check again.",
                    style = MaterialTheme.typography.bodyMedium,
                )
                CdButton(
                    if (busy) "Checking…" else "Check again",
                    onClick = {
                        busy = true
                        scope.launch {
                            try {
                                container.ownerAccount.save(withContext(Dispatchers.IO) { container.cloud.me(acc.token) })
                            } catch (e: CloudException) {
                                if (e.signedOut) container.ownerAccount.signOut() else error = e.message
                            } catch (e: java.io.IOException) {
                                error = "No internet. Connect and try again."
                            }
                            busy = false
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                    kind = Kind.Primary,
                    enabled = !busy,
                )
                CdButton("Sign out", onClick = { signOut(container, scope) }, modifier = Modifier.fillMaxWidth(), kind = Kind.Ghost)
            }
        }
    }
}

private fun signOut(container: AppContainer, scope: kotlinx.coroutines.CoroutineScope) {
    val token = container.ownerAccount.token
    container.ownerAccount.signOut()
    if (token != null) scope.launch(Dispatchers.IO) { container.cloud.signOut(token) }
}

@Composable
private fun OwnerDashboard(
    container: AppContainer,
    repo: OwnerRepository,
    acc: OwnerAccount?,
    onBack: () -> Unit,
    initialTab: Int,
    onLeaveDemo: (() -> Unit)?,
) {
    var snap by remember { mutableStateOf<OwnerSnapshot?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }
    var tab by remember { mutableIntStateOf(initialTab) }
    var menu by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val today = remember { LocalDate.now() }
    val shopId = acc?.selectedShop?.id
    LaunchedEffect(shopId, reload) {
        loading = true
        try {
            snap = withContext(Dispatchers.IO) { repo.load(today) }
            error = null
        } catch (e: CloudException) {
            if (e.signedOut && acc != null) {
                container.ownerAccount.signOut()
            } else {
                error = e.message
            }
        } catch (e: Exception) {
            error = "Couldn't load the shop: ${e.message ?: e.javaClass.simpleName}"
        }
        loading = false
        // Refresh the shop list now and then (new shops, renewed licences).
        if (acc != null && reload == 0) {
            runCatching { withContext(Dispatchers.IO) { container.cloud.me(acc.token) } }.getOrNull()
                ?.let { container.ownerAccount.save(it) }
        }
    }
    val tabs = listOf("Today", "Jobs", "Udhaar", "Licence")
    val context = LocalContext.current
    var note by remember { mutableStateOf<String?>(null) }
    var renew by remember { mutableStateOf(false) }
    val actions = LicenceActions(
        onCopy = { key ->
            val cm = context.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
            cm.setPrimaryClip(android.content.ClipData.newPlainText("CopyDesk key", key))
            note = "Key copied."
        },
        onSendToPc = { key ->
            note = "Sending the key to the shop PC…"
            scope.launch {
                val (ok, text) = container.link.sendActivationKey(key)
                note = if (ok) "✓ $text" else text
                if (ok) reload++
            }
        },
        onRenew = if (acc != null && !repo.isSample) ({ renew = true }) else null,
        pcPaired = container.prefs.pairing.value != null,
    )
    if (renew && acc != null && shopId != null) {
        RenewDialog(container, acc.token, shopId, snap?.licence?.pcs ?: 1, onClose = { msg -> renew = false; if (msg != null) note = "✓ $msg" })
    }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(
            title = "Owner mode",
            subtitle = snap?.let { "${it.shop.name} · ${it.shop.city} · ${it.shop.plan.label} plan" } ?: "Loading…",
            onBack = onBack,
            actions = {
                IconButton(onClick = { reload++ }, enabled = !loading) {
                    Icon(Icons.Filled.Refresh, contentDescription = "Refresh", tint = Color.White)
                }
                Box {
                    IconButton(onClick = { menu = true }) {
                        Icon(Icons.Filled.MoreVert, contentDescription = "More", tint = Color.White)
                    }
                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                        acc?.shops?.takeIf { it.size > 1 }?.forEach { shop ->
                            DropdownMenuItem(
                                text = { Text((if (shop.id == shopId) "✓ " else "") + shop.name + " · " + shop.city) },
                                onClick = { menu = false; container.ownerAccount.select(shop.id) },
                            )
                        }
                        if (acc != null) {
                            DropdownMenuItem(text = { Text("Sign out (${acc.email})") }, onClick = { menu = false; signOut(container, scope) })
                        }
                        if (onLeaveDemo != null) {
                            DropdownMenuItem(text = { Text(tr("Leave sample data")) }, onClick = { menu = false; onLeaveDemo() })
                        }
                    }
                }
            },
        )
        if (repo.isSample) {
            Banner("Sample data. Sign in with Google to see your own shop.")
        }
        snap?.let { s ->
            if (s.offline) Banner("No internet. Showing what this phone saved last time.")
            else if (!s.hasData) Banner("The shop PC hasn't sent anything for today yet. It sends every 15 minutes when online.")
        }
        error?.let { Banner(it, bad = true) }
        note?.let { Banner(it.removePrefix("✓ "), bad = !it.startsWith("✓ ") && !it.endsWith("…") && it != "Key copied.") }
        TabRow(
            selectedTabIndex = tab,
            containerColor = Color.White,
            contentColor = Cd.Pri,
            indicator = { pos ->
                TabRowDefaults.SecondaryIndicator(Modifier.tabIndicatorOffset(pos[tab]), color = Cd.Pri)
            },
            divider = { HorizontalDivider(color = Cd.Line) },
        ) {
            tabs.forEachIndexed { i, t ->
                Tab(
                    selected = tab == i,
                    onClick = { tab = i },
                    text = { Text(t, fontWeight = if (tab == i) FontWeight.SemiBold else FontWeight.Normal) },
                    selectedContentColor = Cd.Pri,
                    unselectedContentColor = Cd.Muted,
                )
            }
        }
        val s = snap
        if (s == null) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                if (loading) CircularProgressIndicator(color = Cd.Pri)
                else CdButton("Try again", onClick = { reload++ })
            }
            return@Column
        }
        LazyColumn(
            Modifier.weight(1f),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            when (tab) {
                0 -> todayTab(s)
                1 -> jobsTab(s)
                2 -> udhaarTab(s)
                else -> licenceTab(s, today, actions)
            }
            item {
                Text(
                    s.syncedAt?.let {
                        if (it.toLocalDate() == today) "Last synced from the shop PC at ${it.format(CLOCK)}."
                        else "Last synced from the shop PC on ${it.format(DAY)} at ${it.format(CLOCK)}."
                    } ?: "The shop PC hasn't synced yet.",
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.navigationBarsPadding(),
                )
            }
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.todayTab(s: OwnerSnapshot) {
    val t = s.totals
    item {
        CdCard(title = "Today", sub = t.date.format(DAY)) {
            Row(Modifier.fillMaxWidth()) {
                Stat("Tokens", "${t.jobs}", Modifier.weight(1f))
                Stat("Cash in", Money.rs(t.cashIn), Modifier.weight(1f))
            }
            Row(Modifier.fillMaxWidth()) {
                Stat("Digital", Money.rs(t.digitalIn), Modifier.weight(1f))
                Stat("New udhaar", Money.rs(t.newUdhaar), Modifier.weight(1f), valueColor = Cd.Warn)
            }
        }
    }
    item {
        CdCard(title = "Cash drawer", trailing = { if (t.closed) StatusChip("Closed", Cd.Ok) else StatusChip("Open", Cd.Pri) }) {
            InfoRow("Opening", Money.rs(t.opening))
            InfoRow("Cash in", Money.rs(t.cashIn))
            InfoRow("Cash out", Money.rs(t.cashOut))
            HorizontalDivider(color = Cd.Line)
            InfoRow("Expected in drawer", Money.rs(t.expectedCash))
            t.counted?.let { InfoRow("Counted", Money.rs(it)) }
            t.difference?.let { InfoRow("Difference", Money.rs(it), if (it == 0L) Cd.Ok else Cd.Bad) }
            InfoRow("Total udhaar owed", Money.rs(t.udhaarTotal), Cd.Warn)
        }
    }
    t.missedPages?.let { missed ->
        item {
            CdCard(title = "Missed billing", trailing = { if (missed >= OwnerAlerts.MISSED_WARN_FROM) StatusChip("Check", Cd.Bad) }) {
                InfoRow("Pages printed", "${t.printed}")
                InfoRow("Pages billed", "${t.printedBilled ?: 0}")
                HorizontalDivider(color = Cd.Line)
                InfoRow("Printed without a bill", "$missed", if (missed == 0) Cd.Ok else Cd.Bad)
                Text(
                    tr("The shop PC counts these while CopyDesk is open. ID cards count as one page. Photocopies count only when the copier's counter is typed on the PC."),
                    style = MaterialTheme.typography.bodySmall,
                )
            }
        }
    }
    if (s.alerts.isNotEmpty()) {
        item {
            CdCard(title = "Alerts") {
                s.alerts.forEach { a ->
                    Row(verticalAlignment = Alignment.Top) {
                        StatusChip(
                            when (a.level) { AlertLevel.BAD -> "Action"; AlertLevel.WARN -> "Soon"; AlertLevel.INFO -> "Info" },
                            when (a.level) { AlertLevel.BAD -> Cd.Bad; AlertLevel.WARN -> Cd.Warn; AlertLevel.INFO -> Cd.Pri },
                        )
                        Column(Modifier.padding(start = 10.dp)) {
                            Text(a.title, style = MaterialTheme.typography.titleSmall)
                            Text(a.body, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
            }
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.jobsTab(s: OwnerSnapshot) {
    val open = s.jobs.count { it.status == JobStatus.WAITING || it.status == JobStatus.WORKING || it.status == JobStatus.READY }
    val due = s.jobs.filter { it.status != JobStatus.CANCELLED }.sumOf { it.due }
    item {
        CdCard {
            Row(Modifier.fillMaxWidth()) {
                Stat("Open tokens", "$open", Modifier.weight(1f))
                Stat("Still due", Money.rs(due), Modifier.weight(1f), valueColor = if (due > 0) Cd.Warn else Cd.Text)
            }
            Text(tr("Token level only: customer names and ID images never leave the shop PC."), style = MaterialTheme.typography.bodySmall)
        }
    }
    items(s.jobs.sortedByDescending { it.tokenNo }, key = { it.tokenNo }) { j -> JobRow(j) }
}

@Composable
private fun JobRow(j: JobLine) {
    CdCard(padding = 12) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("#${j.tokenNo}", style = MaterialTheme.typography.titleMedium, color = Cd.Pri, modifier = Modifier.width(44.dp))
            Column(Modifier.weight(1f)) {
                Text(j.services, style = MaterialTheme.typography.titleSmall)
                Text(
                    "${j.time.format(CLOCK)} · ${Money.rs(j.total)}" + if (j.due > 0 && j.status != JobStatus.CANCELLED) " · due ${Money.rs(j.due)}" else "",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            StatusChip(j.status.label, Cd.status(j.status))
        }
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.udhaarTab(s: OwnerSnapshot) {
    if (!s.ledgerSyncOn) {
        item {
            CdCard(title = "Ledger sync is off") {
                Text(
                    "Total udhaar owed: ${Money.rs(s.totals.udhaarTotal)}. To see each customer's balance here, switch on ledger sync in the PC's Settings. It sends names and balances only, and can be switched off and wiped any time.",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        }
        return
    }
    item {
        CdCard {
            Stat("Total owed", Money.rs(s.udhaar.sumOf { it.balance }), valueColor = Cd.Warn)
            Text("${s.udhaar.size} customers with a balance. Names and balances only, from ledger sync.", style = MaterialTheme.typography.bodySmall)
        }
    }
    items(s.udhaar.sortedByDescending { it.balance }, key = { it.displayName }) { u ->
        CdCard(padding = 12) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(u.displayName, style = MaterialTheme.typography.titleSmall)
                    Text("Updated ${u.updatedOn.format(DAY)}", style = MaterialTheme.typography.bodySmall)
                }
                Text(Money.rs(u.balance), style = MaterialTheme.typography.titleMedium, color = Cd.Warn)
            }
        }
    }
}

/** What the Licence tab can do: copy a key, send it to the connected shop PC, renew or add PCs. */
class LicenceActions(
    val onCopy: (String) -> Unit,
    val onSendToPc: (String) -> Unit,
    val onRenew: (() -> Unit)?,
    val pcPaired: Boolean,
)

private fun androidx.compose.foundation.lazy.LazyListScope.licenceTab(s: OwnerSnapshot, today: LocalDate, actions: LicenceActions) {
    val l = s.licence
    val state = l.state(today)
    s.keys.forEach { k ->
        item {
            CdCard(
                title = "${k.plan.label} · ${k.pcs} PC${if (k.pcs > 1) "s" else ""}",
                sub = "Until ${k.validUntil.format(DAY)} · ${k.pcsUsed} of ${k.pcs} PCs activated",
            ) {
                k.expiryLine(l.warnDays)?.let { Text(it, color = Cd.Warn, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold) }
                k.activationKey?.let { key ->
                    Text(tr("Activation key"), style = MaterialTheme.typography.bodySmall)
                    Text(key, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Cd.Text)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        CdButton("Copy", onClick = { actions.onCopy(key) })
                        if (k.pcsUsed < k.pcs) {
                            CdButton("Send to shop PC", onClick = { actions.onSendToPc(key) }, kind = Kind.Primary, enabled = actions.pcPaired)
                        }
                    }
                    if (k.pcsUsed < k.pcs && !actions.pcPaired) {
                        Text(tr("Connect this phone to the shop PC (Home › Connect to Desktop) to activate it from here, or type the key on the PC."),
                            style = MaterialTheme.typography.bodySmall)
                    }
                }
                if (k.pcsUsed >= k.pcs) {
                    Text(tr("All PC places are in use. Add PCs with Renew, or ask Mehrzad Technologies to free a replaced PC."), style = MaterialTheme.typography.bodySmall)
                }
            }
        }
    }
    actions.onRenew?.let { renew ->
        item { CdButton("Renew or add PCs", onClick = renew, modifier = Modifier.fillMaxWidth(), kind = Kind.Primary) }
    }
    item {
        CdCard(
            title = "${l.plan.label} plan",
            trailing = {
                StatusChip(
                    state.label,
                    when (state) { LicenceState.VALID -> Cd.Ok; LicenceState.GRACE -> Cd.Warn; LicenceState.EXPIRED, LicenceState.STOPPED -> Cd.Bad },
                )
            },
        ) {
            InfoRow("Valid until", l.validUntil.format(DAY))
            val left = l.daysLeft(today)
            InfoRow(
                if (left >= 0) "Days left" else "Days past end",
                "${kotlin.math.abs(left)}",
                if (left > 15) Cd.Text else Cd.Warn,
            )
            InfoRow("PCs on this licence", "${l.pcs}")
            InfoRow("Grace period", "${l.graceDays} days")
            l.lastCheckIn?.let { InfoRow("PC last checked the licence", if (it.toLocalDate() == today) "today ${it.format(CLOCK)}" else it.format(DAY)) }
            Text(tr("Renew here or on copydesk.mehrzad.pk. The shop PC picks up a renewal within a few hours of being online and keeps working through the grace period."), style = MaterialTheme.typography.bodySmall)
        }
    }
    item {
        CdCard(title = "Devices on this licence", sub = "${l.pcs} PC${if (l.pcs > 1) "s" else ""}, up to 2 capture phones each, owner phones") {
            l.devices.forEach { d ->
                InfoRow(
                    "${d.name} · ${d.kind.label}",
                    d.lastSeen?.let { if (it.toLocalDate() == today) "seen ${it.format(CLOCK)}" else "seen ${it.toLocalDate().format(DAY)}" } ?: "never seen",
                )
            }
        }
    }
}
