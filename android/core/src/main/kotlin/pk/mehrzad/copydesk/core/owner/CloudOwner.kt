package pk.mehrzad.copydesk.core.owner

import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.util.concurrent.TimeUnit

/**
 * Owner mode's link to the CopyDesk cloud (backend/src/worker.js, docs/BACKEND_ARCHITECTURE.md).
 * Owner signs in with Google; the phone keeps only the session token, the shop list and the
 * last snapshot. Customer data arrives only if the owner switched ledger sync on at the PC.
 */
class CloudException(message: String, val status: Int = 0, val code: String = "") : Exception(message) {
    val signedOut: Boolean get() = status == 401 && code !in setOf("wrong_password", "bad_token", "expired", "email_not_verified")
    val notSetUp: Boolean get() = code == "google_not_configured"
}

data class CloudShop(
    val id: String,
    val name: String,
    val city: String,
    val plan: Plan,
    val ledgerSync: Boolean,
    val validUntil: LocalDate?,
)

data class CloudSession(
    val token: String,
    val email: String,
    val name: String,
    val shops: List<CloudShop>,
    /** True when the server lists this Google email as a CopyDesk admin (Mehrzad Technologies). */
    val isAdmin: Boolean = false,
    val emailVerified: Boolean = true,
)

/** A package from the cloud price list, with the price of each extra PC. */
data class CloudPackage(
    val id: String, val name: String,
    val month: Long, val quarter: Long, val year: Long,
    val extraMonth: Long, val extraQuarter: Long, val extraYear: Long,
) {
    fun base(period: String): Long = when (period) { "month" -> month; "quarter" -> quarter; else -> year }
    fun extra(period: String): Long = when (period) { "month" -> extraMonth; "quarter" -> extraQuarter; else -> extraYear }
    /** Total for [pcs] PCs, or 0 when the period isn't offered. */
    fun price(period: String, pcs: Int): Long {
        val b = base(period)
        if (b <= 0) return 0
        if (pcs <= 1) return b
        val e = extra(period)
        return if (e > 0) b + (pcs - 1) * e else 0
    }
}

data class CloudPlans(val packages: List<CloudPackage>, val methods: List<String>, val paymentDetails: String, val maxPcs: Int,
                      val warnDays: Int, val graceDays: Int)

/** A key just made by the admin, with what's needed to send it to the shop on WhatsApp. */
data class IssuedKey(val key: String, val shopName: String, val shopPhone: String, val validUntil: String, val pcs: Int) {
    fun whatsAppText(): String = "Assalam o Alaikum. Your CopyDesk activation key for $shopName ($pcs PC${if (pcs > 1) "s" else ""}, until $validUntil):\n$key\n" +
        "On the shop PC: Settings > Licence and updates > Activation key > Activate online. It also shows on copydesk.mehrzad.pk (My account) and in the CopyDesk phone app."
    fun whatsAppUrl(): String? = shopPhone.takeIf { it.isNotBlank() }?.let { "https://wa.me/$it?text=" + java.net.URLEncoder.encode(whatsAppText(), "UTF-8").replace("+", "%20") }
}

data class AdminClient(
    val id: String, val name: String, val city: String, val phone: String, val ownerEmail: String, val ownerName: String,
    val validUntil: String?, val pcs: Int, val pcsUsed: Int, val paidTotal: Long, val pending: Int, val lastCheckin: String?,
)

/** Admin view (Mehrzad Technologies only; the server checks the Google email on every call). */
data class AdminOverview(val pendingOrders: Int, val shops: Int, val activeLicences: Int, val accounts: Int)

data class AdminOrder(
    val id: String,
    val shopId: String,
    val shopName: String,
    val city: String,
    val ownerEmail: String,
    val packageName: String,
    val period: String,
    val amount: Long,
    val method: String,
    val reference: String,
    val status: String,
    val note: String,
    val createdAt: String,
    val pcs: Int = 1,
) {
    val periodLabel: String get() = when (period) { "month" -> "1 month"; "quarter" -> "3 months"; "year" -> "1 year"; else -> period }
}

data class AdminShop(
    val id: String,
    val name: String,
    val city: String,
    val ownerEmail: String,
    val licenceId: String?,
    val plan: String,
    val validUntil: String?,
    val status: String?,
    val activated: Boolean,
    val lastCheckin: String?,
    val pcs: Int = 1,
    val pcsUsed: Int = 0,
)

class CloudApi(
    baseUrl: String,
    private val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build(),
) {
    private val base = baseUrl.trimEnd('/')
    private val jsonType = "application/json; charset=utf-8".toMediaType()

    /** Exchanges a Google ID token for a CopyDesk session. */
    fun signInWithGoogle(idToken: String, deviceName: String): CloudSession {
        val body = JsonObject().apply {
            addProperty("id_token", idToken)
            addProperty("device_name", deviceName.take(60))
        }
        return session(call("POST", "/v1/auth/google", body, null))
    }

    /** Email and password sign-in. */
    fun signInWithPassword(email: String, password: String, deviceName: String): CloudSession =
        session(call("POST", "/v1/auth/login", JsonObject().apply {
            addProperty("email", email.trim())
            addProperty("password", password)
            addProperty("device_name", deviceName.take(60))
        }, null))

    /** Makes an account with email and password; the server emails a link to confirm the address. */
    fun register(email: String, password: String, name: String, deviceName: String): CloudSession =
        session(call("POST", "/v1/auth/register", JsonObject().apply {
            addProperty("email", email.trim())
            addProperty("password", password)
            addProperty("name", name.trim())
            addProperty("device_name", deviceName.take(60))
        }, null))

    /** Asks for a password reset link by email. Returns the line to show. */
    fun forgotPassword(email: String): String =
        call("POST", "/v1/auth/forgot", JsonObject().apply { addProperty("email", email.trim()) }, null).str("message")

    private fun session(o: JsonObject): CloudSession = CloudSession(
        token = o.str("token"),
        email = o.obj("account").str("email"),
        name = o.obj("account").str("name"),
        shops = shops(o.arr("shops")),
        isAdmin = o.obj("account").bool("is_admin"),
        emailVerified = o.obj("account").el("email_verified")?.let { o.obj("account").bool("email_verified") } ?: true,
    )

    /** Prices, payment methods and licence timing. */
    fun plans(): CloudPlans {
        val o = call("GET", "/v1/plans", null, null)
        val r = o.obj("rules")
        return CloudPlans(
            packages = o.arr("packages")?.map { e ->
                val k = e.asJsonObject
                CloudPackage(k.str("id"), k.str("name"), k.long("month"), k.long("quarter"), k.long("year"),
                    k.long("extra_month"), k.long("extra_quarter"), k.long("extra_year"))
            } ?: emptyList(),
            methods = o.arr("payment_methods")?.map { it.asString } ?: emptyList(),
            paymentDetails = o.str("payment_details"),
            maxPcs = o.int("max_pcs").takeIf { it > 0 } ?: 20,
            warnDays = r.el("warn_days")?.asInt ?: 5,
            graceDays = r.el("grace_days")?.asInt ?: 3,
        )
    }

    /** Reports a payment for checking. Returns the server's thank-you line. */
    fun placeOrder(token: String, shopId: String, packageId: String, period: String, pcs: Int, method: String, reference: String): String =
        call("POST", "/v1/owner/shops/$shopId/orders", JsonObject().apply {
            addProperty("package", packageId); addProperty("period", period); addProperty("pcs", pcs)
            addProperty("method", method); addProperty("reference", reference.trim())
        }, token).str("message")

    /** Current account and shops (also tells whether the session still works). */
    fun me(token: String): CloudSession {
        val o = call("GET", "/v1/owner/me", null, token)
        return session(o.apply { addProperty("token", token) })
    }

    // ---- admin (Mehrzad Technologies)
    fun adminOverview(token: String): AdminOverview {
        val o = call("GET", "/v1/admin/overview", null, token)
        return AdminOverview(o.int("pending_orders"), o.int("shops"), o.int("active_licences"), o.int("accounts"))
    }

    fun adminOrders(token: String, status: String = "pending"): List<AdminOrder> =
        call("GET", "/v1/admin/orders?status=$status", null, token).arr("orders")?.map { e ->
            val x = e.asJsonObject
            AdminOrder(x.str("id"), x.str("shop_id"), x.str("shop_name"), x.str("city"), x.str("email"), x.str("package"),
                x.str("period"), x.long("amount"), x.str("method"), x.str("reference"), x.str("status"), x.str("note"), x.str("created_at"),
                x.int("pcs").coerceAtLeast(1))
        } ?: emptyList()

    /** Approves (extends the licence) or rejects a payment. Returns the server's line for the admin. */
    fun decideOrder(token: String, orderId: String, approve: Boolean, note: String = ""): String {
        val o = call("POST", "/v1/admin/orders/$orderId/${if (approve) "approve" else "reject"}", JsonObject().apply { addProperty("note", note) }, token)
        return if (approve) "Approved: ${o.int("pcs").coerceAtLeast(1)} PC(s) until ${o.str("valid_until")}. ${o.str("note")}" else "Rejected. The owner sees it on My account."
    }

    fun adminShops(token: String): List<AdminShop> =
        call("GET", "/v1/admin/shops", null, token).arr("shops")?.map { e ->
            val x = e.asJsonObject
            AdminShop(x.str("id"), x.str("name"), x.str("city"), x.str("owner_email"), x.strOrNull("licence_id"), x.str("plan"),
                x.strOrNull("valid_until"), x.strOrNull("status"), x.bool("activated"), x.strOrNull("last_checkin_at"),
                x.int("pcs").coerceAtLeast(1), x.int("pcs_used"))
        } ?: emptyList()

    /** New licence (key) for a shop: pick PCs and the period; the key is made, logged and shown to the shop. */
    fun issueLicence(token: String, shopId: String, months: Int, pcs: Int = 1, reason: String = "new"): IssuedKey {
        val o = call("POST", "/v1/admin/licences", JsonObject().apply {
            addProperty("shop_id", shopId); addProperty("months", months); addProperty("pcs", pcs); addProperty("reason", reason)
        }, token)
        return IssuedKey(o.str("activation_key"), o.str("shop_name"), o.str("shop_phone"), o.str("valid_until"), o.int("pcs").coerceAtLeast(1))
    }

    fun adminClients(token: String, q: String = ""): List<AdminClient> =
        call("GET", "/v1/admin/clients?q=" + java.net.URLEncoder.encode(q, "UTF-8"), null, token).arr("clients")?.map { e ->
            val x = e.asJsonObject
            AdminClient(x.str("id"), x.str("name"), x.str("city"), x.str("phone"), x.str("owner_email"), x.str("owner_name"),
                x.strOrNull("valid_until"), x.int("pcs"), x.int("pcs_used"), x.long("paid_total"), x.int("pending"), x.strOrNull("last_checkin_at"))
        } ?: emptyList()

    /** Adds months to a licence; returns the new end date. */
    fun renewLicence(token: String, licenceId: String, months: Int): String =
        call("POST", "/v1/admin/licences/$licenceId/renew", JsonObject().apply { addProperty("months", months) }, token).str("valid_until")

    fun snapshotJson(token: String, shopId: String, day: LocalDate): String =
        raw("GET", "/v1/owner/shops/$shopId/snapshot?day=$day", null, token)

    /** Counter phone: takes a payment for a PC's job; the PC records it at its next sync. */
    fun collect(token: String, shopId: String, p: PendingCollect) {
        call("POST", "/v1/owner/shops/$shopId/collect", JsonObject().apply {
            addProperty("pc", p.pc); addProperty("day", p.day); addProperty("token_no", p.tokenNo)
            addProperty("method", p.method); addProperty("amount", p.amount); addProperty("customer", p.customer)
            addProperty("ref", p.id)
        }, token)
    }

    /** The shop's shared setup (rate list, paper types…) as JSON. */
    fun setupJson(token: String, shopId: String): String = raw("GET", "/v1/owner/shops/$shopId/setup?since=0", null, token)

    /** Saves the rate list (and paper types) from the counter phone; every PC takes them at its next sync. */
    fun saveSetup(token: String, shopId: String, base: ShopRates, rates: List<RateItem>, papers: List<PaperType>?): String {
        val changes = JsonArray()
        changes.add(JsonObject().apply {
            addProperty("key", "rate_list"); addProperty("base_rev", base.ratesRev)
            add("value", JsonArray().apply { rates.forEach { add(it.toJson()) } })
        })
        if (papers != null) changes.add(JsonObject().apply {
            addProperty("key", "paper_types"); addProperty("base_rev", base.papersRev)
            add("value", JsonArray().apply { papers.forEach { p -> add(JsonObject().apply { addProperty("code", p.code); addProperty("name", p.name) }) } })
        })
        return raw("POST", "/v1/owner/shops/$shopId/setup", JsonObject().apply { add("changes", changes); addProperty("since", 0) }, token)
    }

    fun signOut(token: String) {
        try {
            call("POST", "/v1/auth/logout", JsonObject(), token)
        } catch (_: Exception) {
            // Signing out on the phone works even if the server can't be reached.
        }
    }

    private fun shops(a: JsonArray?): List<CloudShop> = a?.map { e ->
        val s = e.asJsonObject
        CloudShop(
            id = s.str("id"),
            name = s.str("name"),
            city = s.str("city"),
            plan = Plan.fromId(s.strOrNull("plan")),
            ledgerSync = s.bool("ledger_sync"),
            validUntil = s.strOrNull("valid_until")?.let { runCatching { LocalDate.parse(it) }.getOrNull() },
        )
    } ?: emptyList()

    private fun call(method: String, path: String, body: JsonObject?, token: String?): JsonObject =
        JsonParser.parseString(raw(method, path, body, token)).asJsonObject

    private fun raw(method: String, path: String, body: JsonObject?, token: String?): String {
        val rb = Request.Builder().url(base + path).header("Accept", "application/json")
        if (token != null) rb.header("Authorization", "Bearer $token")
        rb.method(method, body?.toString()?.toRequestBody(jsonType))
        http.newCall(rb.build()).execute().use { r ->
            val text = r.body?.string().orEmpty()
            if (!r.isSuccessful) {
                val err = runCatching { JsonParser.parseString(text).asJsonObject.obj("error") }.getOrNull()
                throw CloudException(
                    err?.strOrNull("message") ?: "The CopyDesk server answered ${r.code}.",
                    r.code,
                    err?.strOrNull("code") ?: "",
                )
            }
            return text
        }
    }
}

/** Where the last snapshot of each shop is kept, so owner mode opens offline. */
interface SnapshotCache {
    fun read(shopId: String): String?
    fun write(shopId: String, json: String)
}

/** Turns the cloud's snapshot JSON into the owner-mode models. */
object SnapshotParser {
    fun parse(json: String, today: LocalDate, zone: ZoneId, offline: Boolean = false): OwnerSnapshot {
        val o = JsonParser.parseString(json).asJsonObject
        val shop = o.obj("shop")
        val plan = Plan.fromId(shop.strOrNull("plan"))
        val day = o.strOrNull("day")?.let { runCatching { LocalDate.parse(it) }.getOrNull() } ?: today
        val t = o.obj("totals")
        val totals = DayTotals(
            date = day,
            jobs = t.int("jobs"),
            opening = t.long("opening"),
            cashIn = t.long("cash_in"),
            cashOut = t.long("cash_out"),
            digitalIn = t.long("digital_in"),
            newUdhaar = t.long("new_udhaar"),
            udhaarTotal = t.long("udhaar_total"),
            closed = t.bool("closed"),
            counted = t.longOrNull("counted"),
            printed = t.longOrNull("printed")?.toInt(),
            printedBilled = t.longOrNull("printed_billed")?.toInt(),
        )
        val jobs = o.arr("tokens")?.map { e ->
            val j = e.asJsonObject
            JobLine(
                tokenNo = j.int("token_no"),
                time = j.strOrNull("time")?.let { runCatching { LocalTime.parse(it) }.getOrNull() } ?: LocalTime.MIDNIGHT,
                services = j.str("services").ifBlank { "Token ${j.int("token_no")}" },
                total = j.long("total"),
                paid = j.long("paid"),
                status = runCatching { JobStatus.valueOf(j.str("status").uppercase()) }.getOrDefault(JobStatus.WAITING),
            )
        } ?: emptyList()
        val udhaar = o.arr("ledger")?.map { e ->
            val u = e.asJsonObject
            UdhaarBalance(
                displayName = u.str("name"),
                balance = u.long("balance"),
                updatedOn = u.strOrNull("updated_on")?.let { runCatching { LocalDate.parse(it) }.getOrNull() } ?: day,
            )
        } ?: emptyList()
        val devices = o.arr("devices")?.map { e ->
            val d = e.asJsonObject
            DeviceInfo(
                name = d.str("name"),
                kind = when (d.str("kind")) { "desktop" -> DeviceKind.DESKTOP; "capture" -> DeviceKind.CAPTURE; else -> DeviceKind.OWNER },
                lastSeen = instant(d.strOrNull("last_seen"), zone),
            )
        } ?: emptyList()
        val l = o.objOrNull("licence")
        val keys = o.arr("keys")?.map { e ->
            val k = e.asJsonObject
            ShopKey(k.str("licence_id"), Plan.fromId(k.strOrNull("plan")),
                k.strOrNull("valid_until")?.let { runCatching { LocalDate.parse(it) }.getOrNull() } ?: today,
                k.str("state"), k.int("days_left"), k.int("grace_days"), k.int("pcs").coerceAtLeast(1), k.int("pcs_used"), k.strOrNull("activation_key"))
        } ?: emptyList()
        val licence = LicenceInfo(
            plan = if (l != null) Plan.fromId(l.strOrNull("plan")) else plan,
            pcs = l?.int("pcs")?.coerceAtLeast(1) ?: 1,
            warnDays = l?.el("warn_days")?.asInt ?: 5,
            validUntil = l?.strOrNull("valid_until")?.let { runCatching { LocalDate.parse(it) }.getOrNull() } ?: today,
            graceDays = l?.int("grace_days") ?: 0,
            devices = devices,
            stopped = l?.strOrNull("status") == "revoked",
            lastCheckIn = instant(l?.strOrNull("last_checkin_at"), zone),
        )
        val alerts = OwnerAlerts.from(licence, totals, today).toMutableList()
        if (l == null) alerts += Alert("No licence yet", "Activate CopyDesk on the shop PC with the key from Mehrzad Technologies.", AlertLevel.WARN)
        return OwnerSnapshot(
            shop = ShopInfo(shop.str("name"), shop.str("city"), plan),
            totals = totals,
            jobs = jobs,
            ledgerSyncOn = shop.bool("ledger_sync"),
            udhaar = udhaar,
            licence = licence,
            alerts = alerts,
            syncedAt = instant(o.strOrNull("synced_at"), zone),
            hasData = o.bool("has_data"),
            offline = offline,
            keys = keys,
        )
    }

    private fun instant(s: String?, zone: ZoneId): LocalDateTime? = s?.let {
        runCatching { LocalDateTime.ofInstant(Instant.parse(it), zone) }.getOrNull()
    }
}

/**
 * Owner mode from the cloud. [token] and [shopId] are read on each load, so signing in, out or
 * picking another shop takes effect at the next refresh.
 */
class CloudOwnerRepository(
    private val api: CloudApi,
    private val token: () -> String?,
    private val shopId: () -> String?,
    private val cache: SnapshotCache,
    private val zone: () -> ZoneId = { ZoneId.systemDefault() },
) : OwnerRepository {
    override val isSample: Boolean = false

    override suspend fun load(today: LocalDate): OwnerSnapshot {
        val t = token() ?: throw CloudException("Sign in to see your shop.", 401, "signed_out")
        val shop = shopId() ?: throw CloudException("No shop is linked to this account yet.", 404, "no_shop")
        return try {
            val json = api.snapshotJson(t, shop, today)
            cache.write(shop, json)
            SnapshotParser.parse(json, today, zone())
        } catch (e: IOException) {
            val cached = cache.read(shop) ?: throw CloudException("No internet, and nothing saved on this phone yet.", 0, "offline")
            SnapshotParser.parse(cached, today, zone(), offline = true)
        }
    }
}

// ---------------------------------------------------------------- small JSON helpers

internal fun JsonObject.el(k: String): JsonElement? = get(k)?.takeUnless { it.isJsonNull }
internal fun JsonObject.str(k: String): String = el(k)?.asString ?: ""
internal fun JsonObject.strOrNull(k: String): String? = el(k)?.asString
internal fun JsonObject.int(k: String): Int = el(k)?.asInt ?: 0
internal fun JsonObject.long(k: String): Long = el(k)?.asLong ?: 0L
internal fun JsonObject.longOrNull(k: String): Long? = el(k)?.asLong
internal fun JsonObject.bool(k: String): Boolean = el(k)?.let { if (it.asJsonPrimitive.isBoolean) it.asBoolean else it.asInt != 0 } ?: false
internal fun JsonObject.obj(k: String): JsonObject = el(k)?.asJsonObject ?: JsonObject()
internal fun JsonObject.objOrNull(k: String): JsonObject? = el(k)?.asJsonObject
internal fun JsonObject.arr(k: String): JsonArray? = el(k)?.asJsonArray
