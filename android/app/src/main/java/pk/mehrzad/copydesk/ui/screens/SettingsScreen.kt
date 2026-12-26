@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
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
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.launch
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.BuildConfig
import pk.mehrzad.copydesk.ui.components.BrandBar
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.InfoRow
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.theme.Cd
import java.text.DateFormat
import java.util.Date

@Composable
fun SettingsScreen(container: AppContainer, onBack: () -> Unit, onPair: () -> Unit, onSignIn: () -> Unit = {}) {
    val scope = rememberCoroutineScope()
    val pairing by container.prefs.pairing.collectAsStateWithLifecycle()
    val link by container.link.state.collectAsStateWithLifecycle()
    val auto by container.prefs.autoCapture.collectAsStateWithLifecycle()
    val phoneName by container.prefs.phoneName.collectAsStateWithLifecycle()
    var nameField by remember { mutableStateOf(phoneName) }
    var confirmUnpair by remember { mutableStateOf(false) }
    var note by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) { container.link.check() }
    val account by container.ownerAccount.account.collectAsStateWithLifecycle()

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        BrandBar(title = "Settings and account", subtitle = "This phone", onBack = onBack)
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .imePadding()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            val acc = account
            CdCard(title = "Screen language") {
                androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    pk.mehrzad.copydesk.ui.i18n.Lang.CHOICES.forEach { c ->
                        androidx.compose.material3.FilterChip(
                            selected = pk.mehrzad.copydesk.ui.i18n.Lang.code == c.code,
                            onClick = { pk.mehrzad.copydesk.ui.i18n.Lang.set(c.code) },
                            label = { Text(c.label) },
                        )
                    }
                }
            }
            CdCard(title = "Account") {
                if (acc != null) {
                    InfoRow("Signed in", acc.email)
                    acc.selectedShop?.let { InfoRow("Shop", it.name) }
                    CdButton("Sign out", {
                        val token = acc.token
                        container.ownerAccount.signOut()
                        scope.launch(kotlinx.coroutines.Dispatchers.IO) { container.cloud.signOut(token) }
                        note = "Signed out."
                    }, Modifier.fillMaxWidth())
                } else {
                    Text(tr("Not signed in. Sign in with Google to see your shop on this phone."), style = MaterialTheme.typography.bodySmall)
                    CdButton("Login with Google", onSignIn, Modifier.fillMaxWidth(), Kind.Primary)
                }
            }
            CdCard(title = "Connect to Desktop") {
                LinkStatusLine(link)
                val p = pairing
                if (p != null) {
                    InfoRow("PC", p.display)
                    if (p.shop.isNotBlank()) InfoRow("Shop", p.shop)
                    val at = container.prefs.pairedAt
                    if (at > 0) InfoRow("Connected", DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT).format(Date(at)))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        CdButton("Test connection", { scope.launch { container.link.check() } }, Modifier.weight(1f))
                        CdButton("Connect again", onPair, Modifier.weight(1f))
                    }
                    CdButton("Disconnect this phone", { confirmUnpair = true }, Modifier.fillMaxWidth(), Kind.Danger)
                } else {
                    CdButton("Connect to Desktop", onPair, Modifier.fillMaxWidth(), Kind.Primary)
                }
            }
            CdCard(title = "Capture") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(tr("Auto-capture"), style = MaterialTheme.typography.titleSmall)
                        Text(tr("Takes the photo when the card or page holds still."), style = MaterialTheme.typography.bodySmall)
                    }
                    Switch(checked = auto, onCheckedChange = { container.prefs.setAutoCapture(it) }, colors = SwitchDefaults.colors(checkedTrackColor = Cd.Pri))
                }
                Text(tr("Phone name"), style = MaterialTheme.typography.titleSmall)
                Text(tr("Shown on the PC with each photo."), style = MaterialTheme.typography.bodySmall)
                OutlinedTextField(
                    value = nameField,
                    onValueChange = { nameField = it.take(40) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(8.dp),
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedBorderColor = Cd.Pri,
                        unfocusedBorderColor = Cd.Field,
                        focusedContainerColor = Color.White,
                        unfocusedContainerColor = Color.White,
                    ),
                )
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    CdButton("Save name", { container.prefs.setPhoneName(nameField); note = "Phone name saved." }, kind = Kind.Ghost, enabled = nameField.trim() != phoneName)
                }
            }
            CdCard(title = "Privacy") {
                Text(tr("Photos are never saved to the gallery. Each one is deleted from this phone as soon as the PC has it, and anything left is wiped when CopyDesk starts. Screenshots are blocked on the camera screen."),
                    style = MaterialTheme.typography.bodySmall,
                )
                CdButton(
                    "Delete unsent photos now",
                    {
                        container.queue.discardUnsent()
                        container.files.purgeAll()
                        note = "Unsent photos deleted from this phone."
                    },
                    Modifier.fillMaxWidth(),
                )
            }
            if (note != null) Text(note!!, color = Cd.Ok, style = MaterialTheme.typography.bodySmall)
            CdCard(title = "About") {
                InfoRow("App", "CopyDesk ${BuildConfig.VERSION_NAME}")
                InfoRow("Publisher", "Mehrzad Technologies")
                Text(tr("CopyDesk is not affiliated with any government body."), style = MaterialTheme.typography.bodySmall)
            }
            Text(tr(" "), modifier = Modifier.navigationBarsPadding())
        }
    }

    if (confirmUnpair) {
        AlertDialog(
            onDismissRequest = { confirmUnpair = false },
            title = { Text(tr("Disconnect this phone?")) },
            text = { Text(tr("Photos not yet sent will be deleted. You can connect again any time from Connect phone on the PC. Remove the phone there too if it won't be used again.")) },
            confirmButton = {
                TextButton(onClick = {
                    container.queue.discardUnsent()
                    container.files.purgeAll()
                    container.link.unpair()
                    confirmUnpair = false
                    note = "Phone disconnected."
                }) { Text(tr("Disconnect"), color = Cd.Bad) }
            },
            dismissButton = { TextButton(onClick = { confirmUnpair = false }) { Text(tr("Cancel")) } },
            containerColor = Color.White,
        )
    }
}
