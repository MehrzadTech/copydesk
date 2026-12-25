package pk.mehrzad.copydesk.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import pk.mehrzad.copydesk.core.pairing.PairingCode
import pk.mehrzad.copydesk.core.pairing.ParseResult

class PairingCodeTest {
    private fun ok(s: String) = (PairingCode.parse(s) as ParseResult.Ok).code

    @Test fun parsesDesktopQr() {
        val c = ok("http://192.168.1.20:8765/p/AbC-12_xyzQWERTY")
        assertEquals("192.168.1.20", c.host)
        assertEquals(8765, c.port)
        assertEquals("AbC-12_xyzQWERTY", c.key)
        assertEquals("http://192.168.1.20:8765/s/AbC-12_xyzQWERTY", c.statusUrl)
        assertEquals("http://192.168.1.20:8765/u/AbC-12_xyzQWERTY", c.uploadUrl)
    }

    @Test fun acceptsTypedAddressWithoutScheme() {
        assertEquals("10.0.0.5", ok("  10.0.0.5:8765/p/abcdefgh12345678/  ").host)
    }

    @Test fun acceptsHotspotAndTetherRanges() {
        assertTrue(PairingCode.isLanAddress("192.168.43.1"))
        assertTrue(PairingCode.isLanAddress("192.168.42.129"))
        assertTrue(PairingCode.isLanAddress("172.20.10.2"))
        assertTrue(PairingCode.isLanAddress("169.254.10.1"))
    }

    @Test fun rejectsInternetAndHostnames() {
        assertTrue(PairingCode.parse("http://8.8.8.8:8765/p/abcdefgh12345678") is ParseResult.Invalid)
        assertTrue(PairingCode.parse("http://example.com:8765/p/abcdefgh12345678") is ParseResult.Invalid)
        assertTrue(PairingCode.parse("https://192.168.1.2:8765/p/abcdefgh12345678") is ParseResult.Invalid)
        assertFalse(PairingCode.isLanAddress("172.32.0.1"))
        assertFalse(PairingCode.isLanAddress("192.168.1.300"))
        assertFalse(PairingCode.isLanAddress("127.0.0.1"))
    }

    @Test fun rejectsWrongPathOrKey() {
        assertTrue(PairingCode.parse("http://192.168.1.2:8765/u/abcdefgh12345678") is ParseResult.Invalid)
        assertTrue(PairingCode.parse("http://192.168.1.2:8765/p/short") is ParseResult.Invalid)
        assertTrue(PairingCode.parse("http://192.168.1.2:8765/p/bad key!") is ParseResult.Invalid)
        assertTrue(PairingCode.parse("") is ParseResult.Invalid)
        assertTrue(PairingCode.parse("WIFI:S:shop;T:WPA;P:secret;;") is ParseResult.Invalid)
    }
}
