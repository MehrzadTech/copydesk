package pk.mehrzad.copydesk.core.owner

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

/**
 * Sample data for owner mode until the cloud account is connected. Contains no ID numbers and
 * no real people: customer names are made-up display names, as the desktop ledger stores them.
 */
class SampleOwnerRepository : OwnerRepository {
    override val isSample: Boolean = true

    override suspend fun load(today: LocalDate): OwnerSnapshot {
        val jobs = listOf(
            JobLine(1, LocalTime.of(9, 5), "ID copy ×4, Portal preset", 180, 180, JobStatus.DELIVERED),
            JobLine(2, LocalTime.of(9, 40), "B&W photocopy ×35", 350, 350, JobStatus.DELIVERED),
            JobLine(3, LocalTime.of(10, 15), "Passport photo sheet ×8", 300, 0, JobStatus.READY),
            JobLine(4, LocalTime.of(11, 2), "Scan to PDF ×6 pages", 120, 120, JobStatus.DELIVERED),
            JobLine(5, LocalTime.of(11, 48), "Form: character certificate", 150, 0, JobStatus.WORKING),
            JobLine(6, LocalTime.of(12, 20), "Colour print ×10", 400, 200, JobStatus.WAITING),
            JobLine(7, LocalTime.of(12, 31), "ID copy ×2", 40, 0, JobStatus.CANCELLED),
        )
        val totals = DayTotals(
            date = today,
            jobs = jobs.count { it.status != JobStatus.CANCELLED },
            opening = 2_000,
            cashIn = 850,
            cashOut = 150,
            digitalIn = 500,
            newUdhaar = 1_250,
            udhaarTotal = 9_640,
            closed = false,
            counted = null,
            printed = 64,
            printedBilled = 49,
        )
        val udhaar = listOf(
            UdhaarBalance("Govt. Boys School office", 4_200, today.minusDays(1)),
            UdhaarBalance("Al-Noor Academy", 2_350, today),
            UdhaarBalance("Union council office", 1_640, today.minusDays(6)),
            UdhaarBalance("Regular customer A", 900, today.minusDays(3)),
            UdhaarBalance("Regular customer B", 550, today.minusDays(12)),
        )
        val licence = LicenceInfo(
            plan = Plan.COUNTER,
            validUntil = today.plusDays(4),
            graceDays = 15,
            devices = listOf(
                DeviceInfo("Counter PC", DeviceKind.DESKTOP, LocalDateTime.of(today, LocalTime.of(12, 35))),
                DeviceInfo("Shop phone 1", DeviceKind.CAPTURE, LocalDateTime.of(today, LocalTime.of(12, 31))),
                DeviceInfo("Owner phone", DeviceKind.OWNER, LocalDateTime.of(today, LocalTime.of(12, 40))),
            ),
        )
        return OwnerSnapshot(
            shop = ShopInfo("Talani Photostate", "Jacobabad", Plan.COUNTER),
            totals = totals,
            jobs = jobs,
            ledgerSyncOn = true,
            udhaar = udhaar,
            licence = licence,
            alerts = OwnerAlerts.from(licence, totals, today) + Alert(
                "Update pack ready",
                "Forms and portal presets pack is ready. The PC installs it next time it is online.",
                AlertLevel.INFO,
            ),
            syncedAt = LocalDateTime.of(today, LocalTime.of(12, 40)),
        )
    }
}
