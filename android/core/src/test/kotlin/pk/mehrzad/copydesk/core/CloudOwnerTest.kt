package pk.mehrzad.copydesk.core

import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import pk.mehrzad.copydesk.core.owner.CloudApi
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.core.owner.CloudOwnerRepository
import pk.mehrzad.copydesk.core.owner.DeviceKind
import pk.mehrzad.copydesk.core.owner.JobStatus
import pk.mehrzad.copydesk.core.owner.LicenceState
import pk.mehrzad.copydesk.core.owner.Plan
import pk.mehrzad.copydesk.core.owner.SnapshotCache
import pk.mehrzad.copydesk.core.owner.SnapshotParser
import java.time.LocalDate
import java.time.ZoneId

/** Owner mode against a fake of the CopyDesk cloud (answers copied from backend/src/worker.js). */
class CloudOwnerTest {
    private lateinit var server: MockWebServer
    private val today = LocalDate.of(2026, 12, 25)
    private val karachi = ZoneId.of("Asia/Karachi")

    private val snapshot = """
        {"shop":{"id":"JAC-0001","name":"Talani Photostate","city":"Jacobabad","plan":"counter","ledger_sync":true},
         "day":"2026-12-25","has_data":true,
         "totals":{"jobs":6,"delivered":3,"billed":1540,"opening":2000,"cash_in":850,"cash_out":150,"digital_in":500,
                   "new_udhaar":300,"udhaar_received":0,"udhaar_total":9640,"closed":false,"counted":null},
         "tokens":[{"token_no":1,"time":"09:05","services":"ID card copy ×4","total":180,"paid":180,"status":"delivered"},
                   {"token_no":2,"time":"09:40","services":"B&W photocopy A4 ×35","total":350,"paid":0,"status":"ready"}],
         "ledger":[{"name":"Al-Noor Academy","balance":2350,"updated_on":"2026-12-24"}],
         "licence":{"plan":"counter","valid_until":"2027-01-05","grace_days":15,"status":"active","state":"valid","last_checkin_at":"2026-12-25T07:00:00Z"},
         "devices":[{"id":"dev_1","kind":"desktop","name":"Counter PC","last_seen":"2026-12-25T07:30:00Z"},
                    {"id":"ses_1","kind":"owner","name":"Owner phone","last_seen":"2026-12-25T07:31:00Z"}],
         "synced_at":"2026-12-25T07:30:00Z"}
    """.trimIndent()

    private class MemCache : SnapshotCache {
        val m = mutableMapOf<String, String>()
        override fun read(shopId: String) = m[shopId]
        override fun write(shopId: String, json: String) { m[shopId] = json }
    }

    @Before fun start() { server = MockWebServer().apply { start() } }
    @After fun stop() { runCatching { server.shutdown() } }

    @Test fun signInReturnsSessionAndShops() {
        server.enqueue(MockResponse().setBody("""{"token":"cds_x","account":{"email":"owner@example.com","name":"Rashid"},
            "shops":[{"id":"JAC-0001","name":"Talani Photostate","city":"Jacobabad","plan":"pro","ledger_sync":false,"valid_until":"2027-12-25"}]}"""))
        val s = CloudApi(server.url("/").toString()).signInWithGoogle("google-id-token", "Pixel 8")
        assertEquals("cds_x", s.token)
        assertEquals(Plan.PRO, s.shops.single().plan)
        assertEquals(LocalDate.of(2027, 12, 25), s.shops.single().validUntil)
        val req = server.takeRequest()
        assertEquals("/v1/auth/google", req.path)
        assertTrue(req.body.readUtf8().contains("\"id_token\":\"google-id-token\""))
    }

    @Test fun serverErrorsKeepTheirMessage() {
        server.enqueue(MockResponse().setResponseCode(503).setBody("""{"error":{"code":"google_not_configured","message":"Google sign-in isn't set up on the server yet."}}"""))
        try {
            CloudApi(server.url("/").toString()).signInWithGoogle("t", "p")
            fail()
        } catch (e: CloudException) {
            assertTrue(e.notSetUp)
            assertEquals("Google sign-in isn't set up on the server yet.", e.message)
        }
    }

    @Test fun snapshotMapsToOwnerModels() = runBlocking {
        server.enqueue(MockResponse().setBody(snapshot))
        val cache = MemCache()
        val repo = CloudOwnerRepository(CloudApi(server.url("/").toString()), { "cds_x" }, { "JAC-0001" }, cache, { karachi })
        val s = repo.load(today)
        assertFalse(repo.isSample)
        assertEquals("Talani Photostate", s.shop.name)
        assertEquals(850L, s.totals.cashIn)
        assertEquals(2700L, s.totals.expectedCash)
        assertEquals(9640L, s.totals.udhaarTotal)
        assertEquals(2, s.jobs.size)
        assertEquals(JobStatus.READY, s.jobs[1].status)
        assertEquals(350L, s.jobs[1].due)
        assertEquals("Al-Noor Academy", s.udhaar.single().displayName)
        assertEquals(LicenceState.VALID, s.licence.state(today))
        assertEquals(5, s.licence.warnDays)
        assertEquals(DeviceKind.DESKTOP, s.licence.devices[0].kind)
        assertEquals(12, s.licence.devices[0].lastSeen!!.hour) // 07:30 UTC is 12:30 in Karachi
        assertEquals(12, s.syncedAt!!.hour)
        assertFalse(s.offline)
        val req = server.takeRequest()
        assertEquals("/v1/owner/shops/JAC-0001/snapshot?day=2026-12-25", req.path)
        assertEquals("Bearer cds_x", req.getHeader("Authorization"))
        assertTrue(cache.m.containsKey("JAC-0001"))
    }

    @Test fun missedBillingShowsOnlyWhenThePcCountsItsPrints() = runBlocking {
        fun load(json: String) = SnapshotParser.parse(json, today, karachi)
        val none = load(snapshot)
        assertNull(none.totals.missedPages)
        val s = load(snapshot.replace("\"counted\":null", "\"counted\":null,\"printed\":130,\"printed_billed\":115"))
        assertEquals(15, s.totals.missedPages)
        assertTrue(s.alerts.any { it.title == "Missed billing" })
        val few = load(snapshot.replace("\"counted\":null", "\"counted\":null,\"printed\":118,\"printed_billed\":115"))
        assertEquals(3, few.totals.missedPages)
        assertFalse(few.alerts.any { it.title == "Missed billing" })
        assertEquals(0, load(snapshot.replace("\"counted\":null", "\"counted\":null,\"printed\":5,\"printed_billed\":9")).totals.missedPages)
    }

    @Test fun offlineShowsTheLastSavedSnapshot() = runBlocking {
        val cache = MemCache().apply { write("JAC-0001", snapshot) }
        val url = server.url("/").toString()
        server.shutdown()
        val s = CloudOwnerRepository(CloudApi(url), { "cds_x" }, { "JAC-0001" }, cache, { karachi }).load(today)
        assertTrue(s.offline)
        assertEquals(850L, s.totals.cashIn)
    }

    @Test fun signedOutAndStoppedLicence() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":{"code":"signed_out","message":"Your sign-in has ended. Sign in again."}}"""))
        val repo = CloudOwnerRepository(CloudApi(server.url("/").toString()), { "cds_old" }, { "JAC-0001" }, MemCache(), { karachi })
        try {
            repo.load(today); fail()
        } catch (e: CloudException) {
            assertTrue(e.signedOut)
        }
        server.enqueue(MockResponse().setBody(snapshot.replace("\"status\":\"active\"", "\"status\":\"revoked\"")
            .replace("\"ledger_sync\":true", "\"ledger_sync\":false").replace("\"has_data\":true", "\"has_data\":false")))
        val s = repo.load(today)
        assertEquals(LicenceState.STOPPED, s.licence.state(today))
        assertTrue(s.alerts.any { it.title == "Licence stopped" })
        assertFalse(s.ledgerSyncOn)
        assertFalse(s.hasData)
        assertNull(s.totals.counted)
    }
}

class CloudAdminTest {
    @org.junit.Test fun parsesAdminCalls() {
        okhttp3.mockwebserver.MockWebServer().use { s ->
            s.start()
            val api = pk.mehrzad.copydesk.core.owner.CloudApi(s.url("/").toString())
            s.enqueue(okhttp3.mockwebserver.MockResponse().setBody("""{"token":"cds_x","account":{"email":"a@b.c","name":"A","is_admin":true},"shops":[]}"""))
            org.junit.Assert.assertTrue(api.signInWithGoogle("tok", "Phone").isAdmin)
            s.enqueue(okhttp3.mockwebserver.MockResponse().setBody("""{"orders":[{"id":"ord_1","shop_id":"JAC-0001","shop_name":"Talani","city":"Jacobabad","email":"o@x.y","package":"Basic","period":"year","amount":30000,"method":"jazzcash","reference":"JC-1","status":"pending","note":null,"created_at":"2026-12-26T05:00:00Z"}]}"""))
            val o = api.adminOrders("cds_x").single()
            org.junit.Assert.assertEquals("1 year", o.periodLabel)
            org.junit.Assert.assertEquals(30000L, o.amount)
            s.enqueue(okhttp3.mockwebserver.MockResponse().setBody("""{"shops":[{"id":"JAC-0001","name":"Talani","city":"Jacobabad","plan":"counter","owner_email":"o@x.y","owner_linked":1,"licence_id":null,"valid_until":null,"status":null,"activated":0,"last_checkin_at":null}]}"""))
            val sh = api.adminShops("cds_x").single()
            org.junit.Assert.assertNull(sh.licenceId)
            org.junit.Assert.assertFalse(sh.activated)
            s.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(403).setBody("""{"error":{"code":"not_admin","message":"This Google account is not a CopyDesk admin."}}"""))
            try {
                api.adminOverview("cds_x")
                org.junit.Assert.fail()
            } catch (e: pk.mehrzad.copydesk.core.owner.CloudException) {
                org.junit.Assert.assertEquals(403, e.status)
            }
            s.enqueue(okhttp3.mockwebserver.MockResponse().setBody("""{"licence_id":"lic_1","activation_key":"AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"}"""))
            org.junit.Assert.assertEquals("AAAAA-BBBBB-CCCCC-DDDDD-EEEEE", api.issueLicence("cds_x", "JAC-0001", 12).key)
            org.junit.Assert.assertEquals("/v1/admin/licences", s.takeRequest().let { (1..4).fold(it) { _, _ -> s.takeRequest() } }.path)
        }
    }
}
