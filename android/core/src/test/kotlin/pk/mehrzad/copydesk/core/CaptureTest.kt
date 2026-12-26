package pk.mehrzad.copydesk.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import pk.mehrzad.copydesk.core.capture.AutoShutter
import pk.mehrzad.copydesk.core.capture.CaptureState
import pk.mehrzad.copydesk.core.capture.FrameGeometry
import pk.mehrzad.copydesk.core.capture.JobKind
import pk.mehrzad.copydesk.core.capture.LumaGrid

class CaptureTest {
    @Test fun idCardIsFrontThenBack() {
        var s = CaptureState(JobKind.ID_CARD)
        assertEquals("front", s.current.side)
        s = s.afterShot()
        assertEquals("back", s.current.side)
        assertFalse(s.isComplete)
        s = s.afterShot()
        assertTrue(s.isComplete)
        assertEquals(s, s.afterShot())
        assertEquals("front", s.restart().current.side)
    }

    @Test fun idBatchGoesCustomerByCustomer() {
        var s = CaptureState(JobKind.ID_BATCH)
        assertEquals("Customer 1 · Front", s.stepLabel)
        s = s.afterShot(); assertEquals("Customer 1 · Back", s.stepLabel); assertEquals("back", s.current.side)
        s = s.afterShot(); assertEquals("Customer 2 · Front", s.stepLabel)
        s = s.afterShot().nextCustomer()             // customer 2 has no back worth copying
        assertEquals("Customer 3 · Front", s.stepLabel)
        assertEquals(s, s.nextCustomer())             // nothing to skip before a front
        assertEquals(false, s.isComplete)
    }

    @Test fun pagesRepeat() {
        var s = CaptureState(JobKind.DOCUMENT)
        repeat(5) { s = s.afterShot() }
        assertFalse(s.isComplete)
        assertEquals("page", s.current.side)
        assertEquals("Page 6", s.stepLabel)
    }

    @Test fun passportIsOneShot() {
        val s = CaptureState(JobKind.PASSPORT_PHOTO).afterShot()
        assertTrue(s.isComplete)
    }

    @Test fun sidesFitDesktopField() {
        JobKind.entries.flatMap { it.plan }.forEach { assertTrue(it.side.length <= 10) }
    }

    private fun scene(seed: Int, bright: Int = 120): IntArray = IntArray(16 * 12) { i -> (bright + ((i * 37 + seed * 11) % 60) - 30).coerceIn(0, 255) }

    @Test fun autoShutterFiresOnceWhenSteady() {
        val a = AutoShutter()
        val card = scene(1)
        var t = 0L
        var fired = 0
        repeat(40) { if (a.feed(card, t)) fired++; t += 50 }
        assertEquals(1, fired)
        // still the same card: no second shot
        repeat(40) { if (a.feed(card, t)) fired++; t += 50 }
        assertEquals(1, fired)
        // flip the card (big change), hold still again: fires once more
        val back = scene(7, 90)
        repeat(40) { if (a.feed(back, t)) fired++; t += 50 }
        assertEquals(2, fired)
    }

    @Test fun autoShutterWaitsWhileMoving() {
        val a = AutoShutter()
        var t = 0L
        var fired = false
        repeat(60) { i -> if (a.feed(scene(i), t)) fired = true; t += 50 }
        assertFalse(fired)
    }

    @Test fun autoShutterIgnoresDarkOrEmptyView() {
        val a = AutoShutter()
        val dark = IntArray(192) { 10 }
        val blank = IntArray(192) { 200 }
        var t = 0L
        var fired = false
        repeat(40) { if (a.feed(dark, t)) fired = true; t += 50 }
        a.reset()
        repeat(40) { if (a.feed(blank, t)) fired = true; t += 50 }
        assertFalse(fired)
    }

    @Test fun manualShotDisarms() {
        val a = AutoShutter()
        val card = scene(3)
        a.onShot()
        var t = 0L
        var fired = false
        repeat(40) { if (a.feed(card, t)) fired = true; t += 50 }
        assertFalse(fired)
    }

    @Test fun lumaGridAveragesWithStride() {
        val w = 64; val h = 48; val stride = 80
        val plane = ByteArray(stride * h) { i -> if ((i % stride) < w / 2) 50 else 200.toByte() }
        val g = LumaGrid.downsample(plane, w, h, stride, cols = 4, rows = 3)
        assertEquals(listOf(50, 50, 200, 200), g.take(4).toList())
    }

    @Test fun frameFitsInsideView() {
        val b = FrameGeometry.fit(1080f, 1920f, 85.6 / 54.0)
        assertTrue(b.left >= 0 && b.top >= 0 && b.left + b.width <= 1080f && b.top + b.height <= 1920f)
        assertEquals(85.6 / 54.0, (b.width / b.height).toDouble(), 0.01)
        val a4 = FrameGeometry.fit(1080f, 1500f, 210.0 / 297.0)
        assertTrue(a4.height <= 1500f * 0.62f + 0.5f)
    }
}
