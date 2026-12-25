package pk.mehrzad.copydesk.ui.nav

import androidx.compose.runtime.Composable
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.core.capture.JobKind
import pk.mehrzad.copydesk.ui.screens.CameraScreen
import pk.mehrzad.copydesk.ui.screens.CaptureHubScreen
import pk.mehrzad.copydesk.ui.screens.HomeScreen
import pk.mehrzad.copydesk.ui.screens.OnboardingScreen
import pk.mehrzad.copydesk.ui.screens.OwnerScreen
import pk.mehrzad.copydesk.ui.screens.PairScreen
import pk.mehrzad.copydesk.ui.screens.QueueScreen
import pk.mehrzad.copydesk.ui.screens.SettingsScreen

object Routes {
    const val ONBOARDING = "onboarding"
    const val HOME = "home"
    const val PAIR = "pair"
    const val HUB = "hub"
    const val CAMERA = "camera/{kind}"
    const val QUEUE = "queue"
    const val SETTINGS = "settings"
    const val OWNER = "owner"
    fun camera(kind: JobKind) = "camera/${kind.name}"
}

@Composable
fun CopyDeskNav(container: AppContainer, start: String) {
    val nav: NavHostController = rememberNavController()
    NavHost(navController = nav, startDestination = start) {
        composable(Routes.ONBOARDING) {
            OnboardingScreen(onDone = {
                container.prefs.onboarded = true
                nav.navigate(Routes.HOME) { popUpTo(Routes.ONBOARDING) { inclusive = true } }
            })
        }
        composable(Routes.HOME) {
            HomeScreen(
                container = container,
                onCapture = {
                    if (container.prefs.pairing.value == null) nav.navigate(Routes.PAIR) else nav.navigate(Routes.HUB)
                },
                onOwner = { nav.navigate(Routes.OWNER) },
                onSettings = { nav.navigate(Routes.SETTINGS) },
            )
        }
        composable(Routes.PAIR) {
            PairScreen(
                container = container,
                onBack = { nav.popBackStack() },
                onPaired = {
                    nav.navigate(Routes.HUB) { popUpTo(Routes.PAIR) { inclusive = true } }
                },
            )
        }
        composable(Routes.HUB) {
            CaptureHubScreen(
                container = container,
                onBack = { nav.popBackStack() },
                onJob = { kind -> nav.navigate(Routes.camera(kind)) },
                onQueue = { nav.navigate(Routes.QUEUE) },
                onPair = { nav.navigate(Routes.PAIR) },
            )
        }
        composable(
            Routes.CAMERA,
            arguments = listOf(navArgument("kind") { type = NavType.StringType }),
        ) { entry ->
            CameraScreen(
                kind = JobKind.fromRoute(entry.arguments?.getString("kind")),
                container = container,
                onBack = { nav.popBackStack() },
                onQueue = { nav.navigate(Routes.QUEUE) },
            )
        }
        composable(Routes.QUEUE) {
            QueueScreen(container = container, onBack = { nav.popBackStack() }, onPair = { nav.navigate(Routes.PAIR) })
        }
        composable(Routes.SETTINGS) {
            SettingsScreen(
                container = container,
                onBack = { nav.popBackStack() },
                onPair = { nav.navigate(Routes.PAIR) },
            )
        }
        composable(Routes.OWNER) {
            OwnerScreen(container = container, onBack = { nav.popBackStack() })
        }
    }
}
