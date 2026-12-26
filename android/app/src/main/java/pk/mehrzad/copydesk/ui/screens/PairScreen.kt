package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.camera.core.ImageAnalysis
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.clickable
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.mutableStateListOf
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.camera.QrAnalyzer
import pk.mehrzad.copydesk.core.link.FoundPc
import pk.mehrzad.copydesk.link.ConnectResult
import pk.mehrzad.copydesk.core.pairing.PairingCode
import pk.mehrzad.copydesk.core.pairing.ParseResult
import pk.mehrzad.copydesk.link.LinkState
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.theme.Cd

@Composable
fun PairScreen(container: AppContainer, onBack: () -> Unit, onPaired: () -> Unit) {
    val scope = rememberCoroutineScope()
    val paired by rememberUpdatedState(onPaired)
    var status by remember { mutableStateOf<String?>(null) }
    var bad by remember { mutableStateOf(false) }
    var checking by remember { mutableStateOf(false) }
    var typed by remember { mutableStateOf("") }
    var lastRaw by remember { mutableStateOf("") }

    val holder = remember { arrayOfNulls<QrAnalyzer>(1) }

    fun tryCode(raw: String) {
        if (checking) return
        when (val r = PairingCode.parse(raw)) {
            is ParseResult.Invalid -> {
                status = r.reason
                bad = true
            }
            is ParseResult.Ok -> {
                holder[0]?.active?.set(false)
                checking = true
                bad = false
                status = "Connecting to the PC at ${r.code.display}…"
                scope.launch {
                    when (val c = container.link.connectQr(r.code)) {
                        is ConnectResult.Connected -> {
                            status = "Connected to ${c.pc}."
                            paired()
                        }
                        is ConnectResult.Failed -> {
                            status = c.message
                            bad = true
                        }
                    }
                    checking = false
                    holder[0]?.active?.set(true)
                }
            }
        }
    }

    fun connectCode(pc: FoundPc, digits: String) {
        if (checking) return
        checking = true
        bad = false
        status = "Connecting to ${pc.name}…"
        scope.launch {
            when (val c = container.link.connectWithCode(pc, digits)) {
                is ConnectResult.Connected -> {
                    status = "Connected to ${c.pc}."
                    paired()
                }
                is ConnectResult.Failed -> {
                    status = c.message
                    bad = true
                }
            }
            checking = false
        }
    }

    val found = remember { mutableStateListOf<FoundPc>() }
    var searching by remember { mutableStateOf(false) }
    var searched by remember { mutableStateOf(false) }
    var chosen by remember { mutableStateOf<FoundPc?>(null) }
    var digits by remember { mutableStateOf("") }

    fun search() {
        if (searching) return
        searching = true
        scope.launch {
            val list = container.link.discover()
            found.clear()
            found.addAll(list)
            if (list.size == 1) chosen = list[0]
            searching = false
            searched = true
        }
    }

    val analyzer = remember {
        QrAnalyzer { text ->
            // The same wrong code is reported once, not on every frame.
            if (text != lastRaw || PairingCode.parse(text) is ParseResult.Ok) {
                lastRaw = text
                tryCode(text)
            }
        }.also { holder[0] = it }
    }
    val executor = container.analysisExecutor
    val analysis = remember {
        ImageAnalysis.Builder()
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .build()
            .also { it.setAnalyzer(executor, analyzer) }
    }
    DisposableEffect(Unit) {
        onDispose {
            analysis.clearAnalyzer()
            analyzer.active.set(false)
            analyzer.close()
        }
    }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(title = "Connect to Desktop", subtitle = "Phone and PC on the same Wi-Fi or hotspot", onBack = onBack)
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .imePadding()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            val current by container.prefs.pairing.collectAsStateWithLifecycle()
            val linkNow by container.link.state.collectAsStateWithLifecycle()
            if (current != null) {
                CdCard(title = "This phone") {
                    LinkStatusLine(linkNow)
                    if (linkNow is LinkState.Online) {
                        CdButton("Done", onBack, Modifier.fillMaxWidth(), Kind.Primary)
                    } else {
                        Text(tr("To connect to another PC, scan its QR or find it below."), style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
            CameraPermissionGate {
                Box(
                    Modifier
                        .fillMaxWidth()
                        .height(320.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .background(Color.Black),
                ) {
                    CameraPreview(
                        useCases = listOf(analysis),
                        modifier = Modifier.fillMaxSize(),
                        onError = { status = it; bad = true },
                    )
                    GuideOverlay(aspect = 1.0, maxWidthFrac = 0.7f, maxHeightFrac = 0.75f)
                    if (checking) {
                        CircularProgressIndicator(Modifier.align(Alignment.Center).size(40.dp), color = Color.White)
                    }
                }
            }
            if (status != null) {
                Text(status!!, color = if (bad) Cd.Bad else Cd.Ok, style = MaterialTheme.typography.bodyMedium)
            }
            CdCard(title = "On the PC", sub = "Once per phone") {
                Text(tr("1. Open CopyDesk on the PC and press Connect phone (top right)."), style = MaterialTheme.typography.bodyMedium)
                Text(tr("2. Point this phone at the QR above, or find the PC below and type its 6-digit code."), style = MaterialTheme.typography.bodyMedium)
                Text(tr("The phone then stays connected, even after the PC restarts or its Wi-Fi address changes."), style = MaterialTheme.typography.bodySmall)
            }
            CdCard(title = "Find PC on this Wi-Fi") {
                CdButton(
                    if (searching) "Searching…" else if (searched) "Search again" else "Find PC on this Wi-Fi",
                    { search() },
                    Modifier.fillMaxWidth(),
                    if (searched) Kind.Default else Kind.Primary,
                    enabled = !searching,
                )
                if (searched && found.isEmpty() && !searching) {
                    Text(tr("No CopyDesk PC answered. Check that CopyDesk is open on the PC and this phone is on the shop Wi-Fi or hotspot, or scan the QR."),
                        color = Cd.Warn,
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
                found.forEach { pc ->
                    val sel = chosen == pc
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(if (sel) Cd.PriLight else Color.White)
                            .clickable { chosen = pc; digits = "" }
                            .padding(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text("\uD83D\uDCBB  ${pc.name}", style = MaterialTheme.typography.titleSmall)
                            Text(listOf(pc.shop, pc.host).filter { it.isNotBlank() }.joinToString(" · "), style = MaterialTheme.typography.bodySmall)
                        }
                        if (sel) StatusChip("Selected", Cd.Pri)
                    }
                }
                val pc = chosen
                if (pc != null) {
                    Text("Type the 6-digit code shown on ${pc.name}:", style = MaterialTheme.typography.bodyMedium)
                    OutlinedTextField(
                        value = digits,
                        onValueChange = { v -> digits = v.filter { it.isDigit() }.take(6) },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        placeholder = { Text(tr("123456")) },
                        shape = RoundedCornerShape(8.dp),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword, imeAction = ImeAction.Go),
                        keyboardActions = KeyboardActions(onGo = { connectCode(pc, digits) }),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = Cd.Pri,
                            unfocusedBorderColor = Cd.Field,
                            focusedContainerColor = Color.White,
                            unfocusedContainerColor = Color.White,
                        ),
                    )
                    CdButton("Connect", { connectCode(pc, digits) }, Modifier.fillMaxWidth(), Kind.Primary, enabled = digits.length == 6 && !checking)
                }
            }
            CdCard(title = "Type the address", sub = "Shown under the QR on the PC") {
                OutlinedTextField(
                    value = typed,
                    onValueChange = { typed = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    placeholder = { Text(tr("http://192.168.1.5:8765/p/…")) },
                    shape = RoundedCornerShape(8.dp),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
                    keyboardActions = KeyboardActions(onGo = { tryCode(typed) }),
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedBorderColor = Cd.Pri,
                        unfocusedBorderColor = Cd.Field,
                        focusedContainerColor = Color.White,
                        unfocusedContainerColor = Color.White,
                    ),
                )
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    CdButton("Connect", { tryCode(typed) }, kind = Kind.Primary, enabled = typed.isNotBlank() && !checking)
                }
            }
            Text(tr("CopyDesk only accepts shop-network addresses, so photos can't be sent to the internet."),
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.navigationBarsPadding(),
            )
        }
    }
}
