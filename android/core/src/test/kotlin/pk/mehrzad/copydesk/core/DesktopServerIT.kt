package pk.mehrzad.copydesk.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import pk.mehrzad.copydesk.core.link.LinkStatus
import pk.mehrzad.copydesk.core.link.PcClient
import pk.mehrzad.copydesk.core.link.SendOutcome
import pk.mehrzad.copydesk.core.pairing.PairingCode
import java.awt.image.BufferedImage
import java.io.File
import java.net.URI
import javax.imageio.ImageIO

/**
 * Talks to a real CopyDesk desktop phone server. Skipped unless COPYDESK_IT_PC is set to the
 * pairing URL the PC shows, e.g. COPYDESK_IT_PC=http://127.0.0.1:8765/p/<key>
 * (127.0.0.1 is allowed here only; the app itself accepts shop-LAN addresses).
 */
class DesktopServerIT {
    private val url: String? = System.getenv("COPYDESK_IT_PC")

    private fun code(): PairingCode {
        val u = URI(url!!)
        return PairingCode(u.host, u.port, u.path.trim('/').split('/')[1])
    }

    private fun jpeg(): File {
        val img = BufferedImage(856, 540, BufferedImage.TYPE_INT_RGB)
        val g = img.createGraphics()
        g.color = java.awt.Color(0xF0, 0xE4, 0xC8)
        g.fillRect(0, 0, 856, 540)
        g.color = java.awt.Color.DARK_GRAY
        g.drawString("SAMPLE SCHOOL CARD", 40, 60)
        g.dispose()
        return File.createTempFile("copydesk-it", ".jpg").also { ImageIO.write(img, "jpg", it) }
    }

    @Test fun statusUploadAndExpiry() {
        assumeTrue("set COPYDESK_IT_PC to run", url != null)
        val client = PcClient(PcClient.baseHttp())
        val c = code()
        assertEquals(LinkStatus.Online("front"), client.status(c))
        for (side in listOf("front", "back", "page", "photo")) {
            val out = client.upload(c, jpeg(), side, "CopyDesk app · IT")
            assertEquals("upload $side", SendOutcome.Sent(1), out)
        }
        val wrong = c.copy(key = "expiredKey123456")
        assertTrue(client.status(wrong) is LinkStatus.Expired)
        assertTrue(client.upload(wrong, jpeg(), "front", "x") is SendOutcome.Expired)
    }

    /** v0.3 desktop: the QR key, then the 6-digit code (COPYDESK_IT_CODE), each give a lasting token. */
    @Test fun pairingGivesToken() {
        assumeTrue("set COPYDESK_IT_PC to run", url != null)
        val client = PcClient(PcClient.baseHttp())
        val c = code()
        val r = client.pair(c.host, c.port, c.key, null, "CopyDesk app · IT")
        assertTrue("pair: $r", r is pk.mehrzad.copydesk.core.link.PairResult.Paired)
        val tok = (r as pk.mehrzad.copydesk.core.link.PairResult.Paired).code
        assertTrue(tok.key != c.key && tok.pcId.isNotBlank())
        assertEquals(LinkStatus.Online("front"), client.status(tok))
        assertEquals(SendOutcome.Sent(1), client.upload(tok, jpeg(), "front", "CopyDesk app · IT"))
        val digits = System.getenv("COPYDESK_IT_CODE")
        if (digits != null) {
            val r2 = client.pair(c.host, c.port, null, digits, "Second phone")
            assertTrue("code: $r2", r2 is pk.mehrzad.copydesk.core.link.PairResult.Paired)
        }
        val found = pk.mehrzad.copydesk.core.link.PcDiscovery(1200)
            .discover(listOf(java.net.InetAddress.getByName("127.0.0.1")), allowLoopback = true)
        assertTrue("discovery: $found", found.any { it.pcId == tok.pcId })
    }
}
