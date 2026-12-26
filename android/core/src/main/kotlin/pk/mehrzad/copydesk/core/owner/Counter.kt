package pk.mehrzad.copydesk.core.owner

import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.io.IOException
import java.time.LocalDate
import java.time.LocalTime

/*
 * Counter mode: the phone at the shop counter watches every PC's jobs and takes the money.
 *
 *  PCs ──(every minute)──► cloud snapshot ──(every 20 s)──► phone: live feed, per-PC totals
 *  phone ──collect──► cloud command queue ──(PC's next sync)──► that PC records the payment
 *  phone ──rates──► cloud shared setup ──► every PC takes the new rate list
 *
 * With no internet the phone keeps the last feed and queues payments; they go when it's back.
 */

/** One job (token) from any of the shop's PCs. */
data class CounterJob(
    val pc: String,
    val pcName: String,
    val tokenNo: Int,
    val time: LocalTime,
    val services: String,
    val total: Long,
    val paid: Long,
    val status: String,
    val pay: String,
    val customer: String,
    val staff: String,
    val pages: Int,
) {
    val due: Long get() = (total - paid).coerceAtLeast(0)
    val cancelled: Boolean get() = status.equals("cancelled", ignoreCase = true)
    val owed: Boolean get() = !cancelled && due > 0
    val key: String get() = "$pc#$tokenNo"
}

data class PcTotals(val pc: String, val name: String, val jobs: Int, val billed: Long, val cashIn: Long, val digitalIn: Long,
                    val newUdhaar: Long, val pages: Int, val stockLow: List<String>, val updatedAt: String?)

/** A payment the counter sent to a PC: sent = waiting for the PC, recorded, failed; queued = still on this phone. */
data class Collection(val id: String, val pc: String, val pcName: String, val tokenNo: Int, val method: String, val amount: Long,
                      val customer: String, val state: String, val result: String)

data class CounterView(
    val day: LocalDate,
    val shopName: String,
    /** Latest first. */
    val jobs: List<CounterJob>,
    val pcs: List<PcTotals>,
    val collections: List<Collection>,
    val offline: Boolean,
    val syncedAt: String?,
) {
    val totalBilled: Long get() = jobs.filterNot { it.cancelled }.sumOf { it.total }
    val totalDue: Long get() = jobs.filter { it.owed }.sumOf { it.due } - pendingFor(null)
    /** Money the counter already took for a job but the PC hasn't recorded yet. */
    fun pendingFor(job: CounterJob?): Long = collections.filter { (it.state == "sent" || it.state == "queued") &&
        (job == null || (it.pc == job.pc && it.tokenNo == job.tokenNo)) }.sumOf { it.amount }
    fun stillDue(job: CounterJob): Long = (job.due - pendingFor(job)).coerceAtLeast(0)
}

object CounterParser {
    fun parse(json: String, today: LocalDate, offline: Boolean = false, queued: List<PendingCollect> = emptyList()): CounterView {
        val o = JsonParser.parseString(json).asJsonObject
        val day = o.strOrNull("day")?.let { runCatching { LocalDate.parse(it) }.getOrNull() } ?: today
        val jobs = arr(o, "tokens").map { j ->
            CounterJob(
                pc = j.str("pc"), pcName = j.str("pc_name").ifBlank { "PC" }, tokenNo = j.int("token_no"),
                time = j.strOrNull("time")?.let { runCatching { LocalTime.parse(it) }.getOrNull() } ?: LocalTime.MIDNIGHT,
                services = j.str("services").ifBlank { "Token " + j.int("token_no") },
                total = j.long("total"), paid = j.long("paid"), status = j.str("status"), pay = j.str("pay"),
                customer = j.str("customer"), staff = j.str("staff"), pages = j.int("pages"),
            )
        }.sortedWith(compareByDescending<CounterJob> { it.time }.thenByDescending { it.tokenNo })
        val pcs = arr(o, "per_pc").map { p ->
            PcTotals(p.str("pc"), p.str("name"), p.int("jobs"), p.long("billed"), p.long("cash_in"), p.long("digital_in"),
                p.long("new_udhaar"), p.int("pages"), p.arr("stock_low")?.mapNotNull { e -> runCatching { e.asString }.getOrNull() } ?: emptyList(),
                p.strOrNull("updated_at"))
        }
        val names = pcs.associate { it.pc to it.name }
        val cols = queued.filter { it.day == day.toString() }.map {
            Collection(it.id, it.pc, names[it.pc] ?: "PC", it.tokenNo, it.method, it.amount, it.customer, "queued", "")
        } + arr(o, "collections").map { c ->
            Collection(c.str("id"), c.str("pc"), c.str("pc_name"), c.int("token_no"), c.str("method"), c.long("amount"),
                c.str("customer"), c.str("state"), c.str("result"))
        }
        return CounterView(day, o.obj("shop").str("name"), jobs, pcs, cols, offline, o.strOrNull("synced_at"))
    }

    private fun arr(o: JsonObject, k: String): List<JsonObject> = (o.arr(k) ?: JsonArray()).mapNotNull { runCatching { it.asJsonObject }.getOrNull() }
}

/** A payment taken while offline, kept on the phone until it reaches the cloud. */
data class PendingCollect(val id: String, val pc: String, val day: String, val tokenNo: Int, val method: String,
                          val amount: Long, val customer: String) {
    fun toJson(): JsonObject = JsonObject().apply {
        addProperty("id", id); addProperty("pc", pc); addProperty("day", day); addProperty("token_no", tokenNo)
        addProperty("method", method); addProperty("amount", amount); addProperty("customer", customer)
    }

    companion object {
        fun fromJson(o: JsonObject) = PendingCollect(o.str("id"), o.str("pc"), o.str("day"), o.int("token_no"), o.str("method"),
            o.long("amount"), o.str("customer"))
    }
}

/** Where the phone keeps its queue of payments (SharedPreferences in the app, memory in tests). */
interface CollectQueueStore {
    fun read(): String?
    fun write(json: String)
}

class CollectQueue(private val store: CollectQueueStore) {
    @Synchronized fun all(): List<PendingCollect> = runCatching {
        JsonParser.parseString(store.read() ?: "[]").asJsonArray.map { PendingCollect.fromJson(it.asJsonObject) }
    }.getOrDefault(emptyList())

    @Synchronized fun add(p: PendingCollect) = save(all() + p)
    @Synchronized fun remove(id: String) = save(all().filterNot { it.id == id })
    private fun save(list: List<PendingCollect>) = store.write(JsonArray().apply { list.forEach { add(it.toJson()) } }.toString())
}

/** One line of the shop's rate list, as the PCs share it. */
data class RateItem(val code: String, val en: String, val ur: String, val unit: String, val price: Double,
                    val bulkPrice: Double?, val bulkFrom: Int?, val active: Boolean) {
    val base: String get() = code.substringBefore('.')
    val paper: String get() = if ('.' in code) code.substringAfter('.') else ""

    fun toJson(): JsonObject = JsonObject().apply {
        addProperty("code", code); addProperty("en", en); addProperty("ur", ur); addProperty("unit", unit); addProperty("price", price)
        if (bulkPrice != null) addProperty("bulk_price", bulkPrice) else add("bulk_price", com.google.gson.JsonNull.INSTANCE)
        if (bulkFrom != null) addProperty("bulk_from", bulkFrom) else add("bulk_from", com.google.gson.JsonNull.INSTANCE)
        addProperty("active", if (active) 1 else 0)
    }
}

data class PaperType(val code: String, val name: String)

/** The shop's shared rates and paper types, with the revision numbers needed to change them safely. */
data class ShopRates(val rates: List<RateItem>, val ratesRev: Long, val papers: List<PaperType>, val papersRev: Long, val by: String) {
    val empty: Boolean get() = rates.isEmpty()
}

object RatesParser {
    fun parse(json: String): ShopRates {
        val o = JsonParser.parseString(json).asJsonObject
        var rates = emptyList<RateItem>(); var rRev = 0L; var papers = emptyList<PaperType>(); var pRev = 0L; var by = ""
        for (e in o.arr("items") ?: JsonArray()) {
            val x = e.asJsonObject
            when (x.str("key")) {
                "rate_list" -> {
                    rRev = x.long("rev"); by = x.str("by")
                    rates = (x.arr("value") ?: JsonArray()).mapNotNull { v ->
                        val r = runCatching { v.asJsonObject }.getOrNull() ?: return@mapNotNull null
                        RateItem(r.str("code"), r.str("en").ifBlank { r.str("code") }, r.str("ur"), r.str("unit").ifBlank { "page" },
                            r.el("price")?.asDouble ?: 0.0, r.el("bulk_price")?.asDouble, r.el("bulk_from")?.asInt,
                            r.el("active")?.let { a -> if (a.asJsonPrimitive.isBoolean) a.asBoolean else a.asInt != 0 } ?: true)
                    }.filter { it.code.isNotBlank() }.sortedBy { it.code }
                }
                "paper_types" -> {
                    pRev = x.long("rev")
                    papers = (x.arr("value") ?: JsonArray()).mapNotNull { v ->
                        val p = runCatching { v.asJsonObject }.getOrNull() ?: return@mapNotNull null
                        PaperType(p.str("code"), p.str("name"))
                    }
                }
            }
        }
        return ShopRates(rates, rRev, papers, pRev, by)
    }
}

/**
 * Counter mode's data: the live feed, payments (queued when offline) and the shop's rates.
 * [token] and [shopId] are read on each call.
 */
class CounterRepository(
    private val api: CloudApi,
    private val token: () -> String?,
    private val shopId: () -> String?,
    private val cache: SnapshotCache,
    private val queue: CollectQueue,
    private val newId: () -> String = { "q" + System.currentTimeMillis().toString(36) + (100..999).random() },
) {
    private fun auth(): Pair<String, String> {
        val t = token() ?: throw CloudException("Sign in to see your shop.", 401, "signed_out")
        val s = shopId() ?: throw CloudException("No shop is linked to this account yet.", 404, "no_shop")
        return t to s
    }

    /** Sends queued payments, then reads the feed. Falls back to the last feed when offline. */
    fun load(today: LocalDate): CounterView {
        val (t, s) = auth()
        return try {
            flush(t, s)
            val json = api.snapshotJson(t, s, today)
            cache.write(s, json)
            CounterParser.parse(json, today, queued = queue.all())
        } catch (e: IOException) {
            val cached = cache.read(s) ?: throw CloudException("No internet, and nothing saved on this phone yet.", 0, "offline")
            CounterParser.parse(cached, today, offline = true, queued = queue.all())
        }
    }

    /** Takes a payment for a PC's job. Returns true when it reached the cloud, false when it waits on the phone. */
    fun collect(job: CounterJob, day: LocalDate, method: String, amount: Long, customer: String = ""): Boolean {
        require(amount > 0) { "Enter the amount." }
        if (method == "udhaar") require(customer.isNotBlank()) { "Write the customer's name for udhaar." }
        val (t, s) = auth()
        val p = PendingCollect(newId(), job.pc, day.toString(), job.tokenNo, method, amount, customer.trim())
        return try {
            api.collect(t, s, p)
            true
        } catch (e: IOException) {
            queue.add(p)
            false
        }
    }

    private fun flush(t: String, s: String) {
        for (p in queue.all()) {
            try {
                api.collect(t, s, p)
                queue.remove(p.id)
            } catch (e: CloudException) {
                if (e.status in 400..499 && e.status != 429 && e.status != 401) queue.remove(p.id) else throw e
            }
        }
    }

    fun pendingCount(): Int = queue.all().size

    fun rates(): ShopRates { val (t, s) = auth(); return RatesParser.parse(api.setupJson(t, s)) }

    /** Saves the rate list (and paper types) for every PC. Fails with code "changed" if a PC changed them first. */
    fun saveRates(base: ShopRates, rates: List<RateItem>, papers: List<PaperType>? = null): ShopRates {
        val (t, s) = auth()
        val json = api.saveSetup(t, s, base, rates, papers)
        val res = JsonParser.parseString(json).asJsonObject.arr("results")
        if (res != null && res.any { !it.asJsonObject.bool("applied") }) {
            throw CloudException("A shop PC changed the rates a moment ago. The new list is shown; make your change again.", 409, "changed")
        }
        return RatesParser.parse(json)
    }
}
