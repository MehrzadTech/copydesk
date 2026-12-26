package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.theme.Cd

@Composable
fun OnboardingScreen(onDone: () -> Unit) {
    val context = LocalContext.current
    var granted by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
    }
    var asked by remember { mutableStateOf(false) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        granted = ok
        asked = true
    }

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        Column(
            Modifier
                .fillMaxWidth()
                .background(Cd.Dark)
                .statusBarsPadding()
                .padding(horizontal = 22.dp, vertical = 26.dp),
        ) {
            Text(tr("Welcome to CopyDesk"), color = Color.White, style = MaterialTheme.typography.headlineSmall)
            Text(tr("The shop phone's camera for the CopyDesk PC"), color = Cd.SideSub, style = MaterialTheme.typography.bodyMedium)
        }
        Column(
            Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Point(
                1, "Shoot cards and pages",
                "Photograph card fronts and backs, document pages and passport photos. They go straight to the CopyDesk PC for true-size copies.",
            )
            Point(
                2, "Private by design",
                "Photos travel only over the shop's own Wi-Fi, hotspot or USB link. Nothing is saved to the gallery, and each photo is deleted from this phone as soon as the PC has it.",
            )
            Point(
                3, "Allow the camera",
                if (granted) "Camera allowed." else "CopyDesk needs the camera to scan the PC's QR code and take the photos.",
            )
            if (!granted && asked) {
                Text(tr("The camera is still off. You can allow it later in Android Settings > Apps > CopyDesk > Permissions."),
                    style = MaterialTheme.typography.bodySmall,
                    color = Cd.Warn,
                )
            }
        }
        Column(
            Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (!granted) {
                CdButton("Allow camera", { launcher.launch(Manifest.permission.CAMERA) }, Modifier.fillMaxWidth(), Kind.Primary)
                CdButton("Not now", onDone, Modifier.fillMaxWidth(), Kind.Ghost)
            } else {
                CdButton("Get started", onDone, Modifier.fillMaxWidth(), Kind.Primary)
            }
        }
    }
}

@Composable
private fun Point(n: Int, title: String, body: String) {
    CdCard {
        Row(verticalAlignment = Alignment.Top) {
            Box(
                Modifier
                    .size(28.dp)
                    .clip(CircleShape)
                    .background(Cd.PriLight),
                contentAlignment = Alignment.Center,
            ) { Text("$n", color = Cd.Pri, fontWeight = FontWeight.Bold, fontSize = 13.sp) }
            Column(Modifier.padding(start = 12.dp)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                Text(body, style = MaterialTheme.typography.bodyMedium, color = Cd.Muted)
            }
        }
    }
}
