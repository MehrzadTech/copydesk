package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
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
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.core.capture.JobKind
import pk.mehrzad.copydesk.core.queue.SendState
import pk.mehrzad.copydesk.link.LinkState
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.components.PageHeader
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.components.Tile
import pk.mehrzad.copydesk.ui.theme.Cd

@Composable
fun CaptureHubScreen(
    container: AppContainer,
    onBack: () -> Unit,
    onJob: (JobKind) -> Unit,
    onQueue: () -> Unit,
    onPair: () -> Unit,
) {
    val link by container.link.state.collectAsStateWithLifecycle()
    val items by container.queue.items.collectAsStateWithLifecycle()
    val waiting = items.count { it.state == SendState.WAITING || it.state == SendState.SENDING }
    val failed = items.count { it.state == SendState.FAILED }
    val sent = items.count { it.state == SendState.SENT }

    LaunchedEffect(Unit) {
        while (true) {
            container.link.check()
            delay(8_000)
        }
    }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(title = "Capture mode", subtitle = "Photos go straight to the shop PC", onBack = onBack)
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            CdCard(title = "Shop PC") {
                LinkStatusLine(link)
                if (link is LinkState.Expired || link is LinkState.NotPaired) {
                    CdButton("Connect again", onPair, Modifier.fillMaxWidth(), Kind.Primary)
                }
            }
            PageHeader("What are you capturing?", "Open the same job on the PC first, then shoot here.")
            JobKind.entries.forEach { kind ->
                Tile(
                    emoji = kind.emoji,
                    title = kind.title,
                    sub = kind.subtitle,
                    onClick = { onJob(kind) },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            CdCard(
                title = "Send queue",
                trailing = {
                    when {
                        failed > 0 -> StatusChip("$failed not sent", Cd.Bad)
                        waiting > 0 -> StatusChip("$waiting sending", Cd.Pri)
                        else -> StatusChip("All sent", Cd.Ok)
                    }
                },
            ) {
                Text(
                    if (items.isEmpty()) "Nothing sent yet in this session." else "$sent sent to the PC in this session. Sent photos are already deleted from this phone.",
                    style = MaterialTheme.typography.bodySmall,
                )
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    CdButton("Open queue", onQueue, kind = Kind.Ghost)
                }
            }
            Text(tr("Tip: on the PC, ID copy fills Front then Back. Scan to PDF and Passport photo take the photo into the open job."),
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.navigationBarsPadding(),
            )
        }
    }
}
