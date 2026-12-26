package pk.mehrzad.copydesk.core

import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import pk.mehrzad.copydesk.core.link.PcClient
import pk.mehrzad.copydesk.core.owner.CloudApi
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.core.owner.CloudPackage
import pk.mehrzad.copydesk.core.owner.IssuedKey
import pk.mehrzad.copydesk.core.owner.Plan
import pk.mehrzad.copydesk.core.owner.ShopKey
import pk.mehrzad.copydesk.core.owner.SnapshotParser
import pk.mehrzad.copydesk.core.pairing.PairingCode
import java.time.LocalDate
import java.time.ZoneId

/** Email sign-in, prices per PC, keys on the owner's phone, and activating the PC from the phone. */
class ReleaseTest {
    private lateinit var server: MockWebServer
    private val api get() = CloudApi(server.url("/").toString())

    @Before fun start() { server = MockWebServer().apply { start() } }
    @After fun stop() { server.shutdown() }

    @Test fun emailSignInRegisterAndForgot() {
        server.enqueue(MockResponse().setBody("""{"token":"cds_a","account":{"email":"a@b.pk","name":"A","is_admin":false,"email_verified":false},"shops":[]}"""))
        val s = api.register("a@b.pk", "password1", "A", "Phone")
        assertEquals("cds_a", s.token)
        assertFalse(s.emailVerified)
        assertTrue(server.takeRequest().body.readUtf8().contains("\"password\":\"password1\""))
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":{"code":"wrong_password","message":"Wrong email or password."}}"""))
        try {
            api.signInWithPassword("a@b.pk", "nope", "Phone")
            throw AssertionError("should fail")
        } catch (e: CloudException) {
            assertEquals("Wrong email or password.", e.message)
            assertFalse("a wrong password is not a lost session", e.signedOut)
        }
        server.enqueue(MockResponse().setBody("""{"ok":true,"message":"If an account uses this email, a reset link is on its way."}"""))
        assertTrue(api.forgotPassword("a@b.pk").startsWith("If an account"))
        server.takeRequest() // login
        assertEquals("/v1/auth/forgot", server.takeRequest().path)
    }

    @Test fun pricePerPc() {
        val k = CloudPackage("basic", "Basic", 3000, 8500, 30000, 1000, 2800, 10000)
        assertEquals(3000, k.price("month", 1))
        assertEquals(5000, k.price("month", 3))
        assertEquals(8500 + 2800, k.price("quarter", 2))
        assertEquals(30000 + 4 * 10000, k.price("year", 5))
        assertEquals(0, CloudPackage("x", "X", 100, 0, 0, 0, 0, 0).price("month", 2))
    }

    @Test fun keysAndExpiryInTheOwnerSnapshot() {
        val json = """{"shop":{"id":"S-1","name":"Ali","city":"Sukkur","plan":"counter","ledger_sync":false},"day":"2027-01-10",
          "has_data":true,"totals":{"jobs":0},"tokens":[],"ledger":[],"devices":[],
          "licence":{"plan":"counter","valid_until":"2027-01-13","grace_days":3,"status":"active","pcs":3,"days_left":3,"warn_days":5},
          "keys":[{"licence_id":"lic_1","plan":"counter","valid_until":"2027-01-13","state":"valid","days_left":3,"grace_days":3,"pcs":3,"pcs_used":2,"activation_key":"AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"}]}"""
        val s = SnapshotParser.parse(json, LocalDate.parse("2027-01-10"), ZoneId.of("Asia/Karachi"))
        assertEquals(3, s.licence.pcs)
        assertEquals(1, s.keys.size)
        assertEquals("AAAAA-BBBBB-CCCCC-DDDDD-EEEEE", s.keys[0].activationKey)
        assertEquals("Expiring in 3 day(s), on 2027-01-13.", s.keys[0].expiryLine(5))
        assertTrue(s.alerts.any { it.title == "Expiring in 3 day(s)" })
        val grace = ShopKey("l", Plan.COUNTER, LocalDate.parse("2027-01-13"), "grace", -1, 3, 1, 1, null)
        assertTrue(grace.expiryLine(5)!!.contains("Works 2 more day(s)"))
        assertNull(ShopKey("l", Plan.COUNTER, LocalDate.parse("2027-03-01"), "valid", 50, 3, 1, 1, "K").expiryLine(5))
    }

    @Test fun issuedKeyGoesToWhatsApp() {
        val k = IssuedKey("AAAAA-BBBBB-CCCCC-DDDDD-EEEEE", "Ali Photostate", "923001234567", "2027-12-26", 2)
        val url = k.whatsAppUrl()!!
        assertTrue(url.startsWith("https://wa.me/923001234567?text=Assalam%20o%20Alaikum"))
        assertTrue(url.contains("AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"))
        assertNull(k.copy(shopPhone = "").whatsAppUrl())
    }

    @Test fun phoneSendsActivationKeyToThePc() {
        val code = PairingCode(server.hostName, server.port, "tok123", "pc1", "COUNTER", "Ali")
        val pc = PcClient(OkHttpClient())
        server.enqueue(MockResponse().setBody("""{"ok":true,"message":"Activated online: Counter."}"""))
        assertEquals(true to "Activated online: Counter.", pc.sendActivationKey(code, "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"))
        val req = server.takeRequest()
        assertEquals("/a/tok123", req.path)
        server.enqueue(MockResponse().setResponseCode(404))
        assertFalse(pc.sendActivationKey(code, "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE").first)
    }
}
