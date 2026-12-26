package pk.mehrzad.copydesk.core

import com.google.gson.JsonParser
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import pk.mehrzad.copydesk.core.owner.CloudApi
import pk.mehrzad.copydesk.core.owner.CloudException
import pk.mehrzad.copydesk.core.owner.CollectQueue
import pk.mehrzad.copydesk.core.owner.CollectQueueStore
import pk.mehrzad.copydesk.core.owner.CounterRepository
import pk.mehrzad.copydesk.core.owner.PaperType
import pk.mehrzad.copydesk.core.owner.SnapshotCache
import java.time.LocalDate

/** Counter mode against a fake of the cloud (answers shaped like backend/src/worker.js). */
class CounterTest {
    private lateinit var server: MockWebServer
    private val today = LocalDate.of(2026, 12, 26)
    private val snapshot = """
        {"shop":{"id":"JAC-0001","name":"Al-Noor Photostate"},"day":"2026-12-26","synced_at":"2026-12-26T07:00:00Z",
         "tokens":[{"token_no":1,"time":"09:05","services":"ID card copy ×4","total":40,"paid":40,"status":"delivered","pc":"aaa","pc_name":"Al-Noor Main PC","staff":"Asif"},
                   {"token_no":1,"time":"09:20","services":"Colour print ×3","total":150,"paid":0,"status":"ready","pc":"bbb","pc_name":"Al-Noor PC-2"},
                   {"token_no":2,"time":"09:40","services":"B&W copy ×35","total":175,"paid":0,"status":"ready","pc":"aaa","pc_name":"Al-Noor Main PC"},
                   {"token_no":3,"time":"09:50","services":"CV","total":200,"paid":0,"status":"cancelled","pc":"aaa","pc_name":"Al-Noor Main PC"}],
         "per_pc":[{"pc":"aaa","name":"Al-Noor Main PC","jobs":3,"billed":215,"cash_in":40,"digital_in":0,"new_udhaar":0,"pages":39,"stock_low":["A4 paper"]},
                   {"pc":"bbb","name":"Al-Noor PC-2","jobs":1,"billed":150,"cash_in":0,"digital_in":0,"new_udhaar":0,"pages":3,"stock_low":[]}],
         "collections":[{"id":5,"pc":"aaa","pc_name":"Al-Noor Main PC","day":"2026-12-26","token_no":2,"method":"cash","amount":100,"state":"sent","result":""}]}
    """.trimIndent()

    private val cache = object : SnapshotCache {
        val m = HashMap<String, String>()
        override fun read(shopId: String) = m[shopId]
        override fun write(shopId: String, json: String) { m[shopId] = json }
    }
    private val qs = object : CollectQueueStore { var v: String? = null; override fun read() = v; override fun write(json: String) { v = json } }
    private var n = 0
    private lateinit var repo: CounterRepository

    @Before fun setUp() {
        server = MockWebServer(); server.start()
        repo = CounterRepository(CloudApi(server.url("/").toString()), { "tok" }, { "JAC-0001" }, cache, CollectQueue(qs), { "q" + (++n) + "abcd" })
    }

    @After fun tearDown() = server.shutdown()

    @Test fun feedIsLatestFirstWithPcNamesAndWhatIsStillDue() {
        server.enqueue(MockResponse().setBody(snapshot))
        val v = repo.load(today)
        assertEquals(listOf("09:50", "09:40", "09:20", "09:05"), v.jobs.map { it.time.toString() })
        val pc2 = v.jobs.first { it.pc == "bbb" }
        assertEquals("Al-Noor PC-2", pc2.pcName)
        assertEquals(150, v.stillDue(pc2))
        val t2 = v.jobs.first { it.pc == "aaa" && it.tokenNo == 2 }
        assertEquals(75, v.stillDue(t2))          // Rs 100 sent to the PC, not recorded yet
        assertFalse(v.jobs.first { it.tokenNo == 3 }.owed)  // cancelled
        assertEquals(225, v.totalDue)             // 150 + 175 - 100
        assertEquals(listOf("A4 paper"), v.pcs.first().stockLow)
        assertEquals("/v1/owner/shops/JAC-0001/snapshot?day=2026-12-26", server.takeRequest().path)
    }

    @Test fun paymentGoesToTheCloudOrWaitsOnThePhone() {
        server.enqueue(MockResponse().setBody(snapshot))
        val job = repo.load(today).jobs.first { it.pc == "bbb" }
        server.takeRequest()
        server.enqueue(MockResponse().setBody("""{"ok":true,"id":6}"""))
        assertTrue(repo.collect(job, today, "easypaisa", 150))
        val body = JsonParser.parseString(server.takeRequest().body.readUtf8()).asJsonObject
        assertEquals("bbb", body["pc"].asString); assertEquals(1, body["token_no"].asInt); assertEquals("easypaisa", body["method"].asString)
        try { repo.collect(job, today, "udhaar", 150); fail() } catch (e: IllegalArgumentException) { }

        // No internet: the payment waits on the phone and shows as queued in the feed.
        val off = CounterRepository(CloudApi("http://127.0.0.1:1/"), { "tok" }, { "JAC-0001" }, cache, CollectQueue(qs), { "q" + (++n) + "abcd" })
        assertFalse(off.collect(job, today, "cash", 150))
        assertEquals(1, off.pendingCount())
        val v = off.load(today)
        assertTrue(v.offline)
        assertEquals(0, v.stillDue(v.jobs.first { it.pc == "bbb" }))
        // Back online: the queued payment goes first, then the feed.
        server.enqueue(MockResponse().setBody("""{"ok":true,"id":7}"""))
        server.enqueue(MockResponse().setBody(snapshot))
        repo.load(today)
        assertEquals("/v1/owner/shops/JAC-0001/collect", server.takeRequest().path)
        assertEquals(0, repo.pendingCount())
    }

    @Test fun ratesComeFromAndGoToTheSharedSetup() {
        server.enqueue(MockResponse().setBody("""{"rev":4,"items":[
            {"key":"rate_list","rev":3,"by":"Al-Noor Main PC","value":[{"code":"bw_copy","en":"B&W copy","ur":"","unit":"page","price":5,"bulk_price":4,"bulk_from":100,"active":1},
              {"code":"bw_copy.premium","en":"B&W copy (premium)","unit":"page","price":10,"active":1}]},
            {"key":"paper_types","rev":4,"value":[{"code":"","name":"Normal"},{"code":"premium","name":"Premium 80 gsm"}]}]}"""))
        val r = repo.rates()
        assertEquals(2, r.rates.size); assertEquals("premium", r.rates[1].paper); assertEquals(3, r.ratesRev); assertEquals(4, r.papersRev)
        server.takeRequest()
        server.enqueue(MockResponse().setBody("""{"results":[{"key":"rate_list","applied":true,"rev":5},{"key":"paper_types","applied":true,"rev":6}],"rev":6,"items":[]}"""))
        repo.saveRates(r, r.rates.map { if (it.code == "bw_copy") it.copy(price = 6.0) else it }, r.papers + PaperType("glossy", "Glossy"))
        val sent = JsonParser.parseString(server.takeRequest().body.readUtf8()).asJsonObject["changes"].asJsonArray
        assertEquals(3, sent[0].asJsonObject["base_rev"].asInt)
        assertEquals(6.0, sent[0].asJsonObject["value"].asJsonArray[0].asJsonObject["price"].asDouble, 0.0)
        assertEquals(3, sent[1].asJsonObject["value"].asJsonArray.size())
        server.enqueue(MockResponse().setBody("""{"results":[{"key":"rate_list","applied":false,"rev":null}],"rev":7,"items":[]}"""))
        try { repo.saveRates(r, r.rates); fail() } catch (e: CloudException) { assertEquals("changed", e.code) }
    }
}
