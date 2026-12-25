package pk.mehrzad.copydesk.auth

import android.content.Context
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import java.security.SecureRandom
import java.util.Base64

/** Result of asking Android for a Google ID token. */
sealed interface GoogleResult {
    data class Token(val idToken: String) : GoogleResult
    data object Cancelled : GoogleResult
    data class Failed(val message: String) : GoogleResult
}

/**
 * Google sign-in through Android's Credential Manager ("Sign in with Google" button flow).
 * [webClientId] is the OAuth **Web** client id; the CopyDesk server checks the token against it.
 * [activityContext] must be an Activity, because Android shows its own account picker.
 */
suspend fun googleIdToken(activityContext: Context, webClientId: String): GoogleResult {
    if (webClientId.isBlank()) return GoogleResult.Failed("Google sign-in isn't set up in this build of the app yet.")
    val nonce = Base64.getUrlEncoder().withoutPadding().encodeToString(ByteArray(16).also { SecureRandom().nextBytes(it) })
    val option = GetSignInWithGoogleOption.Builder(webClientId).setNonce(nonce).build()
    val request = GetCredentialRequest.Builder().addCredentialOption(option).build()
    return try {
        val result = CredentialManager.create(activityContext).getCredential(activityContext, request)
        val cred = result.credential
        if (cred is CustomCredential && cred.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL) {
            GoogleResult.Token(GoogleIdTokenCredential.createFrom(cred.data).idToken)
        } else {
            GoogleResult.Failed("Android returned another kind of sign-in. Try again.")
        }
    } catch (e: GetCredentialCancellationException) {
        GoogleResult.Cancelled
    } catch (e: NoCredentialException) {
        GoogleResult.Failed("No Google account is on this phone. Add one in Android Settings > Accounts, then try again.")
    } catch (e: GetCredentialException) {
        GoogleResult.Failed("Google sign-in didn't finish: ${e.message ?: e.type}")
    } catch (e: Exception) {
        GoogleResult.Failed("Google sign-in didn't finish: ${e.message ?: e.javaClass.simpleName}")
    }
}
