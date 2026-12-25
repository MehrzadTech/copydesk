package pk.mehrzad.copydesk.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.BuildConfig
import pk.mehrzad.copydesk.core.queue.SendState
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.components.Tile
import pk.mehrzad.copydesk.ui.theme.Cd

@Composable
fun HomeScreen(
    container: AppContainer,
    onCapture: () -> Unit,
    onOwner: () -> Unit,
    onSettings: () -> Unit,
) {
    val link by container.link.state.collectAsStateWithLifecycle()
    val pairing by container.prefs.pairing.collectAsStateWithLifecycle()
    val items by container.queue.items.collectAsStateWithLifecycle()
    val unsent = items.count { it.state != SendState.SENT }

    LaunchedEffect(pairing) {
        while (true) {
            container.link.check()
            delay(10_000)
        }
    }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        Row(
            Modifier
                .fillMaxWidth()
                .background(Cd.Dark)
                .statusBarsPadding()
                .padding(start = 20.dp, end = 6.dp, top = 18.dp, bottom = 22.dp),
            verticalAlignment = Alignment.Top,
        ) {
            Column(Modifier.weight(1f)) {
                Text("CopyDesk", color = Color.White, style = MaterialTheme.typography.headlineSmall)
                Text("Mehrzad Technologies", color = Cd.SideSub, style = MaterialTheme.typography.bodySmall)
            }
            IconButton(onClick = onSettings) {
                Icon(Icons.Filled.Settings, contentDescription = "Settings", tint = Cd.SideText)
            }
        }
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            CdCard(title = "Shop PC") {
                LinkStatusLine(link)
            }
            Text("Pick a mode", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 4.dp))
            Tile(
                emoji = "\uD83D\uDCF7",
                title = "Capture mode",
                sub = if (pairing == null) "Pair with the PC, then shoot cards and pages" else "Cards, pages and photos for the PC",
                onClick = onCapture,
                modifier = Modifier.fillMaxWidth(),
                badge = if (unsent > 0) { { StatusChip("$unsent unsent", Cd.Warn) } } else null,
            )
            Tile(
                emoji = "\uD83D\uDCCA",
                title = "Owner mode",
                sub = "Today's jobs, cash, udhaar and licence",
                onClick = onOwner,
                modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(8.dp))
            Text(
                "CopyDesk ${BuildConfig.VERSION_NAME} · Not affiliated with any government body.",
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.navigationBarsPadding(),
            )
        }
    }
}
