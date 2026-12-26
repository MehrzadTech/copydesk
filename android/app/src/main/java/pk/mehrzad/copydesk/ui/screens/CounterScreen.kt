package pk.mehrzad.copydesk.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.TabRowDefaults
import androidx.compose.material3.TabRowDefaults.tabIndicatorOffset
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.core.owner.CounterJob
import pk.mehrzad.copydesk.core.owner.CounterView
import pk.mehrzad.copydesk.core.owner.PaperType
import pk.mehrzad.copydesk.core.owner.RateItem
import pk.mehrzad.copydesk.core.owner.ShopRates
import pk.mehrzad.copydesk.core.util.Money
import pk.mehrzad.copydesk.ui.components.Banner
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.InfoRow
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.components.Stat
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.i18n.tr
import pk.mehrzad.copydesk.ui.theme.Cd
import java.io.IOException
import java.time.LocalDate
import java.time.format.DateTimeFormatter

private val CLOCK = DateTimeFormatter.ofPattern("h:mm a")
private val METHODS = listOf("cash" to "Cash", "easypaisa" to "Easypaisa", "jazzcash" to "JazzCash", "raast" to "Raast", "bank" to "Bank", "card" to "Card")

/**
 * Counter mode for shops with no PC at the counter: the live list of every PC's jobs (latest first),
 * taking the money for them, each PC's totals, and the shop's rates for all PCs.
 * No pop-ups: a job opens in place, and payments never ask "are you sure".
 */
@Composable
fun CounterScreen(container: AppContainer, onBack: () -> Unit, onOwner: () -> Unit) {
    val account by container.ownerAccount.account.collectAsState()
    val acc = account
    if (acc == null || acc.shops.isEmpty()) {
        Column(Modifier.fillMaxSize().background(Cd.Bg)) {
            BrandBar(title = tr("Counter"), onBack = onBack)
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                CdCard(title = tr("Sign in as the shop owner")) {
                    Text(tr("Counter mode shows every PC's jobs and takes the bills. Sign in with the shop owner's account first."),
                        style = MaterialTheme.typography.bodyMedium)
                    CdButton(tr("Owner sign-in"), onOwner, Modifier.fillMaxWidth(), Kind.Primary)
                }
            }
        }
        return
    }
    val scope = rememberCoroutineScope()
    var view by remember { mutableStateOf<CounterView?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }
    var tab by rememberSaveable { mutableIntStateOf(0) }
    var refreshTick by remember { mutableIntStateOf(0) }
    val today = LocalDate.now()

    suspend fun reload() {
        try {
            view = withContext(Dispatchers.IO) { container.counter.load(LocalDate.now()) }
            error = null
        } catch (e: CloudException) {
            if (e.signedOut) container.ownerAccount.signOut()
            error = e.message
        } catch (e: IOException) {
            error = tr("No internet. Connect and try again.")
        }
    }
    LaunchedEffect(acc.selectedShopId, refreshTick) {
        while (true) {
            reload()
            delay(20_000)
        }
    }
    // Short notices clear themselves; nothing has to be closed by hand.
    LaunchedEffect(notice) { if (notice != null) { delay(5_000); notice = null } }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(
            title = tr("Counter"),
            subtitle = acc.selectedShop?.name,
            onBack = onBack,
            actions = { IconButton(onClick = { refreshTick++ }) { Icon(Icons.Filled.Refresh, contentDescription = tr("Refresh"), tint = Cd.SideText) } },
        )
        val v = view
        if (v?.offline == true) Banner(tr("No internet: showing the last list. Payments you take wait on this phone and go when the internet is back."))
        error?.let { Banner(it, bad = true) }
        notice?.let { Banner(it) }
        if (v != null) {
            Row(Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 16.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                Stat(tr("Jobs"), v.jobs.count { !it.cancelled }.toString(), Modifier.weight(1f))
                Stat(tr("Billed"), Money.rs(v.totalBilled), Modifier.weight(1.3f))
                Stat(tr("To collect"), Money.rs(v.totalDue.coerceAtLeast(0)), Modifier.weight(1.3f), valueColor = if (v.totalDue > 0) Cd.Warn else Cd.Ok)
            }
        }
        val tabs = listOf(tr("Live jobs"), tr("PCs"), tr("Rates"))
        TabRow(
            selectedTabIndex = tab, containerColor = Color.White, contentColor = Cd.Pri,
            indicator = { pos -> TabRowDefaults.SecondaryIndicator(Modifier.tabIndicatorOffset(pos[tab]), color = Cd.Pri) },
            divider = { HorizontalDivider(color = Cd.Line) },
        ) { tabs.forEachIndexed { i, t -> Tab(selected = tab == i, onClick = { tab = i }, text = { Text(t) }) } }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            when {
                v == null && error == null -> Text(tr("Loading…"), style = MaterialTheme.typography.bodyMedium)
                v == null -> Unit
                tab == 0 -> LiveJobs(v, onCollect = { job, method, amount, customer ->
                    scope.launch {
                        try {
                            val sent = withContext(Dispatchers.IO) { container.counter.collect(job, v.day, method, amount, customer) }
                            notice = if (sent) "✓ " + tr("Sent to") + " " + job.pcName + ". " + tr("It records the payment within a minute.")
                            else tr("Saved on this phone. It goes to the PC when the internet is back.")
                            reload()
                        } catch (e: IllegalArgumentException) {
                            error = tr(e.message ?: "Enter the amount.")
                        } catch (e: CloudException) {
                            error = e.message
                        }
                    }
                })
                tab == 1 -> PcList(v)
                else -> RatesEditor(container, onNotice = { notice = it })
            }
            Spacer(Modifier.height(8.dp).navigationBarsPadding())
        }
    }
}

@Composable
private fun LiveJobs(v: CounterView, onCollect: (CounterJob, String, Long, String) -> Unit) {
    var onlyDue by rememberSaveable { mutableStateOf(true) }
    var pcFilter by rememberSaveable { mutableStateOf("") }
    var open by rememberSaveable { mutableStateOf("") }
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        FilterChip(selected = onlyDue, onClick = { onlyDue = true }, label = { Text(tr("To collect")) })
        FilterChip(selected = !onlyDue, onClick = { onlyDue = false }, label = { Text(tr("All jobs")) })
        FilterChip(selected = pcFilter == "", onClick = { pcFilter = "" }, label = { Text(tr("All PCs")) })
        v.pcs.forEach { p -> FilterChip(selected = pcFilter == p.pc, onClick = { pcFilter = p.pc }, label = { Text(p.name) }) }
    }
    val list = v.jobs.filter { (pcFilter == "" || it.pc == pcFilter) && (!onlyDue || v.stillDue(it) > 0) }
    if (list.isEmpty()) {
        Text(if (onlyDue) tr("Nothing to collect right now. New jobs show here within a minute of the PC saving them.") else tr("No jobs yet today."),
            style = MaterialTheme.typography.bodyMedium, color = Cd.Muted)
    }
    list.forEach { job ->
        JobCard(job, v.stillDue(job), v.pendingFor(job), open == job.key, onToggle = { open = if (open == job.key) "" else job.key },
            onCollect = { m, a, c -> open = ""; onCollect(job, m, a, c) })
    }
    val recent = v.collections.take(8)
    if (recent.isNotEmpty()) {
        Text(tr("Payments taken here"), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 8.dp))
        CdCard(padding = 12) {
            recent.forEach { c ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("${c.pcName} · ${tr("Token")} ${c.tokenNo} · ${tr(METHODS.firstOrNull { it.first == c.method }?.second ?: "Udhaar")}",
                        style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                    Text(Money.rs(c.amount), style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
                    Spacer(Modifier.width(8.dp))
                    when (c.state) {
                        "recorded" -> StatusChip(tr("On the PC"), Cd.Ok)
                        "failed" -> StatusChip(tr("Not recorded"), Cd.Bad)
                        "queued" -> StatusChip(tr("On this phone"), Cd.Warn)
                        else -> StatusChip(tr("Sending"), Cd.Pri)
                    }
                }
                if (c.state == "failed" && c.result.isNotBlank()) Text(c.result, style = MaterialTheme.typography.bodySmall, color = Cd.Bad)
            }
        }
    }
}

@Composable
private fun JobCard(job: CounterJob, due: Long, pending: Long, open: Boolean, onToggle: () -> Unit, onCollect: (String, Long, String) -> Unit) {
    CdCard(Modifier.fillMaxWidth().clickable(onClick = onToggle), padding = 12) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("${job.pcName} · ${tr("Token")} ${job.tokenNo} · ${job.time.format(CLOCK)}", style = MaterialTheme.typography.bodySmall, color = Cd.Muted)
                Text(job.services, style = MaterialTheme.typography.bodyLarge, maxLines = 2)
                if (job.staff.isNotBlank() || job.customer.isNotBlank()) {
                    Text(listOf(job.staff, job.customer).filter { it.isNotBlank() }.joinToString(" · "), style = MaterialTheme.typography.bodySmall)
                }
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(Money.rs(job.total), style = MaterialTheme.typography.titleMedium)
                when {
                    job.cancelled -> StatusChip(tr("Cancelled"), Cd.Delivered)
                    due > 0 -> StatusChip(tr("Due") + " " + Money.rs(due), Cd.Warn)
                    pending > 0 -> StatusChip(tr("Sending"), Cd.Pri)
                    else -> StatusChip(tr("Paid"), Cd.Ok)
                }
            }
        }
        if (due > 0 && !open) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                CdButton(tr("Cash") + " " + Money.rs(due), { onCollect("cash", due, "") }, Modifier.weight(1f), Kind.Success)
                CdButton(tr("Other…"), onToggle, Modifier.weight(0.7f))
            }
        }
        if (due > 0 && open) {
            var amount by remember(job.key) { mutableStateOf(due.toString()) }
            var name by remember(job.key) { mutableStateOf(job.customer) }
            OutlinedTextField(amount, { amount = it.filter(Char::isDigit).take(8) }, label = { Text(tr("Amount (Rs)")) }, singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
            val amt = amount.toLongOrNull() ?: 0L
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                METHODS.forEach { (code, label) -> CdButton(tr(label), { onCollect(code, amt, "") }, enabled = amt > 0, kind = if (code == "cash") Kind.Success else Kind.Default) }
            }
            OutlinedTextField(name, { name = it.take(60) }, label = { Text(tr("Customer name (for udhaar)")) }, singleLine = true, modifier = Modifier.fillMaxWidth())
            CdButton(tr("Put on udhaar"), { onCollect("udhaar", amt, name) }, Modifier.fillMaxWidth(), enabled = amt > 0 && name.isNotBlank())
        }
    }
}

@Composable
private fun PcList(v: CounterView) {
    if (v.pcs.isEmpty()) Text(tr("No PC has sent today's work yet."), style = MaterialTheme.typography.bodyMedium, color = Cd.Muted)
    v.pcs.forEach { p ->
        val owed = v.jobs.filter { it.pc == p.pc }.sumOf { v.stillDue(it) }
        CdCard(title = p.name, sub = p.updatedAt?.let { runCatching { java.time.Instant.parse(it).atZone(java.time.ZoneId.systemDefault()).format(CLOCK) }.getOrNull() }?.let { tr("Updated") + " " + it }) {
            InfoRow(tr("Jobs"), p.jobs.toString())
            InfoRow(tr("Billed"), Money.rs(p.billed))
            InfoRow(tr("Cash"), Money.rs(p.cashIn))
            InfoRow(tr("Easypaisa, JazzCash, bank"), Money.rs(p.digitalIn))
            InfoRow(tr("New udhaar"), Money.rs(p.newUdhaar))
            InfoRow(tr("To collect"), Money.rs(owed), if (owed > 0) Cd.Warn else Cd.Text)
            InfoRow(tr("Pages printed"), p.pages.toString())
            if (p.stockLow.isNotEmpty()) Text(tr("Running low") + ": " + p.stockLow.joinToString(", "), style = MaterialTheme.typography.bodySmall, color = Cd.Bad)
        }
    }
}

@Composable
private fun RatesEditor(container: AppContainer, onNotice: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var base by remember { mutableStateOf<ShopRates?>(null) }
    var err by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val rows = remember { mutableStateListOf<RateItem>() }
    val papers = remember { mutableStateListOf<PaperType>() }
    var newPaper by remember { mutableStateOf("") }

    fun take(r: ShopRates) { base = r; rows.clear(); rows.addAll(r.rates); papers.clear(); papers.addAll(r.papers) }
    LaunchedEffect(Unit) {
        try { take(withContext(Dispatchers.IO) { container.counter.rates() }) } catch (e: CloudException) { err = e.message } catch (e: IOException) { err = tr("No internet. Connect and try again.") }
    }
    err?.let { Banner(it, bad = true) }
    val b = base ?: run { if (err == null) Text(tr("Loading…")); return }
    if (b.empty) {
        CdCard { Text(tr("The shop's rates aren't shared yet. Open CopyDesk on the Main PC once with the internet on; its rates then show here."), style = MaterialTheme.typography.bodyMedium) }
        return
    }
    Text(tr("Rates for every PC in the shop. A change here reaches the PCs within a minute."), style = MaterialTheme.typography.bodySmall, color = Cd.Muted)
    rows.forEachIndexed { i, r ->
        CdCard(padding = 12) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(tr(r.en), style = MaterialTheme.typography.bodyLarge)
                    if (r.paper.isNotEmpty()) Text(papers.firstOrNull { it.code == r.paper }?.name ?: r.paper, style = MaterialTheme.typography.bodySmall, color = Cd.Muted)
                }
                Switch(checked = r.active, onCheckedChange = { rows[i] = r.copy(active = it) })
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                PriceField(tr("Rs per") + " " + tr(r.unit), r.price, Modifier.weight(1f)) { rows[i] = r.copy(price = it ?: 0.0) }
                PriceField(tr("Bulk Rs"), r.bulkPrice, Modifier.weight(1f)) { rows[i] = r.copy(bulkPrice = it) }
                PriceField(tr("Bulk from"), r.bulkFrom?.toDouble(), Modifier.weight(1f)) { rows[i] = r.copy(bulkFrom = it?.toInt()) }
            }
        }
    }
    CdCard(title = tr("Paper types")) {
        papers.forEach { p -> Text("• " + p.name, style = MaterialTheme.typography.bodyMedium) }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(newPaper, { newPaper = it.take(40) }, label = { Text(tr("New paper, e.g. Glossy")) }, singleLine = true, modifier = Modifier.weight(1f))
            CdButton(tr("Add"), {
                val code = newPaper.lowercase().filter { it.isLetterOrDigit() }.take(20)
                if (code.isNotEmpty() && papers.none { it.code == code }) {
                    papers.add(PaperType(code, newPaper.trim()))
                    // A rate for the new paper on each print and copy service, starting at the normal price.
                    rows.filter { '.' !in it.code && it.unit == "page" }.forEach { s ->
                        rows.add(s.copy(code = s.code + "." + code, en = s.en + " (" + newPaper.trim() + ")", bulkPrice = null, bulkFrom = null))
                    }
                    newPaper = ""
                }
            }, enabled = newPaper.isNotBlank())
        }
    }
    CdButton(if (busy) tr("Saving…") else tr("Save for all PCs"), {
        busy = true
        scope.launch {
            try {
                take(withContext(Dispatchers.IO) { container.counter.saveRates(b, rows.toList(), papers.toList()) })
                onNotice("✓ " + tr("Saved. Every PC takes the new rates within a minute."))
                err = null
            } catch (e: CloudException) {
                err = e.message
                if (e.code == "changed") runCatching { take(withContext(Dispatchers.IO) { container.counter.rates() }) }
            } catch (e: IOException) {
                err = tr("No internet. Connect and try again.")
            }
            busy = false
        }
    }, Modifier.fillMaxWidth(), Kind.Primary, enabled = !busy)
}

@Composable
private fun PriceField(label: String, value: Double?, modifier: Modifier, onChange: (Double?) -> Unit) {
    var text by remember(value == null) { mutableStateOf(value?.let { if (it % 1.0 == 0.0) it.toLong().toString() else it.toString() } ?: "") }
    OutlinedTextField(text, {
        text = it.filter { c -> c.isDigit() || c == '.' }.take(8)
        onChange(text.toDoubleOrNull())
    }, label = { Text(label, maxLines = 1) }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), modifier = modifier)
}
