package pk.mehrzad.copydesk.core

import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import pk.mehrzad.copydesk.core.owner.LicenceInfo
import pk.mehrzad.copydesk.core.owner.LicenceState
import pk.mehrzad.copydesk.core.owner.Plan
import pk.mehrzad.copydesk.core.owner.SampleOwnerRepository
import pk.mehrzad.copydesk.core.util.Money
import java.time.LocalDate

class OwnerTest {
    private val today = LocalDate.of(2026, 12, 25)

    @Test fun licenceStatesMatchDesktop() {
        val l = LicenceInfo(Plan.COUNTER, today, 15, emptyList())
        assertEquals(LicenceState.VALID, l.state(today))
        assertEquals(LicenceState.GRACE, l.state(today.plusDays(1)))
        assertEquals(LicenceState.GRACE, l.state(today.plusDays(15)))
        assertEquals(LicenceState.EXPIRED, l.state(today.plusDays(16)))
    }

    @Test fun sampleDataHasNoIdNumbers() = runBlocking {
        val s = SampleOwnerRepository().load(today)
        val text = s.toString()
        assertFalse(Regex("\\d{5}-?\\d{7}-?\\d").containsMatchIn(text))
        assertTrue(s.jobs.isNotEmpty())
        assertEquals(s.jobs.count { it.status.name != "CANCELLED" }, s.totals.jobs)
        assertTrue(s.alerts.any { it.title.contains("Licence") || it.title.startsWith("Expiring") })
    }

    @Test fun money() {
        assertEquals("Rs 1,250", Money.rs(1250))
        assertEquals("Rs 0", Money.rs(0))
        assertEquals("-Rs 50", Money.rs(-50))
    }
}
