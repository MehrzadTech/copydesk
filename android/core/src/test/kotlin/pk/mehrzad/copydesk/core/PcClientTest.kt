package pk.mehrzad.copydesk.core

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import pk.mehrzad.copydesk.core.link.LinkStatus
import pk.mehrzad.copydesk.core.link.PcClient
import pk.mehrzad.copydesk.core.link.SendOutcome
import pk.mehrzad.copydesk.core.pairing.PairingCode
import java.io.File

class PcClientTest {
    private lateinit var server: MockWebServer
    private val client = PcClient(PcClient.baseHttp())
    private lateinit var code: PairingCode

    @Before fun setUp() {
        server = MockWebServer()
        server.start()
        code = PairingCode(server.hostName, server.port, "abcdefgh12345678")
    }

    @After fun tearDown() = server.shutdown()

    private fun photo(): File = File.createTempFile("cap", ".jpg").apply { writeBytes(byteArrayOf(-1, -40, -1, -32, 1, 2, 3)) }

    @Test fun statusOnline() {
        server.enqueue(MockResponse().setBody("{\"prompt\": \"back\"}"))
        assertEquals(LinkStatus.Online("back"), client.status(code))
        assertEquals("/s/abcdefgh12345678", server.takeRequest().path)
    }

    @Test fun statusExpired() {
        server.enqueue(MockResponse().setResponseCode(403).setBody("This pairing code has expired."))
        assertTrue(client.status(code) is LinkStatus.Expired)
    }

    @Test fun uploadSendsFieldsInOrder() {
        server.enqueue(MockResponse().setBody("{\"ok\": true, \"count\": 1}"))
        val out = client.upload(code, photo(), "front", "CopyDesk app · Test phone")
        assertEquals(SendOutcome.Sent(1), out)
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertEquals("/u/abcdefgh12345678", req.path)
        val body = req.body.readUtf8()
        val iSide = body.indexOf("name=\"side\"")
        val iDevice = body.indexOf("name=\"device\"")
        val iFile = body.indexOf("name=\"file\"")
        assertTrue(iSide in 0 until iDevice && iDevice < iFile)
        assertTrue(body.contains("filename=\"copydesk-front-"))
        assertTrue(body.contains("Content-Type: image/jpeg"))
    }

    @Test fun idBatchTagGoesBeforeTheFile() {
        server.enqueue(MockResponse().setBody("{\"ok\": true, \"count\": 1}"))
        client.upload(code, photo(), "back", "Phone", "b1x2:3:5")
        val body = server.takeRequest().body.readUtf8()
        val iBatch = body.indexOf("name=\"batch\"")
        assertTrue(iBatch > 0 && iBatch < body.indexOf("name=\"file\""))
        assertTrue(body.contains("b1x2:3:5"))
    }

    @Test fun uploadErrors() {
        server.enqueue(MockResponse().setResponseCode(415).setBody("{\"ok\": false, \"error\": \"Set the phone camera to JPG and try again.\"}"))
        assertEquals(SendOutcome.Failed("Set the phone camera to JPG and try again."), client.upload(code, photo(), "back", "x"))
        server.enqueue(MockResponse().setResponseCode(403))
        assertTrue(client.upload(code, photo(), "back", "x") is SendOutcome.Expired)
        server.enqueue(MockResponse().setResponseCode(413))
        assertTrue(client.upload(code, photo(), "back", "x") is SendOutcome.Failed)
    }

    @Test fun unreachable() {
        server.shutdown()
        assertTrue(client.status(code) is LinkStatus.Unreachable)
        assertTrue(client.upload(code, photo(), "front", "x") is SendOutcome.Failed)
    }

    @Test fun missingFile() {
        assertTrue(client.upload(code, File("/nonexistent/x.jpg"), "front", "x") is SendOutcome.Failed)
    }
}
