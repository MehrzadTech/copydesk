package pk.mehrzad.copydesk.ui.nav

import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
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
import pk.mehrzad.copydesk.ui.screens.CounterScreen
import pk.mehrzad.copydesk.ui.screens.AdminScreen
import pk.mehrzad.copydesk.ui.screens.HomeScreen
import pk.mehrzad.copydesk.ui.screens.SendFilesScreen
import pk.mehrzad.copydesk.ui.screens.LoginScreen
import pk.mehrzad.copydesk.ui.screens.OnboardingScreen
import pk.mehrzad.copydesk.ui.screens.OwnerScreen
import pk.mehrzad.copydesk.ui.screens.PairScreen
import pk.mehrzad.copydesk.ui.screens.QueueScreen
import pk.mehrzad.copydesk.ui.screens.SettingsScreen

object Routes {
    const val ONBOARDING = "onboarding"
    const val LOGIN = "login"
    const val OWNER_DEMO = "owner_demo"
    const val SEND_FILES = "send_files"
    const val ADMIN = "admin"
    const val HOME = "home"
    const val PAIR = "pair"
    const val HUB = "hub"
    const val CAMERA = "camera/{kind}"
    const val QUEUE = "queue"
    const val SETTINGS = "settings"
    const val OWNER = "owner"
    const val COUNTER = "counter"
    fun camera(kind: JobKind) = "camera/${kind.name}"
}

@Composable
fun CopyDeskNav(container: AppContainer, start: String) {
    val nav: NavHostController = rememberNavController()
    val shared by container.shared.collectAsState()
    androidx.compose.runtime.LaunchedEffect(shared) {
        if (shared.isNotEmpty() && nav.currentDestination?.route != Routes.SEND_FILES &&
            nav.currentDestination?.route !in listOf(Routes.ONBOARDING, Routes.LOGIN)
        ) {
            nav.navigate(Routes.SEND_FILES)
        }
    }
    NavHost(navController = nav, startDestination = start) {
        composable(Routes.ONBOARDING) {
            OnboardingScreen(onDone = {
                container.prefs.onboarded = true
                val next = if (container.prefs.loginDone || container.ownerAccount.account.value != null) Routes.HOME else Routes.LOGIN
                nav.navigate(next) { popUpTo(Routes.ONBOARDING) { inclusive = true } }
            })
        }
        composable(Routes.LOGIN) {
            LoginScreen(
                container = container,
                onDone = {
                    if (!nav.popBackStack(Routes.HOME, inclusive = false)) {
                        nav.navigate(Routes.HOME) { popUpTo(Routes.LOGIN) { inclusive = true } }
                    }
                },
                onSample = { nav.navigate(Routes.OWNER_DEMO) },
            )
        }
        composable(Routes.OWNER_DEMO) {
            OwnerScreen(container = container, onBack = { nav.popBackStack() }, startInDemo = true)
        }
        composable(Routes.HOME) {
            HomeScreen(
                container = container,
                onConnect = { nav.navigate(Routes.PAIR) },
                onJob = { kind -> nav.navigate(Routes.camera(kind)) },
                onQueue = { nav.navigate(Routes.QUEUE) },
                onOwner = { nav.navigate(Routes.OWNER) },
                onSettings = { nav.navigate(Routes.SETTINGS) },
                onSignIn = { nav.navigate(Routes.LOGIN) },
                onSendFiles = { nav.navigate(Routes.SEND_FILES) },
                onAdmin = { nav.navigate(Routes.ADMIN) },
                onCounter = { nav.navigate(Routes.COUNTER) },
            )
        }
        composable(Routes.SEND_FILES) {
            SendFilesScreen(
                container = container,
                onBack = { nav.popBackStack() },
                onConnect = { nav.navigate(Routes.PAIR) },
                onQueue = { nav.navigate(Routes.QUEUE) { popUpTo(Routes.SEND_FILES) { inclusive = true } } },
            )
        }
        composable(Routes.ADMIN) {
            AdminScreen(container = container, onBack = { nav.popBackStack() }, onOwner = { nav.navigate(Routes.OWNER) })
        }
        composable(Routes.PAIR) {
            PairScreen(
                container = container,
                onBack = { nav.popBackStack() },
                onPaired = { nav.popBackStack() },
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
                onSignIn = { nav.navigate(Routes.LOGIN) },
            )
        }
        composable(Routes.COUNTER) {
            CounterScreen(container = container, onBack = { nav.popBackStack() }, onOwner = { nav.navigate(Routes.OWNER) })
        }
        composable(Routes.OWNER) {
            OwnerScreen(container = container, onBack = { nav.popBackStack() })
        }
    }
}
