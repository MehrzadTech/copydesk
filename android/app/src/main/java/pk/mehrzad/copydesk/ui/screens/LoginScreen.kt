package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.BuildConfig
import pk.mehrzad.copydesk.auth.GoogleResult
import pk.mehrzad.copydesk.auth.googleIdToken
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.ui.components.Banner
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.theme.Cd

/**
 * First screen after the welcome pages: "Login with Google". The same account opens owner mode and
 * the website's My account. Signing in is the normal path; the small links let a shop try the app
 * with sample data, or use the phone only as the PC's camera.
 */
@Composable
fun LoginScreen(container: AppContainer, onDone: () -> Unit, onSample: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val configured = BuildConfig.GOOGLE_WEB_CLIENT_ID.isNotBlank()

    Column(Modifier.fillMaxSize().background(Cd.Bg)) {
        Column(
            Modifier
                .fillMaxWidth()
                .background(Cd.Dark)
                .statusBarsPadding()
                .padding(horizontal = 24.dp, vertical = 28.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Box(
                Modifier.size(64.dp).clip(RoundedCornerShape(16.dp)).background(Cd.Pri),
                contentAlignment = Alignment.Center,
            ) { Text(tr("CD"), color = Color.White, fontWeight = FontWeight.Bold, fontSize = 24.sp) }
            Spacer(Modifier.height(12.dp))
            Text(tr("CopyDesk"), color = Color.White, style = MaterialTheme.typography.headlineSmall)
            Text(tr("Sign in to your shop"), color = Cd.SideSub, style = MaterialTheme.typography.bodyMedium)
        }
        if (!configured) Banner("Google sign-in isn't set up in this build yet. You can still use the app.")
        error?.let { Banner(it.removePrefix("✓ "), bad = !it.startsWith("✓ ")) }
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            CdCard {
                Text(tr("Login with Google or email"), style = MaterialTheme.typography.titleMedium)
                Text(
                    "Use the Google account of the shop owner. It shows your shop's day on this phone and works with " +
                        "My account on copydesk.mehrzad.pk.",
                    style = MaterialTheme.typography.bodyMedium,
                )
                CdButton(
                    if (busy) "Signing in…" else "Continue with Google",
                    onClick = {
                        error = null
                        busy = true
                        scope.launch {
                            when (val g = googleIdToken(context, BuildConfig.GOOGLE_WEB_CLIENT_ID)) {
                                is GoogleResult.Token -> try {
                                    val session = withContext(Dispatchers.IO) {
                                        container.cloud.signInWithGoogle(g.idToken, container.prefs.phoneName.value)
                                    }
                                    container.ownerAccount.save(session)
                                    container.prefs.loginDone = true
                                    onDone()
                                } catch (e: CloudException) {
                                    error = e.message
                                } catch (e: java.io.IOException) {
                                    error = "No internet. Connect and try again."
                                }
                                is GoogleResult.Failed -> error = g.message
                                GoogleResult.Cancelled -> Unit
                            }
                            busy = false
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                    kind = Kind.Primary,
                    enabled = configured && !busy,
                )
                Text(tr("We only read your name and email from Google. ID cards, photos and customer numbers stay in the shop."),
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            EmailSignInCard(
                container,
                onSignedIn = { session ->
                    container.ownerAccount.save(session)
                    container.prefs.loginDone = true
                    onDone()
                },
                onMessage = { text, bad -> error = text?.let { if (bad) it else "✓ $it" } },
            )
            CdButton("Try with sample data", onClick = onSample, modifier = Modifier.fillMaxWidth())
            TextButton(
                onClick = {
                    container.prefs.loginDone = true
                    onDone()
                },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(tr("Use this phone only as the shop camera (sign in later)"),
                    color = Cd.Pri,
                    textAlign = TextAlign.Center,
                    style = MaterialTheme.typography.bodySmall,
                )
            }
            Text(
                "CopyDesk ${BuildConfig.VERSION_NAME} · Mehrzad Technologies",
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.fillMaxWidth().navigationBarsPadding(),
                textAlign = TextAlign.Center,
            )
        }
    }
}
