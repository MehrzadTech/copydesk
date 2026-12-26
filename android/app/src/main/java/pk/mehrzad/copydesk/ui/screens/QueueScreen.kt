package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.core.queue.QueueItem
import pk.mehrzad.copydesk.core.queue.SendState
import pk.mehrzad.copydesk.link.LinkState
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.theme.Cd
import java.text.DateFormat
import java.util.Date

@Composable
fun QueueScreen(container: AppContainer, onBack: () -> Unit, onPair: () -> Unit) {
    val items by container.queue.items.collectAsStateWithLifecycle()
    val link by container.link.state.collectAsStateWithLifecycle()
    val unsent = items.count { it.state == SendState.FAILED || it.state == SendState.WAITING }
    val failed = items.count { it.state == SendState.FAILED }
    val time = DateFormat.getTimeInstance(DateFormat.SHORT)
    val context = androidx.compose.ui.platform.LocalContext.current
    var askBt by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
    val bluetooth = androidx.activity.compose.rememberLauncherForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.StartActivityForResult(),
    ) { askBt = true }
    if (askBt) {
        androidx.compose.material3.AlertDialog(
            onDismissRequest = { askBt = false },
            title = { Text(tr("Did the PC get them?")) },
            text = { Text(tr("If the PC's Print inbox shows them, CopyDesk deletes the unsent copies from this phone.")) },
            confirmButton = { androidx.compose.material3.TextButton(onClick = { container.queue.discardUnsent(); askBt = false }) { Text(tr("Yes, delete copies")) } },
            dismissButton = { androidx.compose.material3.TextButton(onClick = { askBt = false }) { Text(tr("Not yet")) } },
            containerColor = androidx.compose.ui.graphics.Color.White,
        )
    }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(title = "Send queue", subtitle = "Photos and files waiting for the PC", onBack = onBack)
        LazyColumn(
            Modifier.weight(1f),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            item {
                CdCard {
                    LinkStatusLine(link)
                    Text(tr("Each photo is deleted from this phone as soon as the PC has it. Photos not sent stay only in CopyDesk's private storage until you retry or delete them, and are wiped when the app restarts."),
                        style = MaterialTheme.typography.bodySmall,
                    )
                    if (link is LinkState.Expired) {
                        CdButton("Connect again", onPair, Modifier.fillMaxWidth(), Kind.Primary)
                    }
                    if (unsent > 0) {
                        CdButton(
                            "Send unsent by Bluetooth",
                            {
                                val files = items.filter { it.state == SendState.FAILED || it.state == SendState.WAITING }.map { it.file }.filter { it.exists() }
                                if (files.isNotEmpty()) bluetooth.launch(pk.mehrzad.copydesk.capture.SharedFiles.bluetoothIntent(context, files))
                            },
                            Modifier.fillMaxWidth(),
                        )
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        CdButton("Retry all", { container.queue.retryAll() }, Modifier.weight(1f), enabled = failed > 0)
                        CdButton("Delete unsent", { container.queue.discardUnsent() }, Modifier.weight(1f), Kind.Danger, enabled = unsent > 0)
                    }
                }
            }
            if (items.isEmpty()) {
                item { Text(tr("No photos yet. Photos you take in capture mode appear here."), style = MaterialTheme.typography.bodySmall) }
            }
            items(items.reversed(), key = { it.id }) { item ->
                QueueRow(item, time.format(Date(item.createdAt)), { container.queue.retry(item.id) }, { container.queue.discard(item.id) })
            }
            item {
                Row(Modifier.fillMaxWidth().navigationBarsPadding(), horizontalArrangement = Arrangement.End) {
                    if (items.any { it.state == SendState.SENT }) CdButton("Clear sent from list", { container.queue.clearSent() }, kind = Kind.Ghost)
                }
            }
        }
    }
}

@Composable
private fun QueueRow(item: QueueItem, time: String, onRetry: () -> Unit, onRemove: () -> Unit) {
    CdCard(padding = 12) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(item.label, style = MaterialTheme.typography.titleSmall)
                Text(time, style = MaterialTheme.typography.bodySmall)
            }
            when (item.state) {
                SendState.WAITING -> StatusChip("Waiting", Cd.Muted)
                SendState.SENDING -> StatusChip("Sending", Cd.Pri)
                SendState.SENT -> StatusChip("Sent", Cd.Ok)
                SendState.FAILED -> StatusChip("Not sent", Cd.Bad)
            }
        }
        if (item.state == SendState.FAILED) {
            Text(item.error ?: "Not sent.", style = MaterialTheme.typography.bodySmall, color = Cd.Bad)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                CdButton("Retry", onRetry, Modifier.weight(1f), Kind.Primary)
                CdButton("Delete", onRemove, Modifier.weight(1f))
            }
        }
    }
}
