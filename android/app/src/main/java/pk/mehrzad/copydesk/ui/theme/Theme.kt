package pk.mehrzad.copydesk.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import pk.mehrzad.copydesk.R
import pk.mehrzad.copydesk.core.owner.JobStatus

/** Colours from the desktop theme (desktop/app/ui/theme.py). */
object Cd {
    val Pri = Color(0xFF2447A8)
    val PriDark = Color(0xFF1E3C8F)
    val PriLight = Color(0xFFE6EEFF)
    val Bg = Color(0xFFF3F5F9)
    val Line = Color(0xFFDDE2EC)
    val Field = Color(0xFFC9D1E0)
    val Text = Color(0xFF1B2230)
    val Muted = Color(0xFF5B6478)
    val Ok = Color(0xFF1E8A4C)
    val Warn = Color(0xFFC77700)
    val Bad = Color(0xFFC8372D)
    val Dark = Color(0xFF0F1B3D)
    val DarkRaised = Color(0xFF1E2C57)
    val Amber = Color(0xFFF2A541)
    val SideText = Color(0xFFC9D1E0)
    val SideSub = Color(0xFFAEB8D6)
    val Header = Color(0xFFF7F8FB)
    val Disabled = Color(0xFFA9B2C4)
    val BannerBg = Color(0xFFFFF2D9)
    val BannerText = Color(0xFF7A4A00)
    val BadBg = Color(0xFFFDE8E6)
    val Shop = Color(0xFFB4530A)
    val ShopLight = Color(0xFFFFF0DC)
    val Delivered = Color(0xFF8A93A6)

    fun status(s: JobStatus): Color = when (s) {
        JobStatus.WAITING -> Muted
        JobStatus.WORKING -> Pri
        JobStatus.READY -> Ok
        JobStatus.DELIVERED -> Delivered
        JobStatus.CANCELLED -> Bad
    }
}

val Inter = FontFamily(
    Font(R.font.inter_regular, FontWeight.Normal),
    Font(R.font.inter_medium, FontWeight.Medium),
    Font(R.font.inter_semibold, FontWeight.SemiBold),
    Font(R.font.inter_bold, FontWeight.Bold),
)

val UrduFont = FontFamily(Font(R.font.noto_nastaliq_urdu_regular))

private val CdType = Typography(
    displaySmall = TextStyle(fontFamily = Inter, fontWeight = FontWeight.Bold, fontSize = 26.sp, lineHeight = 32.sp),
    headlineSmall = TextStyle(fontFamily = Inter, fontWeight = FontWeight.Bold, fontSize = 20.sp, lineHeight = 26.sp),
    titleLarge = TextStyle(fontFamily = Inter, fontWeight = FontWeight.Bold, fontSize = 18.sp, lineHeight = 24.sp),
    titleMedium = TextStyle(fontFamily = Inter, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, lineHeight = 20.sp),
    titleSmall = TextStyle(fontFamily = Inter, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, lineHeight = 19.sp),
    bodyLarge = TextStyle(fontFamily = Inter, fontWeight = FontWeight.Normal, fontSize = 15.sp, lineHeight = 21.sp),
    bodyMedium = TextStyle(fontFamily = Inter, fontWeight = FontWeight.Normal, fontSize = 14.sp, lineHeight = 20.sp),
    bodySmall = TextStyle(fontFamily = Inter, fontWeight = FontWeight.Normal, fontSize = 12.sp, lineHeight = 16.sp, color = Cd.Muted),
    labelLarge = TextStyle(fontFamily = Inter, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, lineHeight = 18.sp),
    labelMedium = TextStyle(fontFamily = Inter, fontWeight = FontWeight.SemiBold, fontSize = 12.sp, lineHeight = 16.sp),
    labelSmall = TextStyle(fontFamily = Inter, fontWeight = FontWeight.SemiBold, fontSize = 11.sp, lineHeight = 14.sp),
)

private val CdColors = lightColorScheme(
    primary = Cd.Pri,
    onPrimary = Color.White,
    primaryContainer = Cd.PriLight,
    onPrimaryContainer = Cd.Pri,
    secondary = Cd.Ok,
    onSecondary = Color.White,
    background = Cd.Bg,
    onBackground = Cd.Text,
    surface = Color.White,
    onSurface = Cd.Text,
    surfaceVariant = Cd.Header,
    onSurfaceVariant = Cd.Muted,
    surfaceContainer = Color.White,
    surfaceContainerHigh = Color.White,
    surfaceContainerHighest = Color.White,
    outline = Cd.Field,
    outlineVariant = Cd.Line,
    error = Cd.Bad,
    onError = Color.White,
)

@Composable
fun CopyDeskTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = CdColors, typography = CdType, content = content)
}
