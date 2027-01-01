package pk.mehrzad.copydesk.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import pk.mehrzad.copydesk.ui.i18n.tr
import pk.mehrzad.copydesk.ui.theme.Cd

/** One option of a [MenuGrid]. [count] shows a small amber number on the tile when it is above 0. */
data class MenuItem(val icon: ImageVector, val title: String, val onClick: () -> Unit, val count: Int = 0)

private val Gap = 10.dp
private val MinTile = 96.dp

/**
 * A titled grid of options, like the desktop home screen: three in a row on a normal phone, two on a
 * very narrow one or with very large text, more on a tablet. Tiles in a row are equally tall.
 */
@Composable
fun MenuGrid(title: String, items: List<MenuItem>, colour: Color, back: Color, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(Gap)) {
        Text(tr(title), style = MaterialTheme.typography.titleMedium)
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val tile = MinTile * LocalDensity.current.fontScale.coerceAtLeast(1f)
            val columns = ((maxWidth + Gap) / (tile + Gap)).toInt().coerceIn(2, 6)
            Column(verticalArrangement = Arrangement.spacedBy(Gap)) {
                items.chunked(columns).forEach { row ->
                    Row(Modifier.fillMaxWidth().height(IntrinsicSize.Min), horizontalArrangement = Arrangement.spacedBy(Gap)) {
                        row.forEach { MenuTile(it, colour, back, Modifier.weight(1f).fillMaxHeight()) }
                        repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun MenuTile(item: MenuItem, colour: Color, back: Color, modifier: Modifier) {
    val shape = RoundedCornerShape(12.dp)
    Surface(
        modifier = modifier.clip(shape).clickable(role = Role.Button, onClick = item.onClick),
        shape = shape,
        color = Color.White,
        border = BorderStroke(1.dp, Cd.Line),
    ) {
        Box(Modifier.heightIn(min = 118.dp)) {
            Column(
                Modifier.fillMaxWidth().padding(start = 6.dp, end = 6.dp, top = 12.dp, bottom = 10.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Box(
                    Modifier.size(50.dp).clip(RoundedCornerShape(13.dp)).background(back),
                    contentAlignment = Alignment.Center,
                ) { Icon(item.icon, contentDescription = null, tint = colour, modifier = Modifier.size(27.dp)) }
                Text(
                    tr(item.title),
                    style = MaterialTheme.typography.titleSmall,
                    color = Cd.Text,
                    textAlign = TextAlign.Center,
                    maxLines = 3,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            if (item.count > 0) {
                Text(
                    if (item.count > 99) "99+" else "${item.count}",
                    modifier = Modifier
                        .align(Alignment.TopEnd)
                        .padding(6.dp)
                        .clip(RoundedCornerShape(9.dp))
                        .background(Cd.Warn)
                        .padding(horizontal = 7.dp, vertical = 2.dp),
                    color = Color.White,
                    style = MaterialTheme.typography.labelMedium,
                    maxLines = 1,
                )
            }
        }
    }
}
