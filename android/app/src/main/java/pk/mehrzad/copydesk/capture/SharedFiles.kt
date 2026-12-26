package pk.mehrzad.copydesk.capture

import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.OpenableColumns
import androidx.core.content.FileProvider
import pk.mehrzad.copydesk.core.link.PcClient
import java.io.File

/** A file the shop chose to send to the PC (from WhatsApp, the file manager or the app's own picker). */
data class PickedFile(val file: File, val name: String, val size: Long)

/**
 * Files shared into CopyDesk are copied into the app's private capture folder (never the gallery),
 * sent to the PC, then deleted, like camera photos. The original in WhatsApp or the file manager
 * is not touched.
 */
object SharedFiles {
    const val MAX_BYTES = 50L * 1024 * 1024
    val MIME_TYPES = arrayOf(
        "image/*", "application/pdf", "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation", "text/plain",
    )

    /** URIs in a "Share" intent from another app. */
    @Suppress("DEPRECATION")
    fun urisFrom(intent: Intent?): List<Uri> {
        if (intent == null) return emptyList()
        return when (intent.action) {
            Intent.ACTION_SEND -> listOfNotNull(
                if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
                else intent.getParcelableExtra(Intent.EXTRA_STREAM) as? Uri,
            )
            Intent.ACTION_SEND_MULTIPLE ->
                (if (Build.VERSION.SDK_INT >= 33) intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java)
                else intent.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM)).orEmpty().toList()
            else -> emptyList()
        }
    }

    /** Copies each URI into the capture folder. Returns the files and a line for each one skipped. */
    fun copyIn(context: Context, dir: File, uris: List<Uri>): Pair<List<PickedFile>, List<String>> {
        val ok = mutableListOf<PickedFile>()
        val skipped = mutableListOf<String>()
        dir.mkdirs()
        for (uri in uris.take(30)) {
            val (name, size) = describe(context.contentResolver, uri)
            val ext = name.substringAfterLast('.', "").lowercase()
            if (ext !in PcClient.DOCUMENT_EXTENSIONS) {
                skipped += "$name: the PC takes PDF, pictures, Word, Excel, PowerPoint and text files."
                continue
            }
            if (size > MAX_BYTES) {
                skipped += "$name: larger than 50 MB."
                continue
            }
            val safe = name.replace(Regex("[\\\\/:*?\"<>|\\p{Cntrl}]"), "_").take(100)
            val out = File(dir, "${System.currentTimeMillis()}__$safe")
            try {
                var copied = 0L
                context.contentResolver.openInputStream(uri)?.use { input ->
                    out.outputStream().use { o ->
                        val buf = ByteArray(64 * 1024)
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            copied += n
                            if (copied > MAX_BYTES) throw IllegalStateException("too large")
                            o.write(buf, 0, n)
                        }
                    }
                } ?: throw IllegalStateException("can't open")
                ok += PickedFile(out, safe, copied)
            } catch (e: Exception) {
                out.delete()
                skipped += "$name: couldn't be read" + if (e.message == "too large") " (larger than 50 MB)." else "."
            }
        }
        return ok to skipped
    }

    private fun describe(cr: ContentResolver, uri: Uri): Pair<String, Long> {
        var name = uri.lastPathSegment?.substringAfterLast('/') ?: "file"
        var size = -1L
        runCatching {
            cr.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    c.getColumnIndex(OpenableColumns.DISPLAY_NAME).takeIf { it >= 0 }?.let { i -> c.getString(i)?.let { name = it } }
                    c.getColumnIndex(OpenableColumns.SIZE).takeIf { it >= 0 && !c.isNull(it) }?.let { size = c.getLong(it) }
                }
            }
        }
        if (!name.contains('.')) {
            val ext = android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(cr.getType(uri))
            if (ext != null) name = "$name.$ext"
        }
        return name to size
    }

    /**
     * "Send by Bluetooth": opens the phone's own Bluetooth sharing (to the PC's "Receive files"),
     * or the share sheet when no Bluetooth app is found. Returns the intent to launch.
     */
    fun bluetoothIntent(context: Context, files: List<File>): Intent {
        val uris = ArrayList(files.map { FileProvider.getUriForFile(context, context.packageName + ".files", it) })
        val send = Intent(if (uris.size == 1) Intent.ACTION_SEND else Intent.ACTION_SEND_MULTIPLE).apply {
            type = "*/*"
            if (uris.size == 1) putExtra(Intent.EXTRA_STREAM, uris[0]) else putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        val bt = context.packageManager.queryIntentActivities(send, 0)
            .firstOrNull { it.activityInfo.packageName.contains("bluetooth", ignoreCase = true) }
        return if (bt != null) {
            send.setClassName(bt.activityInfo.packageName, bt.activityInfo.name)
        } else {
            Intent.createChooser(send, "Send to the PC by Bluetooth")
        }
    }
}
