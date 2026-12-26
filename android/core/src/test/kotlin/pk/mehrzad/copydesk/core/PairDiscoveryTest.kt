package pk.mehrzad.copydesk.core

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import pk.mehrzad.copydesk.core.link.PairResult
import pk.mehrzad.copydesk.core.link.PcClient
import pk.mehrzad.copydesk.core.link.PcDiscovery
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import kotlin.concurrent.thread

class PairDiscoveryTest {
    private val client = PcClient(PcClient.baseHttp())

    @Test fun pairWithCodeGivesToken() {
        MockWebServer().use { s ->
            s.start()
            s.enqueue(MockResponse().setBody("""{"ok": true, "token": "tok_ABCDEFGHIJKLMNOPQRSTUVWXYZ12", "app": "copydesk",
                "pc_id": "a1b2c3", "name": "COUNTER-PC", "shop": "Ali Photostate", "port": ${s.port}}"""))
            val r = client.pair("127.0.0.1", s.port, null, "123 456", "Redmi")
            assertTrue(r is PairResult.Paired)
            val c = (r as PairResult.Paired).code
            assertEquals("tok_ABCDEFGHIJKLMNOPQRSTUVWXYZ12", c.key)
            assertEquals("a1b2c3", c.pcId)
            assertEquals("COUNTER-PC (127.0.0.1)", c.display)
            val req = s.takeRequest()
            assertEquals("/pair", req.path)
            assertTrue(req.body.readUtf8().contains("\"code\":\"123456\""))
        }
    }

    @Test fun pairRefusedAndOldDesktop() {
        MockWebServer().use { s ->
            s.start()
            s.enqueue(MockResponse().setResponseCode(403).setBody("""{"ok": false, "error": "Wrong code. Check the 6 digits on the PC screen."}"""))
            s.enqueue(MockResponse().setResponseCode(404))
            val r = client.pair("127.0.0.1", s.port, null, "000000", "Redmi")
            assertEquals(PairResult.Refused("Wrong code. Check the 6 digits on the PC screen."), r)
            assertEquals(PairResult.NotSupported, client.pair("127.0.0.1", s.port, "abcdefgh12345678", null, "Redmi"))
        }
    }

    @Test fun pairRefusesInternetAddress() {
        assertTrue(client.pair("8.8.8.8", 8765, "abcdefgh12345678", null, "x") is PairResult.Refused)
    }

    @Test fun parseReplyKeepsShopNetworkOnly() {
        val json = """{"app": "copydesk", "pc_id": "p1", "name": "PC", "shop": "Shop", "port": 8765}"""
        assertEquals("192.168.1.9", PcDiscovery.parseReply(json, "192.168.1.9")?.host)
        assertNull(PcDiscovery.parseReply(json, "41.0.0.1"))
        assertNull(PcDiscovery.parseReply("""{"app": "other"}""", "192.168.1.9"))
        assertNull(PcDiscovery.parseReply("not json", "192.168.1.9"))
    }

    @Test fun discoversALocalResponder() {
        val sock = DatagramSocket(0, InetAddress.getByName("127.0.0.1"))
        val t = thread {
            val buf = ByteArray(256)
            val p = DatagramPacket(buf, buf.size)
            sock.soTimeout = 3000
            runCatching {
                sock.receive(p)
                if (String(p.data, 0, p.length).startsWith(PcDiscovery.ASK)) {
                    val reply = """{"app": "copydesk", "pc_id": "pc42", "name": "COUNTER-PC", "shop": "Ali", "port": 8765}""".toByteArray()
                    sock.send(DatagramPacket(reply, reply.size, p.address, p.port))
                }
            }
        }
        val found = PcDiscovery(timeoutMs = 1200, port = sock.localPort)
            .discover(listOf(InetAddress.getByName("127.0.0.1")), allowLoopback = true)
        t.join()
        sock.close()
        assertEquals(1, found.size)
        assertEquals("pc42", found[0].pcId)
        assertEquals("COUNTER-PC", found[0].name)
    }

    @Test fun documentKeepsItsNameAndType() {
        MockWebServer().use { s ->
            s.start()
            s.enqueue(MockResponse().setBody("""{"ok": true, "count": 1}"""))
            val dir = kotlin.io.path.createTempDirectory().toFile()
            val f = java.io.File(dir, "1735200000000__Admission form.pdf").apply { writeBytes("%PDF-1.4".toByteArray()) }
            val code = pk.mehrzad.copydesk.core.pairing.PairingCode("127.0.0.1", s.port, "tokenABCDEFGH1234")
            assertEquals(pk.mehrzad.copydesk.core.link.SendOutcome.Sent(1), client.upload(code, f, PcClient.SIDE_FILE, "Owner phone"))
            val body = s.takeRequest().body.readUtf8()
            assertTrue(body.contains("filename=\"Admission form.pdf\""))
            assertTrue(body.contains("Content-Type: application/pdf"))
            assertTrue(body.contains("name=\"side\"") && body.contains("\r\nfile\r\n"))
        }
    }
}
