package pk.mehrzad.copydesk.camera

import androidx.annotation.OptIn
import androidx.camera.core.ExperimentalGetImage
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import com.google.mlkit.vision.barcode.BarcodeScanner
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage
import pk.mehrzad.copydesk.core.capture.AutoShutter
import pk.mehrzad.copydesk.core.capture.LumaGrid
import java.util.concurrent.atomic.AtomicBoolean

/** Reads QR codes from the camera with ML Kit's bundled model (works offline). */
class QrAnalyzer(private val onText: (String) -> Unit) : ImageAnalysis.Analyzer {
    private val scanner: BarcodeScanner = BarcodeScanning.getClient(
        BarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build(),
    )
    private val busy = AtomicBoolean(false)

    /** Set to false while a found code is being checked, so it isn't read twice. */
    val active = AtomicBoolean(true)

    @OptIn(ExperimentalGetImage::class)
    override fun analyze(image: ImageProxy) {
        val media = image.image
        if (media == null || !active.get() || !busy.compareAndSet(false, true)) {
            image.close()
            return
        }
        val input = InputImage.fromMediaImage(media, image.imageInfo.rotationDegrees)
        scanner.process(input)
            .addOnSuccessListener { codes ->
                val text = codes.firstNotNullOfOrNull { it.rawValue }
                if (text != null && active.get()) onText(text)
            }
            .addOnCompleteListener {
                busy.set(false)
                image.close()
            }
    }

    fun close() = scanner.close()
}

/** Feeds a small luma grid of each frame to [AutoShutter]; calls [onFire] when it should shoot. */
class SteadyAnalyzer(
    private val shutter: AutoShutter,
    private val enabled: () -> Boolean,
    private val onFire: () -> Unit,
) : ImageAnalysis.Analyzer {
    override fun analyze(image: ImageProxy) {
        try {
            if (!enabled()) return
            val plane = image.planes[0]
            val buf = plane.buffer
            buf.rewind()
            val bytes = ByteArray(buf.remaining())
            buf.get(bytes)
            val grid = LumaGrid.downsample(bytes, image.width, image.height, plane.rowStride)
            if (shutter.feed(grid, System.currentTimeMillis())) onFire()
        } catch (e: Exception) {
            // A bad frame only skips auto-capture for that frame.
        } finally {
            image.close()
        }
    }
}
