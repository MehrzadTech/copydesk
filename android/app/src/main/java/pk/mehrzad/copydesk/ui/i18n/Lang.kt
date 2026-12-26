package pk.mehrzad.copydesk.ui.i18n

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import org.json.JSONObject

/**
 * Screen language: English (default), Roman Urdu, Urdu, Sindhi.
 * Texts are written in English in the code; [tr] looks each one up in assets/i18n/<lang>.json
 * (the same word lists as the desktop app). A text with no translation stays in English.
 */
object Lang {
    data class Choice(val code: String, val label: String)

    val CHOICES = listOf(Choice("en", "English"), Choice("ru", "Roman Urdu"), Choice("ur", "اردو"), Choice("sd", "سنڌي"))
    private const val PREFS = "copydesk"
    private const val KEY = "ui_language"

    var code by mutableStateOf("en")
        private set
    private var map: Map<String, String> = emptyMap()
    private var app: Context? = null

    val rtl: Boolean get() = code == "ur" || code == "sd"

    fun init(context: Context) {
        app = context.applicationContext
        set(context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, "en") ?: "en", save = false)
    }

    fun set(newCode: String, save: Boolean = true) {
        val c = CHOICES.firstOrNull { it.code == newCode }?.code ?: "en"
        val ctx = app
        map = if (c == "en" || ctx == null) emptyMap() else runCatching {
            val o = JSONObject(ctx.assets.open("i18n/$c.json").bufferedReader(Charsets.UTF_8).use { r -> r.readText() })
            val out = HashMap<String, String>(o.length() * 2)
            for (k in o.keys()) out[k] = o.getString(k)
            out
        }.getOrDefault(emptyMap())
        if (save && ctx != null) ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, c).apply()
        code = c
    }

    /** The text in the chosen language. Leading signs such as "✓ " or "● " are kept. */
    fun tr(s: String): String {
        if (code == "en" || s.isBlank()) return s
        map[s]?.let { return it }
        val i = s.indexOfFirst { it.isLetterOrDigit() || it == '(' }
        if (i > 0) map[s.substring(i)]?.let { return s.substring(0, i) + it }
        val t = s.trimEnd('.', ' ')
        if (t != s) map[t]?.let { return it + s.substring(t.length) }
        return s
    }
}

fun tr(s: String): String = Lang.tr(s)
