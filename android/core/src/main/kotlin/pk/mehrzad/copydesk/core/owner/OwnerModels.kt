package pk.mehrzad.copydesk.core.owner

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.temporal.ChronoUnit

enum class Plan(val label: String, val ownerMode: Boolean) {
    ID_DESK("ID Desk", false),
    COUNTER("Counter", true),
    PRO("Pro", true),
    TRIAL("Free trial", true),
    ;

    companion object {
        /** Plan ids used by the desktop licence and the cloud. */
        fun fromId(id: String?): Plan = when (id) {
            "id_desk" -> ID_DESK
            "pro" -> PRO
            "trial" -> TRIAL
            else -> COUNTER
        }
    }
}

/** Same statuses as the desktop counter. */
enum class JobStatus(val label: String) {
    WAITING("Waiting"), WORKING("Working"), READY("Ready"), DELIVERED("Delivered"), CANCELLED("Cancelled")
}

data class ShopInfo(val name: String, val city: String, val plan: Plan)

data class DayTotals(
    val date: LocalDate,
    val jobs: Int,
    val opening: Long,
    val cashIn: Long,
    val cashOut: Long,
    val digitalIn: Long,
    val newUdhaar: Long,
    val udhaarTotal: Long,
    val closed: Boolean,
    val counted: Long?,
    /** Pages the shop's PCs printed, and the pages billed for them; null when no PC counts its prints. */
    val printed: Int? = null,
    val printedBilled: Int? = null,
) {
    val expectedCash: Long get() = opening + cashIn - cashOut
    val takings: Long get() = cashIn + digitalIn
    val difference: Long? get() = counted?.let { it - expectedCash }
    /** Pages printed without a bill. */
    val missedPages: Int? get() = printed?.let { (it - (printedBilled ?: 0)).coerceAtLeast(0) }
}

/** Token-level job line: services and money only, never a customer's name or ID. */
data class JobLine(
    val tokenNo: Int,
    val time: LocalTime,
    val services: String,
    val total: Long,
    val paid: Long,
    val status: JobStatus,
) {
    val due: Long get() = (total - paid).coerceAtLeast(0)
}

data class UdhaarBalance(val displayName: String, val balance: Long, val updatedOn: LocalDate)

enum class LicenceState(val label: String) { VALID("Active"), GRACE("Grace period"), EXPIRED("Expired"), STOPPED("Stopped") }

enum class DeviceKind(val label: String) { DESKTOP("Shop PC"), CAPTURE("Capture phone"), OWNER("Owner phone") }

data class DeviceInfo(val name: String, val kind: DeviceKind, val lastSeen: LocalDateTime?)

data class LicenceInfo(
    val plan: Plan,
    val validUntil: LocalDate,
    val graceDays: Int,
    val devices: List<DeviceInfo>,
    /** Mehrzad Technologies stopped the licence (or it moved to another PC). */
    val stopped: Boolean = false,
    val lastCheckIn: LocalDateTime? = null,
    /** How many PCs the licence covers. */
    val pcs: Int = 1,
    /** Warn this many days before the end (set by Mehrzad Technologies). */
    val warnDays: Int = 5,
) {
    /** Same rule as the desktop licence: valid, then a grace period, then expired. */
    fun state(today: LocalDate): LicenceState = when {
        stopped -> LicenceState.STOPPED
        !today.isAfter(validUntil) -> LicenceState.VALID
        !today.isAfter(validUntil.plusDays(graceDays.toLong())) -> LicenceState.GRACE
        else -> LicenceState.EXPIRED
    }

    fun daysLeft(today: LocalDate): Long = ChronoUnit.DAYS.between(today, validUntil)
}

enum class AlertLevel { INFO, WARN, BAD }

data class Alert(val title: String, val body: String, val level: AlertLevel)

/** One of the shop's active licences with its activation key (shown only to the shop's own account). */
data class ShopKey(
    val licenceId: String,
    val plan: Plan,
    val validUntil: LocalDate,
    val state: String,
    val daysLeft: Int,
    val graceDays: Int,
    val pcs: Int,
    val pcsUsed: Int,
    val activationKey: String?,
) {
    /** "Expiring in 3 days", "Expired: 2 grace days left" and so on; null when nothing to say. */
    fun expiryLine(warnDays: Int): String? = when {
        state == "grace" -> "Expired on $validUntil. Works ${(graceDays + daysLeft).coerceAtLeast(0)} more day(s): renew now."
        state == "expired" -> "Expired on $validUntil. New jobs are locked: renew to unlock."
        state == "revoked" -> "Stopped by Mehrzad Technologies."
        daysLeft <= warnDays -> "Expiring in $daysLeft day(s), on $validUntil."
        else -> null
    }
}

data class OwnerSnapshot(
    val shop: ShopInfo,
    val totals: DayTotals,
    val jobs: List<JobLine>,
    val ledgerSyncOn: Boolean,
    val udhaar: List<UdhaarBalance>,
    val licence: LicenceInfo,
    val alerts: List<Alert>,
    val syncedAt: LocalDateTime?,
    /** False when the shop PC has sent nothing for this day yet. */
    val hasData: Boolean = true,
    /** True when the phone is offline and this is the last copy it saved. */
    val offline: Boolean = false,
    /** The shop's active licences and keys (empty in sample data). */
    val keys: List<ShopKey> = emptyList(),
)

/**
 * Where owner mode gets its numbers: the CopyDesk cloud ([CloudOwnerRepository]) or the
 * sample data demo ([SampleOwnerRepository]). [isSample] makes the UI show a banner.
 */
interface OwnerRepository {
    val isSample: Boolean
    suspend fun load(today: LocalDate): OwnerSnapshot
}

/** Builds the alerts owner mode shows from the licence and totals. */
object OwnerAlerts {
    fun from(licence: LicenceInfo, totals: DayTotals, today: LocalDate): List<Alert> {
        val out = mutableListOf<Alert>()
        val left = licence.daysLeft(today)
        when (licence.state(today)) {
            LicenceState.VALID -> if (left <= licence.warnDays) {
                out += Alert("Expiring in $left day(s)", "Your ${licence.plan.label} licence ends on ${licence.validUntil}. Renew in the Licence tab or on the website to keep new jobs open.", AlertLevel.WARN)
            }
            LicenceState.GRACE -> out += Alert(
                "Licence in grace period",
                "The licence ended on ${licence.validUntil}. New jobs lock after ${licence.validUntil.plusDays(licence.graceDays.toLong())}.",
                AlertLevel.WARN,
            )
            LicenceState.EXPIRED -> out += Alert("Licence expired", "New jobs are locked on the PC. Ledger and backup still work.", AlertLevel.BAD)
            LicenceState.STOPPED -> out += Alert("Licence stopped", "Mehrzad Technologies stopped this licence or it moved to another PC. Contact them to restart it.", AlertLevel.BAD)
        }
        totals.difference?.let { diff ->
            if (diff != 0L) out += Alert("Cash drawer difference", "Counted cash differs from expected by Rs ${kotlin.math.abs(diff)}.", AlertLevel.WARN)
        }
        totals.missedPages?.let { n ->
            if (n >= MISSED_WARN_FROM) out += Alert("Missed billing", "$n pages were printed without a bill: ${totals.printed} printed, ${totals.printedBilled ?: 0} billed.", AlertLevel.WARN)
        }
        return out
    }

    /** A few spoiled pages a day are normal; the desktop uses the same number. */
    const val MISSED_WARN_FROM = 10
}
