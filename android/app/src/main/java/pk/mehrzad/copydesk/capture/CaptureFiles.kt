package pk.mehrzad.copydesk.capture

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Matrix
import java.io.File
import java.io.FileOutputStream

/**
 * Photos live only in the app's private cache folder, never in the gallery. Each file is
 * deleted as soon as the PC accepts it, and the whole folder is wiped when the app starts.
 */
class CaptureFiles(context: Context) {
    private val dir = File(context.cacheDir, "capture")

    fun newFile(side: String): File {
        dir.mkdirs()
        return File(dir, "cap-${System.currentTimeMillis()}-$side.jpg")
    }

    /** The private folder shared files are copied into before they go to the PC. */
    val folder: File get() = dir

    fun purgeAll() {
        dir.listFiles()?.forEach { it.delete() }
    }

    fun count(): Int = dir.listFiles()?.size ?: 0

    companion object {
        /**
         * Writes the frame upright as a plain JPEG with no EXIF, so the PC's OpenCV gets the
         * card the right way up and no phone metadata leaves the phone.
         */
        fun writeUpright(bitmap: Bitmap, rotationDegrees: Int, file: File, quality: Int = 92) {
            val upright = if (rotationDegrees % 360 == 0) {
                bitmap
            } else {
                val m = Matrix().apply { postRotate(rotationDegrees.toFloat()) }
                Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, m, true)
            }
            FileOutputStream(file).use { out -> upright.compress(Bitmap.CompressFormat.JPEG, quality, out) }
            if (upright !== bitmap) upright.recycle()
            bitmap.recycle()
        }
    }
}
