package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.core.owner.CloudPlans
import pk.mehrzad.copydesk.ui.theme.Cd

private val PERIODS = listOf("month" to "1 month", "quarter" to "3 months", "year" to "1 year")
private val METHODS = mapOf("jazzcash" to "JazzCash", "easypaisa" to "Easypaisa", "bank" to "Bank", "raast" to "Raast", "cash" to "Cash")

/** Pay, then send the transaction ID from the phone: renew or add PCs. Mehrzad Technologies checks it. */
@Composable
fun RenewDialog(container: AppContainer, token: String, shopId: String, currentPcs: Int, onClose: (String?) -> Unit) {
    val scope = rememberCoroutineScope()
    var plans by remember { mutableStateOf<CloudPlans?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var period by remember { mutableStateOf("year") }
    var pcs by remember { mutableIntStateOf(currentPcs.coerceAtLeast(1)) }
    var method by remember { mutableStateOf("jazzcash") }
    var ref by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        try {
            plans = withContext(Dispatchers.IO) { container.cloud.plans() }
        } catch (e: Exception) {
            error = (e as? CloudException)?.message ?: "No internet. Connect and try again."
        }
    }
    val pkg = plans?.packages?.firstOrNull()
    val total = pkg?.price(period, pcs) ?: 0L
    AlertDialog(
        onDismissRequest = { if (!busy) onClose(null) },
        title = { Text(tr("Renew or add PCs")) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                error?.let { Text(it, color = Cd.Bad) }
                if (plans == null && error == null) CircularProgressIndicator(color = Cd.Pri)
                if (pkg != null) {
                    Text("${pkg.name} package", fontWeight = FontWeight.SemiBold)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        PERIODS.filter { pkg.base(it.first) > 0 }.forEach { (id, label) ->
                            FilterChip(selected = period == id, onClick = { period = id }, label = { Text(label) })
                        }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(tr("PCs in this shop"), modifier = Modifier.weight(1f))
                        TextButton(onClick = { if (pcs > 1) pcs-- }) { Text(tr("−")) }
                        Text("$pcs", fontWeight = FontWeight.Bold)
                        TextButton(onClick = { if (pcs < (plans?.maxPcs ?: 20)) pcs++ }) { Text(tr("+")) }
                    }
                    Text(
                        if (total > 0) "Total: Rs %,d".format(total) + (if (pcs > 1) " (Rs %,d first PC + %d × Rs %,d)".format(pkg.base(period), pcs - 1, pkg.extra(period)) else "")
                        else "This period is for one PC only.",
                        fontWeight = FontWeight.Bold,
                    )
                    Text("How to pay: " + (plans?.paymentDetails ?: ""), style = MaterialTheme.typography.bodySmall)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
                        (plans?.methods ?: METHODS.keys.toList()).take(3).forEach { m ->
                            FilterChip(selected = method == m, onClick = { method = m }, label = { Text(METHODS[m] ?: m) })
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
                        (plans?.methods ?: METHODS.keys.toList()).drop(3).forEach { m ->
                            FilterChip(selected = method == m, onClick = { method = m }, label = { Text(METHODS[m] ?: m) })
                        }
                    }
                    OutlinedTextField(ref, { ref = it.take(60) }, label = { Text(tr("Transaction ID or reference")) }, singleLine = true, modifier = Modifier.fillMaxWidth())
                }
            }
        },
        confirmButton = {
            TextButton(
                enabled = !busy && pkg != null && total > 0 && ref.trim().length >= 4,
                onClick = {
                    busy = true
                    error = null
                    scope.launch {
                        try {
                            val msg = withContext(Dispatchers.IO) { container.cloud.placeOrder(token, shopId, pkg!!.id, period, pcs, method, ref) }
                            onClose(msg)
                        } catch (e: CloudException) {
                            error = e.message
                        } catch (e: java.io.IOException) {
                            error = "No internet. Connect and try again."
                        }
                        busy = false
                    }
                },
            ) { Text(if (busy) "Sending…" else "Send for checking") }
        },
        dismissButton = { TextButton(onClick = { onClose(null) }, enabled = !busy) { Text(tr("Cancel")) } },
    )
}
