package pk.mehrzad.copydesk.data

import android.content.Context
import android.os.Build
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import pk.mehrzad.copydesk.core.pairing.PairingCode

/** Small private settings. No photo, card number or customer data is ever stored here. */
class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("copydesk", Context.MODE_PRIVATE)

    private val _pairing = MutableStateFlow(readPairing())
    val pairing: StateFlow<PairingCode?> = _pairing.asStateFlow()

    private val _autoCapture = MutableStateFlow(sp.getBoolean(K_AUTO, true))
    val autoCapture: StateFlow<Boolean> = _autoCapture.asStateFlow()

    private val _phoneName = MutableStateFlow(sp.getString(K_NAME, null) ?: defaultPhoneName())
    val phoneName: StateFlow<String> = _phoneName.asStateFlow()

    var onboarded: Boolean
        get() = sp.getBoolean(K_ONBOARDED, false)
        set(v) = sp.edit().putBoolean(K_ONBOARDED, v).apply()

    val pairedAt: Long get() = sp.getLong(K_PAIRED_AT, 0L)

    /** True once the person signed in with Google or chose to use the app without signing in. */
    var loginDone: Boolean
        get() = sp.getBoolean(K_LOGIN_DONE, false)
        set(v) = sp.edit().putBoolean(K_LOGIN_DONE, v).apply()

    fun savePairing(code: PairingCode) {
        sp.edit()
            .putString(K_HOST, code.host)
            .putInt(K_PORT, code.port)
            .putString(K_KEY, code.key)
            .putString(K_PC_ID, code.pcId)
            .putString(K_PC_NAME, code.pcName)
            .putString(K_SHOP, code.shop)
            .putLong(K_PAIRED_AT, System.currentTimeMillis())
            .apply()
        _pairing.value = code
    }

    fun clearPairing() {
        sp.edit().remove(K_HOST).remove(K_PORT).remove(K_KEY).remove(K_PC_ID).remove(K_PC_NAME).remove(K_SHOP)
            .remove(K_PAIRED_AT).apply()
        _pairing.value = null
    }

    fun setAutoCapture(on: Boolean) {
        sp.edit().putBoolean(K_AUTO, on).apply()
        _autoCapture.value = on
    }

    fun setPhoneName(name: String) {
        val clean = name.trim().take(40).ifEmpty { defaultPhoneName() }
        sp.edit().putString(K_NAME, clean).apply()
        _phoneName.value = clean
    }

    private fun readPairing(): PairingCode? {
        val host = sp.getString(K_HOST, null) ?: return null
        val key = sp.getString(K_KEY, null) ?: return null
        return PairingCode(host, sp.getInt(K_PORT, PairingCode.DEFAULT_PORT), key, sp.getString(K_PC_ID, "").orEmpty(),
            sp.getString(K_PC_NAME, "").orEmpty(), sp.getString(K_SHOP, "").orEmpty())
    }

    companion object {
        private const val K_ONBOARDED = "onboarded"
        private const val K_HOST = "pc_host"
        private const val K_PORT = "pc_port"
        private const val K_KEY = "pc_key"
        private const val K_PAIRED_AT = "paired_at"
        private const val K_PC_ID = "pc_id"
        private const val K_PC_NAME = "pc_name"
        private const val K_SHOP = "pc_shop"
        private const val K_LOGIN_DONE = "login_done"
        private const val K_AUTO = "auto_capture"
        private const val K_NAME = "phone_name"

        fun defaultPhoneName(): String = "CopyDesk app · ${Build.MODEL}".take(40)
    }
}
