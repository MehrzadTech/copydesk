package pk.mehrzad.copydesk.core.util

import java.text.NumberFormat
import java.util.Locale

object Money {
    private val fmt: NumberFormat = NumberFormat.getIntegerInstance(Locale.US)

    /** Whole rupees as the desktop shows them: "Rs 1,250", "-Rs 50". */
    fun rs(amount: Long): String = if (amount < 0) "-Rs ${fmt.format(-amount)}" else "Rs ${fmt.format(amount)}"
}
