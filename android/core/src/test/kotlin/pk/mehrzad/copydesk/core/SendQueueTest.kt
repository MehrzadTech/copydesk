package pk.mehrzad.copydesk.core

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import pk.mehrzad.copydesk.core.link.SendOutcome
import pk.mehrzad.copydesk.core.queue.SendQueue
import pk.mehrzad.copydesk.core.queue.SendState
import java.io.File

class SendQueueTest {
    private fun tmp() = File.createTempFile("cap", ".jpg").apply { writeText("x") }

    private fun waitUntil(cond: () -> Boolean) = runBlocking {
        withTimeout(5_000) { while (!cond()) delay(10) }
    }

    @Test fun deletesFileOnceSent() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val q = SendQueue(scope, send = { SendOutcome.Sent(1) })
        val f = tmp()
        val item = q.add(f, "front", "ID card · Front")
        waitUntil { q.items.value.single { it.id == item.id }.state == SendState.SENT }
        assertFalse(f.exists())
        scope.cancel()
    }

    @Test fun failedKeepsFileThenRetry() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        var fail = true
        val q = SendQueue(scope, send = { if (fail) SendOutcome.Failed("Can't reach the PC.") else SendOutcome.Sent(1) })
        val f = tmp()
        val item = q.add(f, "back", "ID card · Back")
        waitUntil { q.items.value.single().state == SendState.FAILED }
        assertTrue(f.exists())
        assertEquals("Can't reach the PC.", q.items.value.single().error)
        fail = false
        q.retry(item.id)
        waitUntil { q.items.value.single().state == SendState.SENT }
        assertFalse(f.exists())
        scope.cancel()
    }

    @Test fun sendsInOrderOneAtATime() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val order = mutableListOf<String>()
        var inFlight = 0
        var maxInFlight = 0
        val q = SendQueue(scope, send = {
            synchronized(order) { inFlight++; maxInFlight = maxOf(maxInFlight, inFlight) }
            delay(20)
            synchronized(order) { order += it.side; inFlight-- }
            SendOutcome.Sent(1)
        })
        q.add(tmp(), "front", "a"); q.add(tmp(), "back", "b"); q.add(tmp(), "page", "c")
        waitUntil { q.items.value.all { it.state == SendState.SENT } }
        assertEquals(listOf("front", "back", "page"), order)
        assertEquals(1, maxInFlight)
        scope.cancel()
    }

    @Test fun expiredHoldsEveryWaitingPhoto() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val q = SendQueue(scope, send = { delay(30); SendOutcome.Expired("Scan the new QR code.") })
        q.add(tmp(), "front", "a"); q.add(tmp(), "back", "b")
        waitUntil { q.items.value.all { it.state == SendState.FAILED } }
        scope.cancel()
    }

    @Test fun discardUnsentDeletesFiles() {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val q = SendQueue(scope, send = { SendOutcome.Failed("no") })
        val f1 = tmp(); val f2 = tmp()
        q.add(f1, "front", "a"); q.add(f2, "back", "b")
        waitUntil { q.items.value.all { it.state == SendState.FAILED } }
        q.discardUnsent()
        assertTrue(q.items.value.isEmpty())
        assertFalse(f1.exists() || f2.exists())
        scope.cancel()
    }
}
