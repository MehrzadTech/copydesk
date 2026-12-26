package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import android.media.MediaActionSound
import android.util.Size
import androidx.camera.core.Camera
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.camera.SteadyAnalyzer
import pk.mehrzad.copydesk.capture.CaptureFiles
import pk.mehrzad.copydesk.core.capture.AutoShutter
import pk.mehrzad.copydesk.core.capture.CaptureState
import pk.mehrzad.copydesk.core.capture.JobKind
import pk.mehrzad.copydesk.core.queue.SendState
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.components.StepPills
import pk.mehrzad.copydesk.ui.theme.Cd
import pk.mehrzad.copydesk.ui.theme.UrduFont
import java.util.concurrent.atomic.AtomicBoolean

@Composable
fun CameraScreen(kind: JobKind, container: AppContainer, onBack: () -> Unit, onQueue: () -> Unit) {
    SecureScreen()
    val context = LocalContext.current
    val auto by container.prefs.autoCapture.collectAsStateWithLifecycle()
    val items by container.queue.items.collectAsStateWithLifecycle()

    var flow by remember { mutableStateOf(CaptureState(kind)) }
    var lastId by remember { mutableLongStateOf(-1L) }
    var error by remember { mutableStateOf<String?>(null) }
    var torch by remember { mutableStateOf(false) }
    var camera by remember { mutableStateOf<Camera?>(null) }
    var shooting by remember { mutableStateOf(false) }
    // ID batch: one id for this round of customers, and the copies each customer wants.
    val batchId = remember { "b" + java.lang.Long.toString(System.currentTimeMillis() % 100_000_000L, 36) }
    var copies by remember { mutableIntStateOf(1) }

    // Read from the camera threads, so these live outside Compose state.
    val busy = remember { AtomicBoolean(false) }
    val autoOn = remember { AtomicBoolean(false) }
    val soundOn = remember { AtomicBoolean(true) }
    autoOn.set(auto && kind.autoCapture && !flow.isComplete)

    val shutter = remember { AutoShutter() }
    val sound = remember { MediaActionSound().apply { load(MediaActionSound.SHUTTER_CLICK) } }
    val captureExecutor = container.captureExecutor
    val analysisExecutor = container.analysisExecutor
    val imageCapture = remember {
        ImageCapture.Builder()
            .setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY)
            // About 8 MP is plenty for a true-size card and keeps memory low on budget phones.
            .setResolutionSelector(
                ResolutionSelector.Builder()
                    .setResolutionStrategy(
                        ResolutionStrategy(Size(3264, 2448), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER),
                    )
                    .build(),
            )
            .build()
    }
    val main = remember { ContextCompat.getMainExecutor(context) }

    fun shoot() {
        if (flow.isComplete || !busy.compareAndSet(false, true)) return
        val shot = flow.current
        val step = flow.stepLabel
        val tag = if (kind == JobKind.ID_BATCH) "$batchId:${flow.customer}:$copies" else ""
        shooting = true
        error = null
        imageCapture.takePicture(captureExecutor, object : ImageCapture.OnImageCapturedCallback() {
            override fun onCaptureSuccess(image: ImageProxy) {
                val file = container.files.newFile(shot.side)
                val ok = try {
                    CaptureFiles.writeUpright(image.toBitmap(), image.imageInfo.rotationDegrees, file)
                    true
                } catch (e: Throwable) {
                    file.delete()
                    false
                } finally {
                    image.close()
                }
                main.execute {
                    if (ok) {
                        if (soundOn.get()) sound.play(MediaActionSound.SHUTTER_CLICK)
                        val item = container.queue.add(file, shot.side, "${kind.title} · $step", tag)
                        lastId = item.id
                        flow = flow.afterShot()
                        shutter.onShot()
                    } else {
                        error = "Couldn't save the photo. Try again."
                    }
                    busy.set(false)
                    shooting = false
                }
            }

            override fun onError(exception: ImageCaptureException) {
                main.execute {
                    error = "Couldn't take the photo. Hold steady and try again."
                    busy.set(false)
                    shooting = false
                }
            }
        })
    }

    val analysis = remember {
        ImageAnalysis.Builder()
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
            .build()
    }
    DisposableEffect(Unit) {
        analysis.setAnalyzer(
            analysisExecutor,
            SteadyAnalyzer(shutter, enabled = { autoOn.get() && !busy.get() }, onFire = { main.execute { shoot() } }),
        )
        onDispose {
            analysis.clearAnalyzer()
            soundOn.set(false)
            sound.release()
        }
    }
    LaunchedEffect(torch, camera) { camera?.cameraControl?.enableTorch(torch) }

    val last = items.firstOrNull { it.id == lastId }

    Column(Modifier.fillMaxSize().background(Cd.Dark)) {
        BrandBar(title = kind.title, subtitle = "Sending to the shop PC", onBack = onBack) {
            val unsent = items.count { it.state == SendState.FAILED }
            if (unsent > 0) {
                StatusChip("$unsent not sent", Cd.Bad, Modifier.clickable(onClick = onQueue).padding(end = 10.dp))
            }
        }
        Box(Modifier.weight(1f).fillMaxWidth().background(Color.Black)) {
            CameraPermissionGate {
                Box(Modifier.fillMaxSize()) {
                    CameraPreview(
                        useCases = listOf(imageCapture, analysis),
                        modifier = Modifier.fillMaxSize(),
                        onCamera = { camera = it },
                        onError = { error = it },
                    )
                    GuideOverlay(
                        aspect = kind.frame.aspect,
                        oval = kind.frame.oval,
                        maxWidthFrac = if (kind.frame.aspect >= 1.0) 0.88f else 0.72f,
                        maxHeightFrac = 0.78f,
                    )
                    Column(
                        Modifier
                            .align(Alignment.TopCenter)
                            .fillMaxWidth()
                            .padding(12.dp),
                    ) {
                        StepPills(flow.steps().map { Triple(it.label, it.done, it.current) })
                    }
                    Text(
                        tr(kind.tip),
                        color = Color.White,
                        style = MaterialTheme.typography.bodySmall,
                        textAlign = TextAlign.Center,
                        modifier = Modifier
                            .align(Alignment.BottomCenter)
                            .fillMaxWidth()
                            .background(Color.Black.copy(alpha = 0.45f))
                            .padding(horizontal = 16.dp, vertical = 8.dp),
                    )
                }
            }
        }
        // Bottom panel: white, like the desktop cards.
        Column(
            Modifier
                .fillMaxWidth()
                .background(Color.White)
                .navigationBarsPadding()
                .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            SendLine(error = error, label = last?.label, state = last?.state, failure = last?.error)
            if (flow.isComplete) {
                Text(
                    if (kind == JobKind.ID_CARD) "Both sides sent to the PC." else "Photo sent to the PC.",
                    style = MaterialTheme.typography.titleMedium,
                    color = Cd.Ok,
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    CdButton(
                        if (kind == JobKind.ID_CARD) "Next card" else "Retake",
                        { flow = flow.restart(); shutter.reset() },
                        Modifier.weight(1f),
                    )
                    CdButton("Done", onBack, Modifier.weight(1f), Kind.Primary)
                }
            } else {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        if (kind.autoCapture) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Switch(
                                    checked = auto,
                                    onCheckedChange = { container.prefs.setAutoCapture(it); shutter.reset() },
                                    colors = SwitchDefaults.colors(checkedTrackColor = Cd.Pri),
                                )
                                Spacer(Modifier.width(8.dp))
                                Text(tr("Auto-capture"), style = MaterialTheme.typography.bodyMedium)
                            }
                        }
                        Text(
                            "Torch: " + if (torch) "on" else "off",
                            color = Cd.Pri,
                            style = MaterialTheme.typography.labelLarge,
                            modifier = Modifier
                                .clip(RoundedCornerShape(6.dp))
                                .clickable { torch = !torch }
                                .padding(vertical = 6.dp),
                        )
                    }
                    ShutterButton(label = flow.stepLabel, busy = shooting, onClick = { shoot() })
                    Spacer(Modifier.weight(1f))
                }
                if (kind == JobKind.ID_BATCH) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(tr("Copies for this customer"), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                        CdButton("−", { if (copies > 1) copies-- }, enabled = flow.taken % 2 == 0)
                        Text("$copies", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                        CdButton("+", { if (copies < 50) copies++ }, enabled = flow.taken % 2 == 0)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        if (flow.taken % 2 == 1) CdButton(tr("No back: next customer"), { flow = flow.nextCustomer(); shutter.reset() }, Modifier.weight(1f))
                        if (flow.taken > 0) CdButton(tr("Done") + " · " + (flow.customer - if (flow.taken % 2 == 0) 1 else 0) + " " + tr("customers"), onBack, Modifier.weight(1f), Kind.Primary)
                    }
                }
                if (kind == JobKind.DOCUMENT && flow.taken > 0) {
                    CdButton("Done, ${flow.taken} pages sent", onBack, Modifier.fillMaxWidth(), Kind.Primary)
                }
                if (kind == JobKind.ID_CARD) Text(tr("کارڈ کو گہرے رنگ کی سطح پر رکھیں اور فون سیدھا رکھیں۔"),
                    fontFamily = UrduFont,
                    fontSize = 14.sp,
                    color = Cd.Muted,
                    textAlign = TextAlign.End,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

@Composable
private fun SendLine(error: String?, label: String?, state: SendState?, failure: String?) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        when {
            error != null -> {
                StatusChip("Error", Cd.Bad)
                Text(error, style = MaterialTheme.typography.bodySmall, color = Cd.Bad)
            }
            label == null || state == null -> Text(tr("Line up the frame and press the button, or hold still for auto-capture."), style = MaterialTheme.typography.bodySmall)
            state == SendState.SENT -> {
                StatusChip("Sent", Cd.Ok)
                Text("$label reached the PC and was deleted from this phone.", style = MaterialTheme.typography.bodySmall)
            }
            state == SendState.FAILED -> {
                StatusChip("Not sent", Cd.Bad)
                Text("$label: ${failure ?: "not sent"}", style = MaterialTheme.typography.bodySmall, color = Cd.Bad)
            }
            else -> {
                CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp, color = Cd.Pri)
                Text("Sending $label…", style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

@Composable
private fun ShutterButton(label: String, busy: Boolean, onClick: () -> Unit) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Box(
            Modifier
                .size(74.dp)
                .clip(CircleShape)
                .border(BorderStroke(4.dp, Cd.PriLight), CircleShape)
                .background(if (busy) Cd.Disabled else Cd.Pri)
                .clickable(enabled = !busy, onClick = onClick),
            contentAlignment = Alignment.Center,
        ) {
            if (busy) CircularProgressIndicator(Modifier.size(26.dp), color = Color.White, strokeWidth = 3.dp)
        }
        Text(label, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 4.dp))
    }
}
