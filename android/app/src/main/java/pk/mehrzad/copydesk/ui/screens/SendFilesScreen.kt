package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.capture.SharedFiles
import pk.mehrzad.copydesk.core.link.PcClient
import pk.mehrzad.copydesk.ui.components.Banner
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.theme.Cd

/**
 * Send files to PC: documents customers sent on WhatsApp, or any PDF, picture or Office file from
 * the file manager. Over Wi-Fi they go to the PC's Print inbox; by Bluetooth they go to Windows'
 * "Receive files" window. Copies made for sending are deleted from the phone once sent.
 */
@Composable
fun SendFilesScreen(container: AppContainer, onBack: () -> Unit, onConnect: () -> Unit, onQueue: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val picked by container.picked.collectAsStateWithLifecycle()
    val shared by container.shared.collectAsStateWithLifecycle()
    val pairing by container.prefs.pairing.collectAsStateWithLifecycle()
    var notes by remember { mutableStateOf<List<String>>(emptyList()) }
    var busy by remember { mutableStateOf(false) }
    var askBt by remember { mutableStateOf(false) }

    fun addUris(uris: List<android.net.Uri>) {
        if (uris.isEmpty()) return
        busy = true
        scope.launch {
            val (ok, skipped) = withContext(Dispatchers.IO) { SharedFiles.copyIn(context, container.files.folder, uris) }
            container.picked.value = container.picked.value + ok
            notes = skipped
            busy = false
        }
    }

    LaunchedEffect(shared) {
        if (shared.isNotEmpty()) {
            val uris = shared
            container.shared.value = emptyList()
            addUris(uris)
        }
    }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris -> addUris(uris) }
    val bluetooth = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { askBt = true }

    fun removeAll() {
        container.picked.value.forEach { it.file.delete() }
        container.picked.value = emptyList()
    }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(title = "Send files to PC", subtitle = "PDF, pictures, Word, Excel", onBack = onBack)
        if (notes.isNotEmpty()) Banner(notes.joinToString("\n"), bad = true)
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            CdCard(title = "Files") {
                if (picked.isEmpty()) {
                    Text(tr("Choose files here, or in WhatsApp press Share on a document and pick CopyDesk."),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                }
                picked.forEach { f ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(f.name, style = MaterialTheme.typography.titleSmall)
                            Text(size(f.size), style = MaterialTheme.typography.bodySmall)
                        }
                        TextButton(onClick = {
                            f.file.delete()
                            container.picked.value = container.picked.value - f
                        }) { Text(tr("Remove"), color = Cd.Bad) }
                    }
                }
                CdButton(
                    if (busy) "Copying…" else "Choose files",
                    { picker.launch(SharedFiles.MIME_TYPES) },
                    Modifier.fillMaxWidth(),
                    enabled = !busy,
                )
            }
            CdCard(title = "Send") {
                CdButton(
                    if (pairing == null) "Connect to Desktop first" else "Send to PC over Wi-Fi",
                    {
                        if (pairing == null) {
                            onConnect()
                        } else {
                            picked.forEach { container.queue.add(it.file, PcClient.SIDE_FILE, it.name) }
                            container.picked.value = emptyList()
                            onQueue()
                        }
                    },
                    Modifier.fillMaxWidth(),
                    Kind.Primary,
                    enabled = picked.isNotEmpty() && !busy,
                )
                CdButton(
                    "Send by Bluetooth",
                    { bluetooth.launch(SharedFiles.bluetoothIntent(context, picked.map { it.file })) },
                    Modifier.fillMaxWidth(),
                    enabled = picked.isNotEmpty() && !busy,
                )
                Text(
                    "Bluetooth: on the PC open Print inbox > Receive by Bluetooth first. Pair the phone with the PC once in " +
                        "Windows Settings > Bluetooth.",
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            Text(
                "CopyDesk sends a copy. The copy is deleted from this phone once the PC has it; the original in WhatsApp or " +
                    "your files stays where it was.",
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.navigationBarsPadding(),
            )
        }
    }

    if (askBt) {
        AlertDialog(
            onDismissRequest = { askBt = false },
            title = { Text(tr("Did the PC get the files?")) },
            text = { Text(tr("If the PC's Print inbox shows them, CopyDesk deletes its copies from this phone.")) },
            confirmButton = { TextButton(onClick = { removeAll(); askBt = false }) { Text(tr("Yes, delete copies")) } },
            dismissButton = { TextButton(onClick = { askBt = false }) { Text(tr("Not yet")) } },
            containerColor = Color.White,
        )
    }
}

private fun size(b: Long): String = when {
    b >= 1024 * 1024 -> "%.1f MB".format(b / 1024.0 / 1024.0)
    b >= 1024 -> "${b / 1024} KB"
    else -> "$b bytes"
}
