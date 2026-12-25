package pk.mehrzad.copydesk.ui.screens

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
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.core.owner.AlertLevel
import pk.mehrzad.copydesk.core.owner.JobLine
import pk.mehrzad.copydesk.core.owner.JobStatus
import pk.mehrzad.copydesk.core.owner.LicenceState
import pk.mehrzad.copydesk.core.owner.OwnerSnapshot
import pk.mehrzad.copydesk.core.util.Money
import pk.mehrzad.copydesk.ui.components.Banner
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.InfoRow
import pk.mehrzad.copydesk.ui.components.Stat
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.theme.Cd
import java.time.LocalDate
import java.time.format.DateTimeFormatter

private val DAY = DateTimeFormatter.ofPattern("d MMM yyyy")
private val CLOCK = DateTimeFormatter.ofPattern("h:mm a")

@Composable
fun OwnerScreen(container: AppContainer, onBack: () -> Unit, initialTab: Int = 0) {
    var snap by remember { mutableStateOf<OwnerSnapshot?>(null) }
    var tab by remember { mutableIntStateOf(initialTab) }
    val today = remember { LocalDate.now() }
    LaunchedEffect(Unit) { snap = container.owner.load(today) }
    val tabs = listOf("Today", "Jobs", "Udhaar", "Licence")

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(
            title = "Owner mode",
            subtitle = snap?.let { "${it.shop.name} · ${it.shop.city} · ${it.shop.plan.label} plan" } ?: "Loading…",
            onBack = onBack,
        )
        if (container.owner.isSample) {
            Banner("Sample data. Owner sign-in and live totals need the CopyDesk cloud account, which isn't connected in this build.")
        }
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
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator(color = Cd.Pri) }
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
                else -> licenceTab(s, today)
            }
            item {
                Text(
                    s.syncedAt?.let { "Last synced from the shop PC at ${it.format(CLOCK)}." } ?: "Not synced yet.",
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
            Text("Token level only: customer names and ID images never leave the shop PC.", style = MaterialTheme.typography.bodySmall)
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

private fun androidx.compose.foundation.lazy.LazyListScope.licenceTab(s: OwnerSnapshot, today: LocalDate) {
    val l = s.licence
    val state = l.state(today)
    item {
        CdCard(
            title = "${l.plan.label} plan",
            trailing = {
                StatusChip(
                    state.label,
                    when (state) { LicenceState.VALID -> Cd.Ok; LicenceState.GRACE -> Cd.Warn; LicenceState.EXPIRED -> Cd.Bad },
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
            InfoRow("Grace period", "${l.graceDays} days")
            Text("Renew on the CopyDesk website. Renewal needs internet; the shop PC keeps working through the grace period.", style = MaterialTheme.typography.bodySmall)
        }
    }
    item {
        CdCard(title = "Devices on this licence", sub = "1 PC, up to 2 capture phones, 1 owner phone") {
            l.devices.forEach { d ->
                InfoRow(
                    "${d.name} · ${d.kind.label}",
                    d.lastSeen?.let { if (it.toLocalDate() == today) "seen ${it.format(CLOCK)}" else "seen ${it.toLocalDate().format(DAY)}" } ?: "never seen",
                )
            }
        }
    }
}
