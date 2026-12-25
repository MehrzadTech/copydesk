package pk.mehrzad.copydesk.ui.screens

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
import pk.mehrzad.copydesk.core.pairing.PairingCode
import pk.mehrzad.copydesk.core.pairing.ParseResult
import pk.mehrzad.copydesk.link.LinkState
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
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
                status = "Checking the PC at ${r.code.display}…"
                scope.launch {
                    when (val s = container.link.pair(r.code)) {
                        is LinkState.Online -> {
                            status = "Paired with the shop PC."
                            paired()
                        }
                        is LinkState.Expired -> {
                            status = "This QR code has expired. Press New code on the PC and scan again."
                            bad = true
                        }
                        is LinkState.Offline -> {
                            status = s.message
                            bad = true
                        }
                        else -> {
                            status = "The PC didn't answer. Try again."
                            bad = true
                        }
                    }
                    checking = false
                    holder[0]?.active?.set(true)
                }
            }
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
        BrandBar(title = "Pair with the shop PC", subtitle = "Capture mode", onBack = onBack)
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .imePadding()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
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
            CdCard(title = "On the PC") {
                Text("1. Open CopyDesk and pick ID copy, Scan to PDF or Passport photo.", style = MaterialTheme.typography.bodyMedium)
                Text("2. Press Phone (QR). A pairing code appears.", style = MaterialTheme.typography.bodyMedium)
                Text("3. Point this phone at the code. The phone and PC must be on the same Wi-Fi, hotspot or USB link. No internet is needed.", style = MaterialTheme.typography.bodyMedium)
            }
            CdCard(title = "Can't scan?", sub = "Type the address under the QR") {
                OutlinedTextField(
                    value = typed,
                    onValueChange = { typed = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    placeholder = { Text("http://192.168.1.5:8765/p/…") },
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
                    CdButton("Pair", { tryCode(typed) }, kind = Kind.Primary, enabled = typed.isNotBlank() && !checking)
                }
            }
            Text(
                "CopyDesk only accepts shop-network addresses, so photos can't be sent to the internet.",
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.navigationBarsPadding(),
            )
        }
    }
}
