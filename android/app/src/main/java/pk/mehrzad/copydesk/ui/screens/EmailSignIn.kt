package pk.mehrzad.copydesk.ui.screens

import pk.mehrzad.copydesk.ui.i18n.tr
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import pk.mehrzad.copydesk.AppContainer
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.core.owner.CloudSession
import pk.mehrzad.copydesk.ui.components.CdButton
import pk.mehrzad.copydesk.ui.components.CdCard
import pk.mehrzad.copydesk.ui.components.Kind
import pk.mehrzad.copydesk.ui.theme.Cd

private enum class EmailMode { LOGIN, REGISTER, FORGOT }

/**
 * Sign in, create an account or ask for a password reset link with an email address. Works for any
 * shop; the same account opens My account on copydesk.mehrzad.pk.
 */
@Composable
fun EmailSignInCard(container: AppContainer, onSignedIn: (CloudSession) -> Unit, onMessage: (String?, Boolean) -> Unit) {
    val scope = rememberCoroutineScope()
    var mode by remember { mutableStateOf(EmailMode.LOGIN) }
    var name by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }
    var pass by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }

    fun run(block: suspend () -> Unit) {
        onMessage(null, false)
        busy = true
        scope.launch {
            try {
                block()
            } catch (e: CloudException) {
                onMessage(e.message, true)
            } catch (e: java.io.IOException) {
                onMessage("No internet. Connect and try again.", true)
            }
            busy = false
        }
    }

    CdCard(title = when (mode) { EmailMode.LOGIN -> "Sign in with email"; EmailMode.REGISTER -> "Create an account"; EmailMode.FORGOT -> "Forgot password" }) {
        if (mode == EmailMode.REGISTER) {
            OutlinedTextField(name, { name = it.take(80) }, label = { Text(tr("Your name")) }, singleLine = true, modifier = Modifier.fillMaxWidth())
        }
        OutlinedTextField(
            email, { email = it.trim().take(120) }, label = { Text(tr("Email (Gmail is best)")) }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth(),
        )
        if (mode != EmailMode.FORGOT) {
            OutlinedTextField(
                pass, { pass = it.take(200) }, label = { Text(if (mode == EmailMode.REGISTER) "Password (8 characters or more)" else "Password") },
                singleLine = true, visualTransformation = PasswordVisualTransformation(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password), modifier = Modifier.fillMaxWidth(),
            )
        }
        val device = container.prefs.phoneName.value
        CdButton(
            when {
                busy -> "Please wait…"
                mode == EmailMode.LOGIN -> "Sign in"
                mode == EmailMode.REGISTER -> "Create account"
                else -> "Email me a reset link"
            },
            onClick = {
                when (mode) {
                    EmailMode.LOGIN -> run { onSignedIn(withContext(Dispatchers.IO) { container.cloud.signInWithPassword(email, pass, device) }) }
                    EmailMode.REGISTER -> run {
                        if (pass.length < 8) throw CloudException("Use a password of at least 8 characters.")
                        val s = withContext(Dispatchers.IO) { container.cloud.register(email, pass, name, device) }
                        onSignedIn(s)
                    }
                    EmailMode.FORGOT -> run { onMessage(withContext(Dispatchers.IO) { container.cloud.forgotPassword(email) }, false) }
                }
            },
            modifier = Modifier.fillMaxWidth(),
            kind = Kind.Primary,
            enabled = !busy && email.contains("@"),
        )
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            if (mode != EmailMode.LOGIN) {
                TextButton(onClick = { mode = EmailMode.LOGIN }) { Text(tr("Back to sign in"), color = Cd.Pri) }
            } else {
                TextButton(onClick = { mode = EmailMode.FORGOT }) { Text(tr("Forgot password?"), color = Cd.Pri) }
                TextButton(onClick = { mode = EmailMode.REGISTER }) { Text(tr("Create account"), color = Cd.Pri) }
            }
        }
        if (mode == EmailMode.REGISTER) {
            Text(tr("We email you a link to confirm the address."), style = MaterialTheme.typography.bodySmall)
        }
    }
}
