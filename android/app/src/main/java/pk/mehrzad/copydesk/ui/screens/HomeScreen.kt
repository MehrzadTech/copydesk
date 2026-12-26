package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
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
import pk.mehrzad.copydesk.core.capture.JobKind
import pk.mehrzad.copydesk.core.queue.SendState
import pk.mehrzad.copydesk.link.LinkState
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.components.Tile
import pk.mehrzad.copydesk.ui.theme.Cd

/**
 * Home after sign-in: Connect to Desktop first (the PC link and its state), then every module of
 * the app. A capture module opens Connect to Desktop first when no PC is connected.
 */
@Composable
fun HomeScreen(
    container: AppContainer,
    onConnect: () -> Unit,
    onJob: (JobKind) -> Unit,
    onQueue: () -> Unit,
    onOwner: () -> Unit,
    onSettings: () -> Unit,
    onSignIn: () -> Unit,
    onSendFiles: () -> Unit,
    onAdmin: () -> Unit,
    onCounter: () -> Unit = {},
) {
    val link by container.link.state.collectAsStateWithLifecycle()
    val pairing by container.prefs.pairing.collectAsStateWithLifecycle()
    val account by container.ownerAccount.account.collectAsStateWithLifecycle()
    val items by container.queue.items.collectAsStateWithLifecycle()
    val unsent = items.count { it.state != SendState.SENT }

    // Keeps the shop list and the admin flag current for a phone that signed in earlier.
    LaunchedEffect(account?.token) {
        val t = account?.token ?: return@LaunchedEffect
        try {
            container.ownerAccount.save(kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { container.cloud.me(t) })
        } catch (e: pk.mehrzad.copydesk.core.owner.CloudException) {
            if (e.signedOut) container.ownerAccount.signOut()
        } catch (_: java.io.IOException) {
        }
    }
    val isAdmin = account?.isAdmin == true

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
                Text(tr("CopyDesk"), color = Color.White, style = MaterialTheme.typography.headlineSmall)
                val acc = account
                Text(
                    when {
                        acc == null -> "Not signed in"
                        acc.selectedShop != null -> "${acc.selectedShop!!.name} · ${acc.email}"
                        else -> acc.email
                    },
                    color = Cd.SideSub,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            IconButton(onClick = onSettings) {
                Icon(Icons.Filled.Settings, contentDescription = "Settings and account", tint = Cd.SideText)
            }
        }
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            CdCard(title = "Connect to Desktop") {
                LinkStatusLine(link)
                val p = pairing
                if (p != null && p.shop.isNotBlank()) {
                    Text(p.shop, style = MaterialTheme.typography.bodySmall)
                }
                when (link) {
                    is LinkState.Online -> CdButton("Manage connection", onConnect, Modifier.fillMaxWidth())
                    LinkState.Checking -> Unit
                    else -> CdButton(
                        if (p == null) "Connect to Desktop" else "Connect again",
                        onConnect,
                        Modifier.fillMaxWidth(),
                        Kind.Primary,
                    )
                }
            }
            if (account?.shops?.isNotEmpty() == true) {
                Tile(
                    emoji = "\uD83E\uDDFE",
                    title = "Counter",
                    sub = "Every PC's jobs as they happen · take the bills · rates for all PCs",
                    onClick = onCounter,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            if (isAdmin) {
                Tile(
                    emoji = "\uD83D\uDEE1\uFE0F",
                    title = "Admin",
                    sub = "Payments to approve, shops, licences and keys",
                    onClick = onAdmin,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            if (account == null) {
                CdCard {
                    Text(tr("Sign in with Google to see your shop's day and licence on this phone."), style = MaterialTheme.typography.bodyMedium)
                    CdButton("Login with Google", onSignIn, Modifier.fillMaxWidth())
                }
            }
            Text(tr("Capture for the PC"), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 4.dp))
            JobKind.entries.forEach { kind ->
                Tile(
                    emoji = kind.emoji,
                    title = kind.title,
                    sub = kind.subtitle,
                    // The admin can open every screen without a PC; photos wait in the send queue.
                    onClick = { if (pairing == null && !isAdmin) onConnect() else onJob(kind) },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            Tile(
                emoji = "\uD83D\uDCC2",
                title = "Send files to PC",
                sub = "PDF, Word, pictures from WhatsApp or your files · Wi-Fi or Bluetooth",
                onClick = onSendFiles,
                modifier = Modifier.fillMaxWidth(),
            )
            Tile(
                emoji = "\uD83D\uDCE4",
                title = "Send queue",
                sub = if (unsent > 0) "$unsent photo${if (unsent == 1) "" else "s"} waiting for the PC" else "Every photo has reached the PC",
                onClick = onQueue,
                modifier = Modifier.fillMaxWidth(),
                badge = if (unsent > 0) { { StatusChip("$unsent", Cd.Warn) } } else null,
            )
            Text(tr("Shop"), style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 4.dp))
            Tile(
                emoji = "\uD83D\uDCCA",
                title = "Owner dashboard",
                sub = "Today's jobs, cash, udhaar and licence",
                onClick = onOwner,
                modifier = Modifier.fillMaxWidth(),
            )
            Tile(
                emoji = "\u2699\uFE0F",
                title = "Settings and account",
                sub = "Phone name, auto-capture, connection, sign out",
                onClick = onSettings,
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
