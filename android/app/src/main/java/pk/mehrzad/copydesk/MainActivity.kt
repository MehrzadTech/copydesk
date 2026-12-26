package pk.mehrzad.copydesk

import android.graphics.Color
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import pk.mehrzad.copydesk.ui.nav.CopyDeskNav
import pk.mehrzad.copydesk.ui.theme.CopyDeskTheme

class MainActivity : ComponentActivity() {
    @Volatile private var ready = false

    override fun onCreate(savedInstanceState: Bundle?) {
        val splash = installSplashScreen()
        super.onCreate(savedInstanceState)
        splash.setKeepOnScreenCondition { !ready }
        splash.setOnExitAnimationListener { provider ->
            provider.view.animate()
                .alpha(0f)
                .setDuration(250L)
                .withEndAction { provider.remove() }
                .start()
        }
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT),
        )

        val container = (application as CopyDeskApp).container
        container.shared.value = pk.mehrzad.copydesk.capture.SharedFiles.urisFrom(intent)
        val signedIn = container.ownerAccount.account.value != null
        val start = when {
            !container.prefs.onboarded -> "onboarding"
            !signedIn && !container.prefs.loginDone -> "login"
            else -> "home"
        }
        ready = true

        setContent {
            CopyDeskTheme {
                val dir = if (pk.mehrzad.copydesk.ui.i18n.Lang.rtl) androidx.compose.ui.unit.LayoutDirection.Rtl else androidx.compose.ui.unit.LayoutDirection.Ltr
                androidx.compose.runtime.CompositionLocalProvider(androidx.compose.ui.platform.LocalLayoutDirection provides dir) {
                    // Changing the language redraws every screen.
                    androidx.compose.runtime.key(pk.mehrzad.copydesk.ui.i18n.Lang.code) {
                        CopyDeskNav(container = container, start = start)
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val uris = pk.mehrzad.copydesk.capture.SharedFiles.urisFrom(intent)
        if (uris.isNotEmpty()) (application as CopyDeskApp).container.shared.value = uris
    }
}
