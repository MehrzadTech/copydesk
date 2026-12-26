package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.Preview
import androidx.camera.core.UseCase
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import pk.mehrzad.copydesk.core.capture.FrameGeometry
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind

/** Shows [content] once the camera is allowed; otherwise explains and asks. */
@Composable
fun CameraPermissionGate(content: @Composable () -> Unit) {
    val context = LocalContext.current
    var granted by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
    }
    var denied by remember { mutableStateOf(false) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        granted = ok
        denied = !ok
    }
    if (granted) {
        content()
    } else {
        CdCard(Modifier.fillMaxWidth().padding(16.dp), title = "Camera needed") {
            Text(tr("CopyDesk uses the camera to read the PC's QR code and to photograph cards and pages. Photos go only to the shop PC."),
                style = MaterialTheme.typography.bodyMedium,
            )
            if (denied) {
                Text(tr("If Android doesn't ask again, allow it in Settings > Apps > CopyDesk > Permissions."),
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            CdButton("Allow camera", { launcher.launch(Manifest.permission.CAMERA) }, Modifier.fillMaxWidth(), Kind.Primary)
        }
    }
}

/** CameraX preview bound to the screen's lifecycle together with [useCases]. */
@Composable
fun CameraPreview(
    useCases: List<UseCase>,
    modifier: Modifier = Modifier,
    onCamera: (Camera?) -> Unit = {},
    onError: (String) -> Unit = {},
) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val cameraCb by rememberUpdatedState(onCamera)
    val errorCb by rememberUpdatedState(onError)
    val previewView = remember {
        PreviewView(context).apply {
            scaleType = PreviewView.ScaleType.FILL_CENTER
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
        }
    }
    AndroidView(factory = { previewView }, modifier = modifier)

    DisposableEffect(owner) {
        var disposed = false
        var provider: ProcessCameraProvider? = null
        val preview = Preview.Builder().build()
        val future = ProcessCameraProvider.getInstance(context)
        future.addListener({
            if (disposed) return@addListener
            try {
                val p = future.get()
                provider = p
                preview.setSurfaceProvider(previewView.surfaceProvider)
                p.unbindAll()
                val cam = p.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, preview, *useCases.toTypedArray())
                cameraCb(cam)
            } catch (e: Exception) {
                errorCb("The camera couldn't start. Close other camera apps and try again.")
            }
        }, ContextCompat.getMainExecutor(context))
        onDispose {
            disposed = true
            provider?.unbindAll()
            cameraCb(null)
        }
    }
}

/** Dims the view outside the guide frame; draws a face oval for passport photos. */
@Composable
fun GuideOverlay(
    aspect: Double,
    modifier: Modifier = Modifier,
    oval: Boolean = false,
    maxWidthFrac: Float = 0.86f,
    maxHeightFrac: Float = 0.62f,
    frameColor: Color = Color.White,
) {
    Box(modifier.fillMaxSize()) {
        Canvas(
            Modifier
                .fillMaxSize()
                .graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen },
        ) {
            val b = FrameGeometry.fit(size.width, size.height, aspect, maxWidthFrac, maxHeightFrac)
            val topLeft = Offset(b.left, b.top)
            val box = Size(b.width, b.height)
            val corner = CornerRadius(12.dp.toPx(), 12.dp.toPx())
            drawRect(Color.Black.copy(alpha = 0.5f))
            drawRoundRect(color = Color.Black, topLeft = topLeft, size = box, cornerRadius = corner, blendMode = BlendMode.Clear)
            drawRoundRect(color = frameColor, topLeft = topLeft, size = box, cornerRadius = corner, style = Stroke(width = 3.dp.toPx()))
            if (oval) {
                drawOval(
                    color = frameColor.copy(alpha = 0.85f),
                    topLeft = Offset(b.left + b.width * 0.2f, b.top + b.height * 0.1f),
                    size = Size(b.width * 0.6f, b.height * 0.62f),
                    style = Stroke(width = 2.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(18f, 12f))),
                )
            }
        }
    }
}
