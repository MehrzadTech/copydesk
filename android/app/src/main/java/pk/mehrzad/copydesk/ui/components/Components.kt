package pk.mehrzad.copydesk.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import pk.mehrzad.copydesk.ui.theme.Cd

enum class Kind { Default, Primary, Success, Danger, Ghost }

private val CardShape = RoundedCornerShape(12.dp)
private val ButtonShape = RoundedCornerShape(8.dp)

/** White card with a 1 dp line border and 12 dp corners, like the desktop #Card. */
@Composable
fun CdCard(
    modifier: Modifier = Modifier,
    title: String? = null,
    sub: String? = null,
    trailing: (@Composable () -> Unit)? = null,
    padding: Int = 16,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier = modifier,
        shape = CardShape,
        color = Color.White,
        border = BorderStroke(1.dp, Cd.Line),
    ) {
        Column(Modifier.padding(padding.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            if (title != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(tr(title), style = MaterialTheme.typography.titleMedium)
                    if (sub != null) {
                        Spacer(Modifier.width(8.dp))
                        Text(tr(sub), style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    Spacer(Modifier.weight(1f))
                    trailing?.invoke()
                }
            }
            content()
        }
    }
}

@Composable
fun CdButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    kind: Kind = Kind.Default,
    enabled: Boolean = true,
    icon: ImageVector? = null,
) {
    val pad = PaddingValues(horizontal = 14.dp, vertical = 10.dp)
    val label: @Composable RowScope.() -> Unit = {
        if (icon != null) {
            Icon(icon, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(6.dp))
        }
        Text(tr(text), style = MaterialTheme.typography.labelLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
    when (kind) {
        Kind.Primary, Kind.Success, Kind.Danger -> {
            val c = when (kind) {
                Kind.Success -> Cd.Ok
                Kind.Danger -> Cd.Bad
                else -> Cd.Pri
            }
            Button(
                onClick = onClick,
                modifier = modifier.heightIn(min = 46.dp),
                enabled = enabled,
                shape = ButtonShape,
                contentPadding = pad,
                colors = ButtonDefaults.buttonColors(
                    containerColor = c,
                    contentColor = Color.White,
                    disabledContainerColor = Cd.Header,
                    disabledContentColor = Cd.Disabled,
                ),
                content = label,
            )
        }
        Kind.Default -> OutlinedButton(
            onClick = onClick,
            modifier = modifier.heightIn(min = 46.dp),
            enabled = enabled,
            shape = ButtonShape,
            contentPadding = pad,
            border = BorderStroke(1.dp, if (enabled) Cd.Field else Cd.Line),
            colors = ButtonDefaults.outlinedButtonColors(
                containerColor = Color.White,
                contentColor = Cd.Text,
                disabledContainerColor = Cd.Header,
                disabledContentColor = Cd.Disabled,
            ),
            content = label,
        )
        Kind.Ghost -> TextButton(
            onClick = onClick,
            modifier = modifier,
            enabled = enabled,
            shape = ButtonShape,
            colors = ButtonDefaults.textButtonColors(contentColor = Cd.Pri),
            content = label,
        )
    }
}

/** Status chip: the colour at 13 % behind the same colour text (desktop theme.chip). */
@Composable
fun StatusChip(text: String, color: Color = Cd.Pri, modifier: Modifier = Modifier) {
    Text(
        tr(text),
        modifier = modifier
            .clip(RoundedCornerShape(9.dp))
            .background(color.copy(alpha = 0.13f))
            .padding(horizontal = 9.dp, vertical = 2.dp),
        color = color,
        fontSize = 11.sp,
        fontWeight = FontWeight.SemiBold,
        maxLines = 1,
    )
}

/** Navy brand bar, like the desktop sidebar's brand block. */
@Composable
fun BrandBar(
    title: String = "CopyDesk",
    subtitle: String? = null,
    onBack: (() -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    Row(
        Modifier
            .fillMaxWidth()
            .background(Cd.Dark)
            .statusBarsPadding()
            .padding(start = if (onBack == null) 18.dp else 4.dp, end = 6.dp, top = 8.dp, bottom = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (onBack != null) {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back", tint = Color.White)
            }
        }
        Column(Modifier.weight(1f)) {
            Text(tr(title), color = Color.White, style = MaterialTheme.typography.titleLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (subtitle != null) {
                Text(tr(subtitle), color = Cd.SideSub, fontSize = 11.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        actions()
    }
}

/** Big job tile, like the desktop counter tiles. */
@Composable
fun Tile(
    emoji: String,
    title: String,
    sub: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    badge: (@Composable () -> Unit)? = null,
) {
    Surface(
        modifier = modifier
            .clip(CardShape)
            .clickable(enabled = enabled, onClick = onClick),
        shape = CardShape,
        color = Color.White,
        border = BorderStroke(1.dp, Cd.Line),
    ) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier
                    .size(44.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(Cd.PriLight),
                contentAlignment = Alignment.Center,
            ) { Text(emoji, fontSize = 22.sp) }
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(tr(title), style = MaterialTheme.typography.titleSmall, color = if (enabled) Cd.Text else Cd.Disabled)
                Text(tr(sub), style = MaterialTheme.typography.bodySmall)
            }
            badge?.invoke()
        }
    }
}

@Composable
fun PageHeader(title: String, sub: String? = null, modifier: Modifier = Modifier) {
    Column(modifier.padding(bottom = 2.dp)) {
        Text(tr(title), style = MaterialTheme.typography.headlineSmall)
        if (sub != null) Text(tr(sub), style = MaterialTheme.typography.bodySmall)
    }
}

/** Amber notice bar (desktop #Banner) or red (#BannerBad). */
@Composable
fun Banner(text: String, bad: Boolean = false, modifier: Modifier = Modifier) {
    Box(
        modifier
            .fillMaxWidth()
            .background(if (bad) Cd.BadBg else Cd.BannerBg)
            .border(BorderStroke(1.dp, if (bad) Cd.Bad else Cd.Amber), RoundedCornerShape(0.dp))
            .padding(horizontal = 16.dp, vertical = 10.dp),
    ) {
        Text(tr(text), color = if (bad) Cd.Bad else Cd.BannerText, style = MaterialTheme.typography.bodySmall)
    }
}

@Composable
fun Stat(label: String, value: String, modifier: Modifier = Modifier, valueColor: Color = Cd.Text) {
    Column(modifier) {
        Text(tr(label), style = MaterialTheme.typography.bodySmall)
        Text(value, style = MaterialTheme.typography.displaySmall.copy(fontSize = 22.sp), color = valueColor, maxLines = 1)
    }
}

/** A label / value row for settings and summaries. */
@Composable
fun InfoRow(label: String, value: String, valueColor: Color = Cd.Text) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(tr(label), style = MaterialTheme.typography.bodyMedium, color = Cd.Muted, modifier = Modifier.weight(1f))
        Text(value, style = MaterialTheme.typography.bodyMedium, color = valueColor, fontWeight = FontWeight.Medium)
    }
}

/** Step pill row: the current step is filled blue ("Capturing: BACK"), done steps show a tick. */
@Composable
fun StepPills(steps: List<Triple<String, Boolean, Boolean>>, modifier: Modifier = Modifier) {
    Row(modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        steps.forEach { (label, done, current) ->
            val bg = if (current) Cd.Pri else Color.White
            val fg = if (current) Color.White else if (done) Cd.Ok else Cd.Text
            val text = when {
                current && steps.size > 1 -> "Capturing: ${label.uppercase()}"
                done -> "✓ $label"
                else -> label
            }
            Box(
                Modifier
                    .weight(1f)
                    .clip(ButtonShape)
                    .background(bg)
                    .border(BorderStroke(1.dp, if (current) Cd.Pri else Cd.Field), ButtonShape)
                    .padding(vertical = 9.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(text, color = fg, style = MaterialTheme.typography.labelLarge, maxLines = 1)
            }
        }
    }
}
