package pk.mehrzad.copydesk.ui.screens

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.view.WindowManager
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import pk.mehrzad.copydesk.link.LinkState
import pk.mehrzad.copydesk.ui.components.StatusChip
import pk.mehrzad.copydesk.ui.theme.Cd

fun Context.findActivity(): Activity? {
    var c: Context? = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}

/** Keeps ID cards out of screenshots and the recent-apps preview while this screen is open. */
@Composable
fun SecureScreen() {
    val activity = LocalContext.current.findActivity()
    DisposableEffect(activity) {
        activity?.window?.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        onDispose { activity?.window?.clearFlags(WindowManager.LayoutParams.FLAG_SECURE) }
    }
}

/** Chip plus one line for the PC link, used on Home, the capture hub and Settings. */
@Composable
fun LinkStatusLine(state: LinkState) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        when (state) {
            is LinkState.Online -> StatusChip("Connected", Cd.Ok)
            LinkState.Checking -> {
                CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp, color = Cd.Pri)
                StatusChip("Checking", Cd.Pri)
            }
            LinkState.NotPaired -> StatusChip("Not connected", Cd.Muted)
            is LinkState.Expired -> StatusChip("Connect again", Cd.Warn)
            is LinkState.Offline -> StatusChip("Can't reach PC", Cd.Bad)
        }
        Spacer(Modifier.width(2.dp))
        Text(linkLine(state), style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f, fill = false))
    }
}

fun linkLine(state: LinkState): String = when (state) {
    is LinkState.Online -> "Shop PC ${state.pc} · ${state.route}"
    LinkState.Checking -> "Looking for the shop PC…"
    LinkState.NotPaired -> "Open Connect phone on the PC, then scan its QR or type its code."
    is LinkState.Expired -> state.message
    is LinkState.Offline -> state.message
}
