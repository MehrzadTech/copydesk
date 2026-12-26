// CopyDesk cloud API (Cloudflare Worker + D1). Map: docs/BACKEND_ARCHITECTURE.md.
// One module with no imports, so it can be uploaded as it is.
// The cloud never stores scans, photos, ID numbers, form values or customer phone numbers.

const VERSION = "0.3.0";
const ENC = new TextEncoder();
const DEC = new TextDecoder();
const SESSION_DAYS = 90;
const MAX_DAYS_PER_SYNC = 15;
const MAX_TOKENS_PER_DAY = 600;
const MAX_LEDGER_ROWS = 3000;
const TOKEN_STATUSES = ["waiting", "working", "ready", "delivered", "cancelled"];
const PLANS = {
  id_desk: ["id_copy", "pvc_copy", "passport", "portal", "scan_pdf"],
  counter: ["id_copy", "pvc_copy", "passport", "portal", "scan_pdf", "print_inbox", "ledger", "forms", "urdu"],
  pro: ["id_copy", "pvc_copy", "passport", "portal", "scan_pdf", "print_inbox", "ledger", "forms", "urdu", "phase2", "phase3"],
  trial: ["id_copy", "pvc_copy", "passport", "portal", "scan_pdf", "print_inbox", "ledger", "forms", "urdu"],
};
const CORS_ORIGINS = ["https://copydesk.mehrzad.pk", "https://copydesk-3ph.pages.dev"];
// Packages and prices (rupees) come from the PACKAGES variable on the Worker, so Mehrzad
// Technologies can change them in the Cloudflare dashboard without new code. Each package names
// the licence plan it turns on. A price of 0 means that period isn't offered.
const DEFAULT_PACKAGES = [{ id: "basic", name: "Basic", plan: "counter", month: 3000, quarter: 8500, year: 30000 }];
const PERIOD_MONTHS = { month: 1, quarter: 3, year: 12 };

function packages(env) {
  let list = DEFAULT_PACKAGES;
  if (env.PACKAGES) {
    try {
      const v = JSON.parse(env.PACKAGES);
      if (Array.isArray(v) && v.length) list = v;
    } catch (e) {
      // a broken variable falls back to the default list
    }
  }
  return list.filter((k) => k && typeof k.id === "string" && PLANS[k.plan]).map((k) => ({
    id: k.id, name: String(k.name || k.id), plan: k.plan,
    month: Math.max(0, Math.round(Number(k.month) || 0)),
    quarter: Math.max(0, Math.round(Number(k.quarter) || 0)),
    year: Math.max(0, Math.round(Number(k.year) || 0)),
  }));
}
const TRIAL_DAYS = 14;
const PAY_METHODS = ["jazzcash", "easypaisa", "bank", "raast", "cash"];
const MAX_SHOPS_PER_ACCOUNT = 5;

// ------------------------------------------------------------------ small helpers

class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function fail(status, code, message) {
  throw new ApiError(status, code, message);
}

function json(data, status, extra) {
  const h = { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" };
  if (extra) Object.assign(h, extra);
  return new Response(JSON.stringify(data), { status: status || 200, headers: h });
}

function nowIso() {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

function todayIso() {
  // Shops are in Pakistan (UTC+5); the shop day follows Karachi time.
  return new Date(Date.now() + 5 * 3600 * 1000).toISOString().slice(0, 10);
}

function addDays(day, n) {
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

function addMonths(day, months) {
  const d = new Date(day + "T00:00:00Z");
  const y = d.getUTCFullYear();
  const m = d.getUTCMonth() + months;
  const target = new Date(Date.UTC(y, m, 1));
  const last = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
  target.setUTCDate(Math.min(d.getUTCDate(), last));
  return target.toISOString().slice(0, 10);
}

function isDay(s) {
  return typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s) && !isNaN(Date.parse(s + "T00:00:00Z"));
}

function b64(bytes) {
  let s = "";
  const a = new Uint8Array(bytes);
  for (let i = 0; i < a.length; i++) s += String.fromCharCode(a[i]);
  return btoa(s);
}

function unb64(str) {
  const s = atob(str);
  const a = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i);
  return a;
}

function unb64url(str) {
  let s = str.replace(/-/g, "+").replace(/_/g, "/");
  while (s.length % 4) s += "=";
  return unb64(s);
}

function randomId(prefix, nbytes) {
  const a = crypto.getRandomValues(new Uint8Array(nbytes || 12));
  return prefix + b64(a).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

async function sha256hex(text) {
  const d = await crypto.subtle.digest("SHA-256", ENC.encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function safeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

function int(v, name, min, max) {
  const n = typeof v === "string" && v.trim() !== "" ? Number(v) : v;
  if (typeof n !== "number" || !isFinite(n)) fail(400, "bad_request", name + " must be a number");
  const r = Math.round(n);
  if (r < (min === undefined ? -1e12 : min) || r > (max === undefined ? 1e12 : max)) {
    fail(400, "bad_request", name + " is out of range");
  }
  return r;
}

function str(v, name, maxLen, required) {
  if (v === undefined || v === null) {
    if (required) fail(400, "bad_request", name + " is required");
    return "";
  }
  if (typeof v !== "string") fail(400, "bad_request", name + " must be text");
  const s = v.replace(/[\u0000-\u001f\u007f]/g, " ").trim();
  if (required && !s) fail(400, "bad_request", name + " is required");
  return s.slice(0, maxLen);
}

async function body(request) {
  const len = Number(request.headers.get("content-length") || 0);
  if (len > 1024 * 1024) fail(413, "too_large", "Request is too large");
  try {
    const v = await request.json();
    if (!v || typeof v !== "object" || Array.isArray(v)) fail(400, "bad_request", "Send a JSON object");
    return v;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    fail(400, "bad_request", "Send a JSON object");
  }
}

function bearer(request) {
  const h = request.headers.get("authorization") || "";
  const m = /^Bearer\s+(\S+)$/i.exec(h);
  return m ? m[1] : "";
}

async function audit(env, actor, action, detail) {
  await env.DB.prepare("INSERT INTO audit(at, actor, action, detail) VALUES (?, ?, ?, ?)")
    .bind(nowIso(), actor, action, (detail || "").slice(0, 500)).run();
}

async function rateLimit(env, bucket, limit, windowSec) {
  const now = Math.floor(Date.now() / 1000);
  const win = now - (now % windowSec);
  const row = await env.DB.prepare(
    "INSERT INTO rate_limits(bucket, count, window_start) VALUES (?, 1, ?) " +
      "ON CONFLICT(bucket) DO UPDATE SET count = CASE WHEN window_start = excluded.window_start THEN count + 1 ELSE 1 END, " +
      "window_start = excluded.window_start RETURNING count"
  ).bind(bucket, win).first();
  if (row && row.count > limit) fail(429, "too_many", "Too many tries. Wait a minute and try again.");
}

function clientIp(request) {
  return request.headers.get("cf-connecting-ip") || "local";
}

// ------------------------------------------------------------------ licences (Ed25519)

// Same bytes as Python json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).
function canonical(v) {
  if (v === null) return "null";
  if (Array.isArray(v)) return "[" + v.map(canonical).join(",") + "]";
  if (typeof v === "object") {
    return "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canonical(v[k])).join(",") + "}";
  }
  if (typeof v === "number") {
    if (!Number.isInteger(v)) fail(500, "server", "Licence fields must be whole numbers");
    return String(v);
  }
  return JSON.stringify(v);
}

let signingKeyCache = null;

async function signingKey(env) {
  if (!env.LICENCE_SIGNING_KEY) fail(503, "not_configured", "Licence signing is not set up on the server yet.");
  if (!signingKeyCache || signingKeyCache.src !== env.LICENCE_SIGNING_KEY) {
    const key = await crypto.subtle.importKey("pkcs8", unb64(env.LICENCE_SIGNING_KEY), { name: "Ed25519" }, false, ["sign"]);
    signingKeyCache = { src: env.LICENCE_SIGNING_KEY, key };
  }
  return signingKeyCache.key;
}

function keyId(env) {
  return env.SIGNING_KEY_ID || "mt-cloud-2027";
}

function trustedKeys(env) {
  const out = {};
  if (env.TRUSTED_KEYS) {
    try {
      Object.assign(out, JSON.parse(env.TRUSTED_KEYS));
    } catch (e) {
      // ignore a broken variable rather than failing every check-in
    }
  }
  if (env.SIGNING_PUBLIC_KEY) out[keyId(env)] = env.SIGNING_PUBLIC_KEY;
  return out;
}

async function signLicence(env, body) {
  const sig = await crypto.subtle.sign({ name: "Ed25519" }, await signingKey(env), ENC.encode(canonical(body)));
  return { body, signature: b64(sig) };
}

const REQUIRED_FIELDS = ["shop_id", "shop_name", "machine_fingerprint", "plan", "modules", "issued_on",
  "valid_until", "grace_days", "issuer_key_id"];

// Returns "ok", "unknown_key" or "bad".
async function verifyLicence(env, lic) {
  if (!lic || typeof lic !== "object" || !lic.body || typeof lic.body !== "object" || typeof lic.signature !== "string") {
    return "bad";
  }
  for (const f of REQUIRED_FIELDS) if (!(f in lic.body)) return "bad";
  const pub = trustedKeys(env)[lic.body.issuer_key_id];
  if (!pub) return "unknown_key";
  try {
    const key = await crypto.subtle.importKey("raw", unb64(pub), { name: "Ed25519" }, false, ["verify"]);
    const ok = await crypto.subtle.verify({ name: "Ed25519" }, key, unb64(lic.signature), ENC.encode(canonical(lic.body)));
    return ok ? "ok" : "bad";
  } catch (e) {
    return "bad";
  }
}

function normMachine(code) {
  const s = String(code || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (s.length < 8 || s.length > 64) fail(400, "bad_request", "machine_code is not valid");
  return s;
}

function prettyMachine(norm) {
  return norm.match(/.{1,4}/g).join("-");
}

async function machineHash(norm) {
  return sha256hex("copydesk-machine|" + norm);
}

// 25-character activation key, Crockford base32 (no I, L, O, U).
const KEY_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

function newActivationKey() {
  const a = crypto.getRandomValues(new Uint8Array(25));
  let s = "";
  for (let i = 0; i < 25; i++) s += KEY_ALPHABET[a[i] % 32];
  return s.match(/.{5}/g).join("-");
}

function normActivationKey(k) {
  const s = String(k || "").toUpperCase().replace(/[\s-]/g, "").replace(/O/g, "0").replace(/[IL]/g, "1");
  if (!/^[0-9A-HJKMNP-TV-Z]{25}$/.test(s)) fail(400, "bad_key", "The activation key should be 25 letters and numbers.");
  return s;
}

async function activationHash(norm) {
  return sha256hex("copydesk-activation|" + norm);
}

function planOf(p) {
  const plan = String(p || "counter");
  if (!PLANS[plan]) fail(400, "bad_request", "plan must be one of: " + Object.keys(PLANS).join(", "));
  return plan;
}

function licenceBody(env, lic, shop, machineNorm) {
  return {
    shop_id: shop.id,
    shop_name: shop.name,
    machine_fingerprint: prettyMachine(machineNorm),
    plan: lic.plan,
    modules: JSON.parse(lic.modules),
    issued_on: todayIso(),
    valid_until: lic.valid_until,
    grace_days: lic.grace_days,
    issuer_key_id: keyId(env),
    licence_id: lic.id,
  };
}

function licenceState(validUntil, graceDays, status) {
  if (status === "revoked") return "revoked";
  const t = todayIso();
  if (t <= validUntil) return "valid";
  if (t <= addDays(validUntil, graceDays)) return "grace";
  return "expired";
}

// Whole signed licence as the paste-able CDL1- code the desktop reads (zlib + base32).
async function licenceCode(lic) {
  const raw = ENC.encode(JSON.stringify(lic));
  const cs = new CompressionStream("deflate");
  const w = cs.writable.getWriter();
  w.write(raw);
  w.close();
  const bytes = new Uint8Array(await new Response(cs.readable).arrayBuffer());
  const A = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = 0, val = 0, out = "";
  for (const b of bytes) {
    val = (val << 8) | b;
    bits += 8;
    while (bits >= 5) {
      out += A[(val >>> (bits - 5)) & 31];
      bits -= 5;
    }
  }
  if (bits > 0) out += A[(val << (5 - bits)) & 31];
  return "CDL1-" + out.match(/.{1,5}/g).join("-");
}

// ------------------------------------------------------------------ Google sign-in

let googleKeysCache = null;

async function googleKeys(env, force) {
  if (env.GOOGLE_JWKS) return JSON.parse(env.GOOGLE_JWKS).keys;
  if (!force && googleKeysCache && googleKeysCache.until > Date.now()) return googleKeysCache.keys;
  const r = await fetch("https://www.googleapis.com/oauth2/v3/certs");
  if (!r.ok) fail(502, "google_unavailable", "Google sign-in could not be checked. Try again.");
  const keys = (await r.json()).keys || [];
  googleKeysCache = { keys, until: Date.now() + 3600 * 1000 };
  return keys;
}

async function verifyGoogleToken(env, idToken) {
  const audiences = String(env.GOOGLE_CLIENT_IDS || "").split(",").map((s) => s.trim())
    .filter((s) => s.endsWith(".apps.googleusercontent.com"));
  if (!audiences.length) fail(503, "google_not_configured", "Google sign-in isn't set up on the server yet.");
  const parts = String(idToken || "").split(".");
  if (parts.length !== 3) fail(401, "bad_token", "The Google sign-in token is not valid.");
  let header, claims;
  try {
    header = JSON.parse(DEC.decode(unb64url(parts[0])));
    claims = JSON.parse(DEC.decode(unb64url(parts[1])));
  } catch (e) {
    fail(401, "bad_token", "The Google sign-in token is not valid.");
  }
  if (header.alg !== "RS256") fail(401, "bad_token", "The Google sign-in token is not valid.");
  let jwk = (await googleKeys(env, false)).find((k) => k.kid === header.kid);
  if (!jwk) jwk = (await googleKeys(env, true)).find((k) => k.kid === header.kid);
  if (!jwk) fail(401, "bad_token", "The Google sign-in token is not valid.");
  const key = await crypto.subtle.importKey("jwk", { kty: "RSA", n: jwk.n, e: jwk.e, alg: "RS256", ext: true },
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
  const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, unb64url(parts[2]), ENC.encode(parts[0] + "." + parts[1]));
  if (!ok) fail(401, "bad_token", "The Google sign-in token is not valid.");
  const now = Math.floor(Date.now() / 1000);
  if (claims.iss !== "accounts.google.com" && claims.iss !== "https://accounts.google.com") fail(401, "bad_token", "The Google sign-in token is not valid.");
  if (audiences.indexOf(claims.aud) < 0) fail(401, "bad_token", "This Google sign-in was made for another app.");
  if (typeof claims.exp !== "number" || claims.exp < now - 60) fail(401, "expired", "The Google sign-in has expired. Sign in again.");
  if (!claims.email || claims.email_verified !== true && claims.email_verified !== "true") {
    fail(401, "email_not_verified", "This Google account has no verified email.");
  }
  return { sub: String(claims.sub), email: String(claims.email).toLowerCase(), name: String(claims.name || "") };
}

// ------------------------------------------------------------------ auth for owners, desktops, admin

async function ownerAuth(env, request) {
  const token = bearer(request);
  if (!token) fail(401, "signed_out", "Sign in again.");
  const s = await env.DB.prepare(
    "SELECT s.id, s.account_id, s.expires_at, s.last_used_at, a.email, a.name FROM sessions s JOIN accounts a ON a.id = s.account_id WHERE s.token_hash = ?"
  ).bind(await sha256hex(token)).first();
  if (!s || s.expires_at < nowIso()) fail(401, "signed_out", "Your sign-in has ended. Sign in again.");
  if (Date.now() - Date.parse(s.last_used_at) > 10 * 60 * 1000) {
    await env.DB.prepare("UPDATE sessions SET last_used_at = ? WHERE id = ?").bind(nowIso(), s.id).run();
  }
  return s;
}

async function desktopAuth(env, request) {
  const token = bearer(request);
  if (!token) fail(401, "no_device_key", "This PC has no cloud key. It gets one at its next licence check-in.");
  const d = await env.DB.prepare("SELECT * FROM devices WHERE token_hash = ? AND kind = 'desktop' AND removed_at IS NULL")
    .bind(await sha256hex(token)).first();
  if (!d) fail(401, "no_device_key", "This PC's cloud key is no longer valid. It gets a new one at its next licence check-in.");
  return d;
}

function adminEmails(env) {
  return String(env.ADMIN_EMAILS || "").split(",").map((x) => x.trim().toLowerCase()).filter((x) => x.indexOf("@") > 0);
}

function isAdminEmail(env, email) {
  return adminEmails(env).indexOf(String(email || "").toLowerCase()) >= 0;
}

// Admin is either the ADMIN_TOKEN secret (admin-tools on a PC) or a Google sign-in whose verified
// email is in ADMIN_EMAILS (copydesk.mehrzad.pk/admin and the Android app). Returns who acted.
async function adminAuth(env, request) {
  const sent = bearer(request);
  const t = env.ADMIN_TOKEN || "";
  if (t.length >= 24 && safeEqual(sent, t)) return "admin";
  if (sent.startsWith("cds_")) {
    const s = await ownerAuth(env, request);
    if (isAdminEmail(env, s.email)) return s.email;
    fail(403, "not_admin", "This Google account is not a CopyDesk admin.");
  }
  if (t.length < 24 && !adminEmails(env).length) {
    fail(503, "admin_not_configured", "Set the ADMIN_TOKEN secret (24 characters or more) or ADMIN_EMAILS to use admin routes.");
  }
  fail(401, "not_admin", "Wrong admin token.");
}

async function newDesktopDevice(env, shopId, licenceId, name, appVersion) {
  const token = randomId("cdk_", 32);
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("UPDATE devices SET removed_at = ?, token_hash = NULL WHERE shop_id = ? AND kind = 'desktop' AND removed_at IS NULL AND (licence_id = ? OR licence_id IS NULL)")
      .bind(t, shopId, licenceId),
    env.DB.prepare("INSERT INTO devices(id, shop_id, licence_id, kind, name, token_hash, app_version, last_seen, created_at) VALUES (?, ?, ?, 'desktop', ?, ?, ?, ?, ?)")
      .bind(randomId("dev_"), shopId, licenceId, name || "Shop PC", await sha256hex(token), appVersion, t, t),
  ]);
  return token;
}

async function shopsForAccount(env, accountId, email) {
  // The admin (Mehrzad Technologies) sees every shop in owner mode; an owner sees their own.
  const all = email && isAdminEmail(env, email);
  const r = await env.DB.prepare(
    "SELECT s.id, s.name, s.city, s.plan, s.ledger_sync, " +
      "(SELECT valid_until FROM licences l WHERE l.shop_id = s.id AND l.status = 'active' ORDER BY valid_until DESC LIMIT 1) AS valid_until " +
      "FROM shops s WHERE " + (all ? "1 = 1" : "s.account_id = ?") + " ORDER BY s.name LIMIT 300"
  ).bind(...(all ? [] : [accountId])).all();
  return r.results.map((s) => ({ id: s.id, name: s.name, city: s.city, plan: s.plan, ledger_sync: !!s.ledger_sync, valid_until: s.valid_until }));
}

// ------------------------------------------------------------------ routes: owner

async function authGoogle(env, request) {
  await rateLimit(env, "auth:" + clientIp(request), 20, 60);
  const b = await body(request);
  const g = await verifyGoogleToken(env, b.id_token);
  const deviceName = str(b.device_name, "device_name", 60) || "Owner phone";
  const t = nowIso();
  let acc = await env.DB.prepare("SELECT * FROM accounts WHERE google_sub = ? OR email = ? ORDER BY google_sub IS NULL LIMIT 1")
    .bind(g.sub, g.email).first();
  if (!acc) {
    acc = { id: randomId("acc_"), email: g.email, name: g.name };
    await env.DB.prepare("INSERT INTO accounts(id, email, name, google_sub, created_at, last_login_at) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(acc.id, g.email, g.name, g.sub, t, t).run();
  } else {
    await env.DB.prepare("UPDATE accounts SET google_sub = ?, email = ?, name = CASE WHEN ? <> '' THEN ? ELSE name END, last_login_at = ? WHERE id = ?")
      .bind(g.sub, g.email, g.name, g.name, t, acc.id).run();
  }
  await env.DB.prepare("UPDATE shops SET account_id = ?, updated_at = ? WHERE lower(owner_email) = ? AND account_id IS NULL")
    .bind(acc.id, t, g.email).run();
  const token = randomId("cds_", 32);
  const expires = new Date(Date.now() + SESSION_DAYS * 86400 * 1000).toISOString();
  await env.DB.prepare("INSERT INTO sessions(id, token_hash, account_id, device_name, created_at, last_used_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)")
    .bind(randomId("ses_"), await sha256hex(token), acc.id, deviceName, t, t, expires).run();
  return json({
    token,
    expires_at: expires,
    account: { email: g.email, name: g.name || acc.name || "", is_admin: isAdminEmail(env, g.email) },
    shops: await shopsForAccount(env, acc.id, g.email),
  });
}

async function authLogout(env, request) {
  const s = await ownerAuth(env, request);
  await env.DB.prepare("DELETE FROM sessions WHERE id = ?").bind(s.id).run();
  return json({ ok: true });
}

async function ownerMe(env, request) {
  const s = await ownerAuth(env, request);
  return json({ account: { email: s.email, name: s.name, is_admin: isAdminEmail(env, s.email) }, shops: await shopsForAccount(env, s.account_id, s.email) });
}

async function ownedShop(env, s, shopId) {
  const shop = isAdminEmail(env, s.email)
    ? await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(shopId).first()
    : await env.DB.prepare("SELECT * FROM shops WHERE id = ? AND account_id = ?").bind(shopId, s.account_id).first();
  if (!shop) fail(404, "no_shop", "This shop is not on your account.");
  return shop;
}

async function ownerSnapshot(env, request, shopId, url) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  const day = url.searchParams.get("day") || todayIso();
  if (!isDay(day)) fail(400, "bad_request", "day must be YYYY-MM-DD");
  const db = env.DB;
  const [tot, latest, tokens, ledger, lic, devices, owners] = await db.batch([
    db.prepare("SELECT * FROM daily_totals WHERE shop_id = ? AND day = ?").bind(shop.id, day),
    db.prepare("SELECT day, udhaar_total, closed, counted, updated_at FROM daily_totals WHERE shop_id = ? ORDER BY day DESC LIMIT 1").bind(shop.id),
    db.prepare("SELECT token_no, time, services, total, paid, status FROM token_lines WHERE shop_id = ? AND day = ? ORDER BY token_no").bind(shop.id, day),
    db.prepare("SELECT display_name, balance, updated_at FROM ledger_sync WHERE shop_id = ? AND balance <> 0 ORDER BY balance DESC LIMIT 500").bind(shop.id),
    db.prepare("SELECT id, plan, valid_until, grace_days, status, last_checkin_at FROM licences WHERE shop_id = ? ORDER BY status = 'active' DESC, valid_until DESC LIMIT 1").bind(shop.id),
    db.prepare("SELECT id, kind, name, last_seen FROM devices WHERE shop_id = ? AND removed_at IS NULL ORDER BY kind, name").bind(shop.id),
    db.prepare("SELECT id, device_name, last_used_at FROM sessions WHERE account_id = ? AND expires_at > ? ORDER BY last_used_at DESC LIMIT 5").bind(s.account_id, nowIso()),
  ]);
  const t = tot.results[0];
  const last = latest.results[0];
  const totals = t ? {
    jobs: t.jobs, delivered: t.delivered, billed: t.billed, opening: t.opening, cash_in: t.cash_in, cash_out: t.cash_out,
    digital_in: t.digital_in, new_udhaar: t.new_udhaar, udhaar_received: t.udhaar_received, udhaar_total: t.udhaar_total,
    closed: !!t.closed, counted: t.counted,
  } : {
    jobs: 0, delivered: 0, billed: 0, opening: 0, cash_in: 0, cash_out: 0, digital_in: 0, new_udhaar: 0, udhaar_received: 0,
    udhaar_total: last ? last.udhaar_total : 0, closed: false, counted: null,
  };
  const l = lic.results[0];
  const devs = devices.results.map((d) => ({ id: d.id, kind: d.kind, name: d.name, last_seen: d.last_seen }));
  for (const o of owners.results) devs.push({ id: o.id, kind: "owner", name: o.device_name || "Owner phone", last_seen: o.last_used_at });
  return json({
    shop: { id: shop.id, name: shop.name, city: shop.city, plan: shop.plan, ledger_sync: !!shop.ledger_sync },
    day,
    has_data: !!t,
    totals,
    tokens: tokens.results,
    ledger: shop.ledger_sync ? ledger.results.map((r) => ({ name: r.display_name, balance: r.balance, updated_on: r.updated_at.slice(0, 10) })) : [],
    licence: l ? { plan: l.plan, valid_until: l.valid_until, grace_days: l.grace_days, status: l.status,
      state: licenceState(l.valid_until, l.grace_days, l.status), last_checkin_at: l.last_checkin_at } : null,
    devices: devs,
    synced_at: t ? t.updated_at : (last ? last.updated_at : null),
  });
}

async function ownerRemoveDevice(env, request, shopId, deviceId) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  let changed = 0;
  if (deviceId.startsWith("ses_")) {
    changed = (await env.DB.prepare("DELETE FROM sessions WHERE id = ? AND account_id = ?").bind(deviceId, s.account_id).run()).meta.changes;
  } else {
    changed = (await env.DB.prepare("UPDATE devices SET removed_at = ?, token_hash = NULL WHERE id = ? AND shop_id = ? AND removed_at IS NULL")
      .bind(nowIso(), deviceId, shop.id).run()).meta.changes;
  }
  if (!changed) fail(404, "no_device", "That device is not on this shop.");
  await audit(env, s.email, "device_removed", shop.id + " " + deviceId);
  return json({ ok: true });
}

// ------------------------------------------------------------------ routes: desktop

async function desktopActivate(env, request) {
  await rateLimit(env, "act:" + clientIp(request), 10, 60);
  const b = await body(request);
  const keyHash = await activationHash(normActivationKey(b.activation_key));
  const machine = normMachine(b.machine_code);
  const mh = await machineHash(machine);
  const appVersion = str(b.app_version, "app_version", 20);
  const lic = await env.DB.prepare("SELECT * FROM licences WHERE activation_key_hash = ?").bind(keyHash).first();
  if (!lic) fail(404, "bad_key", "This activation key was not found. Check it and try again.");
  if (lic.status !== "active") fail(403, "revoked", "This licence was stopped. Contact Mehrzad Technologies.");
  if (lic.machine_hash && lic.machine_hash !== mh) {
    fail(409, "used_elsewhere", "This key is already active on another PC. Ask Mehrzad Technologies for a PC transfer.");
  }
  const shop = await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(lic.shop_id).first();
  const t = nowIso();
  await env.DB.prepare("UPDATE licences SET machine_hash = ?, activated_at = COALESCE(activated_at, ?), last_checkin_at = ?, app_version = ?, updated_at = ? WHERE id = ?")
    .bind(mh, t, t, appVersion, t, lic.id).run();
  const signed = await signLicence(env, licenceBody(env, lic, shop, machine));
  const deviceKey = await newDesktopDevice(env, shop.id, lic.id, str(b.device_name, "device_name", 60), appVersion);
  await audit(env, "desktop", "activated", lic.id + " " + shop.id);
  return json({ status: "activated", licence: signed, code: await licenceCode(signed), device_key: deviceKey,
    shop: { id: shop.id, name: shop.name } });
}

async function desktopCheckin(env, request) {
  await rateLimit(env, "chk:" + clientIp(request), 30, 60);
  const b = await body(request);
  const machine = normMachine(b.machine_code);
  const mh = await machineHash(machine);
  const appVersion = str(b.app_version, "app_version", 20);
  const v = await verifyLicence(env, b.licence);
  if (v === "unknown_key") {
    return json({ status: "unknown", message: "This licence was signed by a key the cloud does not know. It keeps working offline." });
  }
  if (v !== "ok") fail(400, "bad_licence", "The licence sent is damaged or edited.");
  const lb = b.licence.body;
  if (normMachine(lb.machine_fingerprint) !== machine) fail(403, "wrong_pc", "This licence is for another PC.");
  const t = nowIso();
  let lic = null;
  if (lb.licence_id) {
    lic = await env.DB.prepare("SELECT * FROM licences WHERE id = ? AND shop_id = ?").bind(String(lb.licence_id), String(lb.shop_id)).first();
  } else {
    lic = await env.DB.prepare("SELECT * FROM licences WHERE shop_id = ? AND machine_hash = ? ORDER BY status = 'active' DESC, valid_until DESC LIMIT 1")
      .bind(String(lb.shop_id), mh).first();
  }
  if (!lic) {
    if (lb.licence_id) fail(404, "no_licence", "The cloud has no record of this licence.");
    // A licence signed offline with a trusted key: register it on its first check-in.
    let shop = await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(String(lb.shop_id)).first();
    if (!shop) {
      await env.DB.prepare("INSERT INTO shops(id, name, plan, created_at, updated_at) VALUES (?, ?, ?, ?, ?)")
        .bind(str(lb.shop_id, "shop_id", 40, true), str(lb.shop_name, "shop_name", 80), planOf(lb.plan), t, t).run();
    }
    const id = randomId("lic_");
    await env.DB.prepare(
      "INSERT INTO licences(id, shop_id, plan, modules, issued_on, valid_until, grace_days, machine_hash, status, key_id, activated_at, last_checkin_at, app_version, created_at, updated_at) " +
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)"
    ).bind(id, lb.shop_id, planOf(lb.plan), JSON.stringify(lb.modules), String(lb.issued_on), String(lb.valid_until),
      int(lb.grace_days, "grace_days", 0, 365), mh, String(lb.issuer_key_id), t, t, appVersion, t, t).run();
    const key = await newDesktopDevice(env, lb.shop_id, id, str(b.device_name, "device_name", 60), appVersion);
    await audit(env, "desktop", "registered_offline_licence", id + " " + lb.shop_id);
    return json({ status: "ok", registered: true, device_key: key, valid_until: lb.valid_until });
  }
  if (lic.status === "revoked") {
    return json({ status: "revoked", message: "This licence was stopped by Mehrzad Technologies. New jobs are locked; the ledger stays open." });
  }
  if (lic.machine_hash !== mh) {
    return json({ status: "revoked", message: "This licence has moved to another PC. Contact Mehrzad Technologies." });
  }
  await env.DB.prepare("UPDATE licences SET last_checkin_at = ?, app_version = ?, updated_at = ? WHERE id = ?").bind(t, appVersion, t, lic.id).run();
  // Make sure this PC has a working cloud key for daily totals.
  let deviceKey = null;
  const sent = bearer(request);
  const dev = sent ? await env.DB.prepare("SELECT id FROM devices WHERE token_hash = ? AND shop_id = ? AND removed_at IS NULL")
    .bind(await sha256hex(sent), lic.shop_id).first() : null;
  if (dev) {
    await env.DB.prepare("UPDATE devices SET last_seen = ?, app_version = ? WHERE id = ?").bind(t, appVersion, dev.id).run();
  } else {
    deviceKey = await newDesktopDevice(env, lic.shop_id, lic.id, str(b.device_name, "device_name", 60), appVersion);
  }
  const modules = JSON.parse(lic.modules);
  const same = lb.valid_until === lic.valid_until && lb.plan === lic.plan && Number(lb.grace_days) === lic.grace_days &&
    JSON.stringify(lb.modules) === JSON.stringify(modules);
  const out = { status: "ok", valid_until: lic.valid_until };
  if (deviceKey) out.device_key = deviceKey;
  if (!same) {
    const shop = await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(lic.shop_id).first();
    const signed = await signLicence(env, licenceBody(env, lic, shop, machine));
    out.status = "renewed";
    out.licence = signed;
    out.message = "Licence updated: " + lic.plan + " until " + lic.valid_until + ".";
  }
  return json(out);
}

function cleanTotals(t) {
  t = t || {};
  const n = (k) => int(t[k] === undefined ? 0 : t[k], k, -1e9, 1e9);
  return {
    jobs: int(t.jobs || 0, "jobs", 0, 100000), delivered: int(t.delivered || 0, "delivered", 0, 100000), billed: n("billed"),
    opening: n("opening"), cash_in: n("cash_in"), cash_out: n("cash_out"), digital_in: n("digital_in"),
    new_udhaar: n("new_udhaar"), udhaar_received: n("udhaar_received"), udhaar_total: n("udhaar_total"),
    closed: t.closed ? 1 : 0, counted: t.counted === null || t.counted === undefined ? null : n("counted"),
  };
}

function cleanToken(x) {
  if (!x || typeof x !== "object") fail(400, "bad_request", "Each token must be an object");
  const status = String(x.status || "waiting").toLowerCase();
  if (TOKEN_STATUSES.indexOf(status) < 0) fail(400, "bad_request", "Unknown token status");
  const time = str(x.time, "time", 5);
  return {
    token_no: int(x.token_no, "token_no", 0, 100000),
    time: /^\d{2}:\d{2}$/.test(time) ? time : "",
    services: str(x.services, "services", 200),
    total: int(x.total || 0, "total", -1e9, 1e9),
    paid: int(x.paid || 0, "paid", -1e9, 1e9),
    status,
  };
}

async function desktopSync(env, request) {
  const dev = await desktopAuth(env, request);
  const b = await body(request);
  const days = Array.isArray(b.days) ? b.days : [];
  if (days.length > MAX_DAYS_PER_SYNC) fail(400, "bad_request", "Send at most " + MAX_DAYS_PER_SYNC + " days at a time");
  const t = nowIso();
  const db = env.DB;
  const stmts = [];
  const saved = [];
  for (const d of days) {
    if (!d || !isDay(d.day)) fail(400, "bad_request", "Each day needs day as YYYY-MM-DD");
    if (d.day > addDays(todayIso(), 1)) fail(400, "bad_request", "A day in the future was sent");
    const x = cleanTotals(d.totals);
    stmts.push(db.prepare(
      "INSERT INTO daily_totals(shop_id, day, jobs, delivered, billed, opening, cash_in, cash_out, digital_in, new_udhaar, udhaar_received, udhaar_total, closed, counted, updated_at) " +
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(shop_id, day) DO UPDATE SET jobs = excluded.jobs, delivered = excluded.delivered, " +
        "billed = excluded.billed, opening = excluded.opening, cash_in = excluded.cash_in, cash_out = excluded.cash_out, digital_in = excluded.digital_in, " +
        "new_udhaar = excluded.new_udhaar, udhaar_received = excluded.udhaar_received, udhaar_total = excluded.udhaar_total, closed = excluded.closed, " +
        "counted = excluded.counted, updated_at = excluded.updated_at"
    ).bind(dev.shop_id, d.day, x.jobs, x.delivered, x.billed, x.opening, x.cash_in, x.cash_out, x.digital_in, x.new_udhaar,
      x.udhaar_received, x.udhaar_total, x.closed, x.counted, t));
    if (Array.isArray(d.tokens)) {
      if (d.tokens.length > MAX_TOKENS_PER_DAY) fail(400, "bad_request", "Too many tokens for one day");
      stmts.push(db.prepare("DELETE FROM token_lines WHERE shop_id = ? AND day = ?").bind(dev.shop_id, d.day));
      for (const raw of d.tokens) {
        const k = cleanToken(raw);
        stmts.push(db.prepare("INSERT OR REPLACE INTO token_lines(shop_id, day, token_no, time, services, total, paid, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
          .bind(dev.shop_id, d.day, k.token_no, k.time, k.services, k.total, k.paid, k.status));
      }
    }
    saved.push(d.day);
  }
  if (typeof b.ledger_sync === "boolean") {
    stmts.push(db.prepare("UPDATE shops SET ledger_sync = ?, updated_at = ? WHERE id = ?").bind(b.ledger_sync ? 1 : 0, t, dev.shop_id));
    if (!b.ledger_sync) {
      stmts.push(db.prepare("DELETE FROM ledger_sync WHERE shop_id = ?").bind(dev.shop_id));
    } else if (Array.isArray(b.ledger)) {
      if (b.ledger.length > MAX_LEDGER_ROWS) fail(400, "bad_request", "Too many ledger rows");
      stmts.push(db.prepare("DELETE FROM ledger_sync WHERE shop_id = ?").bind(dev.shop_id));
      for (const r of b.ledger) {
        if (!r || typeof r !== "object") fail(400, "bad_request", "Each ledger row must be an object");
        const name = str(r.name, "name", 60, true);
        stmts.push(db.prepare("INSERT OR REPLACE INTO ledger_sync(shop_id, display_name, balance, updated_at) VALUES (?, ?, ?, ?)")
          .bind(dev.shop_id, name, int(r.balance, "balance", -1e9, 1e9), t));
      }
    }
  }
  if (Array.isArray(b.capture_devices)) {
    for (const c of b.capture_devices.slice(0, 5)) {
      const name = str(c && c.name, "name", 60, true);
      const seen = c && typeof c.last_seen === "string" && !isNaN(Date.parse(c.last_seen)) ? new Date(c.last_seen).toISOString() : null;
      const existing = await db.prepare("SELECT id FROM devices WHERE shop_id = ? AND kind = 'capture' AND name = ? AND removed_at IS NULL").bind(dev.shop_id, name).first();
      if (existing) stmts.push(db.prepare("UPDATE devices SET last_seen = COALESCE(?, last_seen) WHERE id = ?").bind(seen, existing.id));
      else stmts.push(db.prepare("INSERT INTO devices(id, shop_id, kind, name, last_seen, created_at) VALUES (?, ?, 'capture', ?, ?, ?)").bind(randomId("dev_"), dev.shop_id, name, seen, t));
    }
  }
  stmts.push(db.prepare("UPDATE devices SET last_seen = ? WHERE id = ?").bind(t, dev.id));
  for (let i = 0; i < stmts.length; i += 400) await db.batch(stmts.slice(i, i + 400));
  return json({ ok: true, saved, shop_id: dev.shop_id });
}

// ------------------------------------------------------------------ routes: admin (Mehrzad Technologies)

async function adminUpsertShop(env, request) {
  const actor = await adminAuth(env, request);
  const b = await body(request);
  const t = nowIso();
  const name = str(b.name, "name", 80, true);
  const city = str(b.city, "city", 40);
  const email = str(b.owner_email, "owner_email", 120).toLowerCase();
  if (email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) fail(400, "bad_request", "owner_email is not valid");
  let id = str(b.id, "id", 40).toUpperCase();
  if (id && !/^[A-Z0-9-]{3,40}$/.test(id)) fail(400, "bad_request", "id may have letters, numbers and dashes");
  if (!id) {
    const prefix = (city.replace(/[^A-Za-z]/g, "").slice(0, 3) || "SHP").toUpperCase();
    const n = await env.DB.prepare("SELECT COUNT(*) AS n FROM shops WHERE id LIKE ?").bind(prefix + "-%").first();
    id = prefix + "-" + String((n ? n.n : 0) + 1).padStart(4, "0");
  }
  const acc = email ? await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(email).first() : null;
  await env.DB.prepare(
    "INSERT INTO shops(id, name, city, area_type, plan, owner_email, account_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) " +
      "ON CONFLICT(id) DO UPDATE SET name = excluded.name, city = excluded.city, area_type = excluded.area_type, plan = excluded.plan, " +
      "owner_email = excluded.owner_email, account_id = COALESCE(excluded.account_id, CASE WHEN shops.owner_email = excluded.owner_email THEN shops.account_id ELSE NULL END), updated_at = excluded.updated_at"
  ).bind(id, name, city, str(b.area_type, "area_type", 20), planOf(b.plan), email, acc ? acc.id : null, t, t).run();
  await audit(env, actor, "shop_saved", id);
  return json({ shop: await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(id).first() });
}

async function adminListShops(env, request) {
  const actor = await adminAuth(env, request);
  const r = await env.DB.prepare(
    "SELECT s.id, s.name, s.city, s.plan, s.owner_email, s.account_id IS NOT NULL AS owner_linked, l.id AS licence_id, l.valid_until, l.status, " +
      "l.machine_hash IS NOT NULL AS activated, l.last_checkin_at FROM shops s LEFT JOIN licences l ON l.shop_id = s.id ORDER BY s.id, l.valid_until DESC"
  ).all();
  return json({ shops: r.results });
}

function untilFrom(b, base) {
  if (b.valid_until) {
    if (!isDay(b.valid_until)) fail(400, "bad_request", "valid_until must be YYYY-MM-DD");
    return b.valid_until;
  }
  if (b.days) return addDays(base, int(b.days, "days", 1, 3700));
  return addMonths(base, int(b.months || 12, "months", 1, 120));
}

async function adminCreateLicence(env, request) {
  const actor = await adminAuth(env, request);
  const b = await body(request);
  const shop = await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(str(b.shop_id, "shop_id", 40, true).toUpperCase()).first();
  if (!shop) fail(404, "no_shop", "Create the shop first.");
  const plan = planOf(b.plan || shop.plan);
  const t = nowIso();
  const id = randomId("lic_");
  const key = newActivationKey();
  const until = untilFrom(b, todayIso());
  await env.DB.batch([
    env.DB.prepare(
      "INSERT INTO licences(id, shop_id, plan, modules, issued_on, valid_until, grace_days, activation_key_hash, status, key_id, created_at, updated_at) " +
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)"
    ).bind(id, shop.id, plan, JSON.stringify(PLANS[plan]), todayIso(), until, int(b.grace_days === undefined ? 15 : b.grace_days, "grace_days", 0, 90),
      await activationHash(normActivationKey(key)), keyId(env), t, t),
    env.DB.prepare("UPDATE shops SET plan = ?, updated_at = ? WHERE id = ?").bind(plan, t, shop.id),
  ]);
  await audit(env, actor, "licence_created", id + " " + shop.id + " " + plan + " until " + until);
  return json({ licence_id: id, shop_id: shop.id, plan, valid_until: until, activation_key: key,
    note: "Give this key to the shop once. Only a hash is kept, so it cannot be shown again." });
}

async function licenceById(env, id) {
  const lic = await env.DB.prepare("SELECT * FROM licences WHERE id = ?").bind(id).first();
  if (!lic) fail(404, "no_licence", "No licence with that id.");
  return lic;
}

async function adminRenew(env, request, id) {
  const actor = await adminAuth(env, request);
  const lic = await licenceById(env, id);
  const b = await body(request);
  const base = lic.valid_until > todayIso() ? lic.valid_until : todayIso();
  const until = untilFrom(b, base);
  const plan = planOf(b.plan || lic.plan);
  const grace = b.grace_days === undefined ? lic.grace_days : int(b.grace_days, "grace_days", 0, 90);
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("UPDATE licences SET valid_until = ?, plan = ?, modules = ?, grace_days = ?, status = 'active', updated_at = ? WHERE id = ?")
      .bind(until, plan, JSON.stringify(PLANS[plan]), grace, t, id),
    env.DB.prepare("UPDATE shops SET plan = ?, updated_at = ? WHERE id = ?").bind(plan, t, lic.shop_id),
  ]);
  await audit(env, actor, "licence_renewed", id + " " + plan + " until " + until);
  return json({ licence_id: id, plan, valid_until: until, note: "The PC picks this up at its next check-in." });
}

async function adminRevoke(env, request, id) {
  const actor = await adminAuth(env, request);
  await licenceById(env, id);
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("UPDATE licences SET status = 'revoked', updated_at = ? WHERE id = ?").bind(t, id),
    env.DB.prepare("UPDATE devices SET removed_at = ?, token_hash = NULL WHERE licence_id = ? AND removed_at IS NULL").bind(t, id),
  ]);
  await audit(env, actor, "licence_revoked", id);
  return json({ licence_id: id, status: "revoked" });
}

async function adminTransfer(env, request, id) {
  const actor = await adminAuth(env, request);
  const lic = await licenceById(env, id);
  const key = newActivationKey();
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("UPDATE licences SET machine_hash = NULL, activation_key_hash = ?, transfers = transfers + 1, status = 'active', updated_at = ? WHERE id = ?")
      .bind(await activationHash(normActivationKey(key)), t, id),
    env.DB.prepare("UPDATE devices SET removed_at = ?, token_hash = NULL WHERE licence_id = ? AND kind = 'desktop' AND removed_at IS NULL").bind(t, id),
  ]);
  await audit(env, actor, "licence_transfer", id + " transfers " + (lic.transfers + 1));
  return json({ licence_id: id, activation_key: key, transfers: lic.transfers + 1,
    note: "The old PC is locked at its next check-in. Activate the new PC with this key." });
}

// ------------------------------------------------------------------ routes: website account (owner)

const DEFAULT_PAY_DETAILS = "Ask Mehrzad Technologies on WhatsApp for the JazzCash, Easypaisa or bank account details.";

// Prices and payment details saved from the admin page win over the Worker variables.
async function setting(env, key) {
  try {
    const r = await env.DB.prepare("SELECT value FROM settings WHERE key = ?").bind(key).first();
    return r ? r.value : null;
  } catch (e) {
    return null; // table not made yet
  }
}

async function packagesNow(env) {
  const v = await setting(env, "packages");
  return packages(v ? { PACKAGES: v } : env);
}

async function paymentDetailsNow(env) {
  return (await setting(env, "payment_details")) || env.PAYMENT_DETAILS || DEFAULT_PAY_DETAILS;
}

async function publicPlans(env) {
  return json({
    currency: "PKR",
    trial_days: TRIAL_DAYS,
    packages: (await packagesNow(env)).map((k) => ({ ...k, modules: PLANS[k.plan] })),
    payment_methods: PAY_METHODS,
    payment_details: await paymentDetailsNow(env),
  });
}

async function adminSavePlans(env, request) {
  const actor = await adminAuth(env, request);
  const b = await body(request);
  const t = nowIso();
  const stmts = [];
  if (b.packages !== undefined) {
    if (!Array.isArray(b.packages) || !b.packages.length || b.packages.length > 6) fail(400, "bad_request", "Send 1 to 6 packages.");
    const clean = b.packages.map((k) => {
      if (!k || typeof k !== "object") fail(400, "bad_request", "Each package must be an object.");
      const id = String(k.id || "").toLowerCase();
      if (!/^[a-z0-9_-]{2,20}$/.test(id)) fail(400, "bad_request", "A package id may have 2 to 20 small letters, numbers, - or _.");
      const out = { id, name: str(k.name, "Package name", 30, true), plan: planOf(k.plan),
        month: int(k.month || 0, "month price", 0, 10000000), quarter: int(k.quarter || 0, "3-month price", 0, 10000000),
        year: int(k.year || 0, "year price", 0, 10000000) };
      if (!out.month && !out.quarter && !out.year) fail(400, "bad_request", out.name + " needs at least one price.");
      return out;
    });
    if (new Set(clean.map((k) => k.id)).size !== clean.length) fail(400, "bad_request", "Two packages have the same id.");
    stmts.push(env.DB.prepare("INSERT INTO settings(key, value, updated_at) VALUES ('packages', ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at")
      .bind(JSON.stringify(clean), t));
  }
  if (b.payment_details !== undefined) {
    const d = String(b.payment_details || "").replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, " ").trim().slice(0, 600);
    stmts.push(d
      ? env.DB.prepare("INSERT INTO settings(key, value, updated_at) VALUES ('payment_details', ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at").bind(d, t)
      : env.DB.prepare("DELETE FROM settings WHERE key = 'payment_details'"));
  }
  if (!stmts.length) fail(400, "bad_request", "Nothing to save.");
  await env.DB.batch(stmts);
  await audit(env, actor, "plans_saved", b.packages !== undefined ? "packages" : "payment details");
  return publicPlans(env);
}

async function adminOverview(env, request) {
  const actor = await adminAuth(env, request);
  const db = env.DB;
  const [shops, active, pending, accounts, recent] = await db.batch([
    db.prepare("SELECT COUNT(*) AS n FROM shops"),
    db.prepare("SELECT COUNT(*) AS n FROM licences WHERE status = 'active' AND valid_until >= ?").bind(todayIso()),
    db.prepare("SELECT COUNT(*) AS n FROM orders WHERE status = 'pending'"),
    db.prepare("SELECT COUNT(*) AS n FROM accounts"),
    db.prepare("SELECT at, actor, action, detail FROM audit ORDER BY id DESC LIMIT 15"),
  ]);
  return json({ you: actor, shops: shops.results[0].n, active_licences: active.results[0].n, pending_orders: pending.results[0].n,
    accounts: accounts.results[0].n, recent: recent.results });
}

async function portalShop(env, shop) {
  const db = env.DB;
  const [lic, orders] = await db.batch([
    db.prepare("SELECT id, plan, valid_until, grace_days, status, machine_hash IS NOT NULL AS activated, activation_key_hash IS NOT NULL AS has_key, last_checkin_at FROM licences WHERE shop_id = ? ORDER BY status = 'active' DESC, valid_until DESC LIMIT 1").bind(shop.id),
    db.prepare("SELECT id, package, plan, period, amount, method, reference, status, note, created_at, decided_at FROM orders WHERE shop_id = ? ORDER BY created_at DESC LIMIT 10").bind(shop.id),
  ]);
  const l = lic.results[0];
  return {
    id: shop.id, name: shop.name, city: shop.city, area_type: shop.area_type, plan: shop.plan,
    licence: l ? { id: l.id, plan: l.plan, valid_until: l.valid_until, status: l.status, state: licenceState(l.valid_until, l.grace_days, l.status),
      activated: !!l.activated, last_checkin_at: l.last_checkin_at } : null,
    orders: orders.results,
  };
}

async function ownerPortal(env, request) {
  const s = await ownerAuth(env, request);
  const shops = (await env.DB.prepare("SELECT * FROM shops WHERE account_id = ? ORDER BY created_at").bind(s.account_id).all()).results;
  const out = [];
  for (const shop of shops) out.push(await portalShop(env, shop));
  const acc = await env.DB.prepare("SELECT trial_used_at FROM accounts WHERE id = ?").bind(s.account_id).first();
  return json({ account: { email: s.email, name: s.name, is_admin: isAdminEmail(env, s.email) }, trial_available: !(acc && acc.trial_used_at), shops: out });
}

async function ownerCreateShop(env, request) {
  const s = await ownerAuth(env, request);
  await rateLimit(env, "shop:" + s.account_id, 5, 3600);
  const b = await body(request);
  const n = await env.DB.prepare("SELECT COUNT(*) AS n FROM shops WHERE account_id = ?").bind(s.account_id).first();
  if (n && n.n >= MAX_SHOPS_PER_ACCOUNT) fail(409, "too_many_shops", "This account already has " + MAX_SHOPS_PER_ACCOUNT + " shops. Contact Mehrzad Technologies for more.");
  const name = str(b.name, "Shop name", 80, true);
  const city = str(b.city, "City", 40, true);
  const area = str(b.area_type, "area_type", 20) || "urban";
  if (["urban", "town", "village"].indexOf(area) < 0) fail(400, "bad_request", "area_type must be urban, town or village");
  const prefix = (city.replace(/[^A-Za-z]/g, "").slice(0, 3) || "SHP").toUpperCase();
  const c = await env.DB.prepare("SELECT COUNT(*) AS n FROM shops WHERE id LIKE ?").bind(prefix + "-%").first();
  let num = (c ? c.n : 0) + 1;
  let id = prefix + "-" + String(num).padStart(4, "0");
  while (await env.DB.prepare("SELECT 1 FROM shops WHERE id = ?").bind(id).first()) {
    num += 1;
    id = prefix + "-" + String(num).padStart(4, "0");
  }
  const t = nowIso();
  await env.DB.prepare("INSERT INTO shops(id, name, city, area_type, plan, owner_email, account_id, created_at, updated_at) VALUES (?, ?, ?, ?, 'counter', ?, ?, ?, ?)")
    .bind(id, name, city, area, s.email, s.account_id, t, t).run();
  await audit(env, s.email, "shop_created_on_website", id);
  return json({ shop: await portalShop(env, await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(id).first()) });
}

async function ownerStartTrial(env, request, shopId) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  const used = await env.DB.prepare("SELECT trial_used_at FROM accounts WHERE id = ?").bind(s.account_id).first();
  if (used && used.trial_used_at) fail(409, "trial_used", "The free trial was already used on this account. Choose a package to continue.");
  const active = await env.DB.prepare("SELECT id FROM licences WHERE shop_id = ? AND status = 'active'").bind(shop.id).first();
  if (active) fail(409, "has_licence", "This shop already has a licence.");
  const t = nowIso();
  const id = randomId("lic_");
  const key = newActivationKey();
  await env.DB.prepare(
    "INSERT INTO licences(id, shop_id, plan, modules, issued_on, valid_until, grace_days, activation_key_hash, status, key_id, created_at, updated_at) VALUES (?, ?, 'trial', ?, ?, ?, 0, ?, 'active', ?, ?, ?)"
  ).bind(id, shop.id, JSON.stringify(PLANS.trial), todayIso(), addDays(todayIso(), TRIAL_DAYS), await activationHash(normActivationKey(key)), keyId(env), t, t).run();
  await env.DB.prepare("UPDATE accounts SET trial_used_at = ? WHERE id = ?").bind(t, s.account_id).run();
  await audit(env, s.email, "trial_started", id + " " + shop.id);
  return json({ licence_id: id, plan: "trial", valid_until: addDays(todayIso(), TRIAL_DAYS), activation_key: key });
}

async function ownerNewKey(env, request, shopId) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  await rateLimit(env, "key:" + s.account_id, 10, 3600);
  const lic = await env.DB.prepare("SELECT * FROM licences WHERE shop_id = ? AND status = 'active' ORDER BY valid_until DESC LIMIT 1").bind(shop.id).first();
  if (!lic) fail(404, "no_licence", "This shop has no licence yet. Start the free trial or choose a package.");
  if (lic.machine_hash) fail(409, "already_active", "CopyDesk is already activated on a PC with this licence. For a PC change, contact Mehrzad Technologies.");
  const key = newActivationKey();
  await env.DB.prepare("UPDATE licences SET activation_key_hash = ?, updated_at = ? WHERE id = ?").bind(await activationHash(normActivationKey(key)), nowIso(), lic.id).run();
  await audit(env, s.email, "activation_key_made", lic.id);
  return json({ licence_id: lic.id, plan: lic.plan, valid_until: lic.valid_until, activation_key: key });
}

async function ownerPlaceOrder(env, request, shopId) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  await rateLimit(env, "order:" + s.account_id, 10, 3600);
  const b = await body(request);
  const pkg = (await packagesNow(env)).find((k) => k.id === String(b.package || b.plan || ""));
  if (!pkg) fail(400, "bad_request", "Choose one of the packages shown.");
  const period = String(b.period || "");
  if (!PERIOD_MONTHS[period] || !pkg[period]) fail(400, "bad_request", "Choose a period this package offers.");
  const amount = pkg[period];
  const method = String(b.method || "").toLowerCase();
  if (PAY_METHODS.indexOf(method) < 0) fail(400, "bad_request", "Choose how you paid: " + PAY_METHODS.join(", "));
  const reference = str(b.reference, "Payment reference", 60, true);
  if (reference.length < 4) fail(400, "bad_request", "Type the transaction ID or reference from your payment.");
  const pending = await env.DB.prepare("SELECT COUNT(*) AS n FROM orders WHERE shop_id = ? AND status = 'pending'").bind(shop.id).first();
  if (pending && pending.n >= 3) fail(409, "too_many_pending", "This shop already has payments waiting for a check.");
  const id = randomId("ord_");
  await env.DB.prepare("INSERT INTO orders(id, shop_id, account_id, package, plan, period, amount, method, reference, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)")
    .bind(id, shop.id, s.account_id, pkg.name, pkg.plan, period, amount, method, reference, nowIso()).run();
  await audit(env, s.email, "order_placed", id + " " + shop.id + " " + pkg.id + "/" + period);
  return json({ order: { id, package: pkg.name, plan: pkg.plan, period, amount, method, reference, status: "pending" },
    message: "Thanks. Mehrzad Technologies checks the payment and turns on the package, usually the same day." });
}

async function adminListOrders(env, request, url) {
  const actor = await adminAuth(env, request);
  const status = url.searchParams.get("status") || "pending";
  const r = await env.DB.prepare(
    "SELECT o.*, s.name AS shop_name, s.city, a.email FROM orders o JOIN shops s ON s.id = o.shop_id JOIN accounts a ON a.id = o.account_id WHERE o.status = ? ORDER BY o.created_at"
  ).bind(status).all();
  return json({ orders: r.results });
}

async function adminDecideOrder(env, request, id, approve) {
  const actor = await adminAuth(env, request);
  const b = await body(request);
  const o = await env.DB.prepare("SELECT * FROM orders WHERE id = ?").bind(id).first();
  if (!o) fail(404, "no_order", "No order with that id.");
  if (o.status !== "pending") fail(409, "decided", "This order was already " + o.status + ".");
  const t = nowIso();
  if (!approve) {
    await env.DB.prepare("UPDATE orders SET status = 'rejected', note = ?, decided_at = ? WHERE id = ?").bind(str(b.note, "note", 200), t, id).run();
    await audit(env, actor, "order_rejected", id);
    return json({ order_id: id, status: "rejected" });
  }
  const months = PERIOD_MONTHS[o.period] || 12;
  const lic = await env.DB.prepare("SELECT * FROM licences WHERE shop_id = ? AND status = 'active' ORDER BY valid_until DESC LIMIT 1").bind(o.shop_id).first();
  let licenceId, until;
  if (lic) {
    const base = lic.plan !== "trial" && lic.valid_until > todayIso() ? lic.valid_until : todayIso();
    until = addMonths(base, months);
    licenceId = lic.id;
    await env.DB.prepare("UPDATE licences SET plan = ?, modules = ?, valid_until = ?, grace_days = 15, updated_at = ? WHERE id = ?")
      .bind(o.plan, JSON.stringify(PLANS[o.plan]), until, t, lic.id).run();
  } else {
    until = addMonths(todayIso(), months);
    licenceId = randomId("lic_");
    await env.DB.prepare(
      "INSERT INTO licences(id, shop_id, plan, modules, issued_on, valid_until, grace_days, status, key_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 15, 'active', ?, ?, ?)"
    ).bind(licenceId, o.shop_id, o.plan, JSON.stringify(PLANS[o.plan]), todayIso(), until, keyId(env), t, t).run();
  }
  await env.DB.batch([
    env.DB.prepare("UPDATE orders SET status = 'approved', note = ?, licence_id = ?, decided_at = ? WHERE id = ?").bind(str(b.note, "note", 200), licenceId, t, id),
    env.DB.prepare("UPDATE shops SET plan = ?, updated_at = ? WHERE id = ?").bind(o.plan, t, o.shop_id),
  ]);
  await audit(env, actor, "order_approved", id + " " + licenceId + " until " + until);
  return json({ order_id: id, status: "approved", licence_id: licenceId, plan: o.plan, valid_until: until,
    note: lic && lic.machine_hash ? "The shop PC picks this up at its next check-in." : "The owner gets the activation key on the website (My account)." });
}

// ------------------------------------------------------------------ router

function corsHeaders(request) {
  const o = request.headers.get("origin");
  if (!o || CORS_ORIGINS.indexOf(o) < 0) return null;
  return { "access-control-allow-origin": o, "access-control-allow-methods": "GET, POST, DELETE, OPTIONS",
    "access-control-allow-headers": "authorization, content-type", "access-control-max-age": "86400", vary: "origin" };
}

async function route(request, env, url) {
  const p = url.pathname.replace(/\/+$/, "") || "/";
  const m = request.method;
  let x;
  if (p === "/" || p === "/v1" || p === "/v1/health") {
    const db = await env.DB.prepare("SELECT COUNT(*) AS n FROM shops").first().then(() => true, () => false);
    const google = String(env.GOOGLE_CLIENT_IDS || "").indexOf(".apps.googleusercontent.com") > 0;
    return json({ ok: db, service: "copydesk-api", version: VERSION, time: nowIso(), today: todayIso(), database: db,
      licence_signing: !!env.LICENCE_SIGNING_KEY, google_sign_in: google, admin: (env.ADMIN_TOKEN || "").length >= 24,
      admin_google: adminEmails(env).length > 0 }, db ? 200 : 503);
  }
  if (p === "/v1/licence-keys" && m === "GET") return json({ signing_key_id: keyId(env), keys: trustedKeys(env) });
  if (p === "/v1/plans" && m === "GET") return publicPlans(env);
  if (p === "/v1/admin/plans" && m === "POST") return adminSavePlans(env, request);
  if (p === "/v1/admin/overview" && m === "GET") return adminOverview(env, request);
  if (p === "/v1/owner/portal" && m === "GET") return ownerPortal(env, request);
  if (p === "/v1/owner/shops" && m === "POST") return ownerCreateShop(env, request);
  if ((x = /^\/v1\/owner\/shops\/([A-Za-z0-9-]+)\/(trial|activation-key|orders)$/.exec(p)) && m === "POST") {
    if (x[2] === "trial") return ownerStartTrial(env, request, x[1]);
    if (x[2] === "activation-key") return ownerNewKey(env, request, x[1]);
    return ownerPlaceOrder(env, request, x[1]);
  }
  if (p === "/v1/admin/orders" && m === "GET") return adminListOrders(env, request, url);
  if ((x = /^\/v1\/admin\/orders\/([A-Za-z0-9_-]+)\/(approve|reject)$/.exec(p)) && m === "POST") return adminDecideOrder(env, request, x[1], x[2] === "approve");
  if (p === "/v1/auth/google" && m === "POST") return authGoogle(env, request);
  if (p === "/v1/auth/logout" && m === "POST") return authLogout(env, request);
  if (p === "/v1/owner/me" && m === "GET") return ownerMe(env, request);
  if ((x = /^\/v1\/owner\/shops\/([A-Za-z0-9-]+)\/snapshot$/.exec(p)) && m === "GET") return ownerSnapshot(env, request, x[1], url);
  if ((x = /^\/v1\/owner\/shops\/([A-Za-z0-9-]+)\/devices\/([A-Za-z0-9_-]+)$/.exec(p)) && m === "DELETE") return ownerRemoveDevice(env, request, x[1], x[2]);
  if (p === "/v1/desktop/activate" && m === "POST") return desktopActivate(env, request);
  if (p === "/v1/desktop/checkin" && m === "POST") return desktopCheckin(env, request);
  if (p === "/v1/desktop/sync" && m === "POST") return desktopSync(env, request);
  if (p === "/v1/admin/shops" && m === "POST") return adminUpsertShop(env, request);
  if (p === "/v1/admin/shops" && m === "GET") return adminListShops(env, request);
  if (p === "/v1/admin/licences" && m === "POST") return adminCreateLicence(env, request);
  if ((x = /^\/v1\/admin\/licences\/([A-Za-z0-9_-]+)\/(renew|revoke|transfer)$/.exec(p)) && m === "POST") {
    if (x[2] === "renew") return adminRenew(env, request, x[1]);
    if (x[2] === "revoke") return adminRevoke(env, request, x[1]);
    return adminTransfer(env, request, x[1]);
  }
  fail(404, "not_found", "No such route.");
}

async function cleanup(env) {
  const cutoff = addDays(todayIso(), -60);
  await env.DB.batch([
    env.DB.prepare("DELETE FROM token_lines WHERE day < ?").bind(cutoff),
    env.DB.prepare("DELETE FROM sessions WHERE expires_at < ?").bind(nowIso()),
    env.DB.prepare("DELETE FROM rate_limits WHERE window_start < ?").bind(Math.floor(Date.now() / 1000) - 86400),
  ]);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const cors = corsHeaders(request);
    if (request.method === "OPTIONS") return new Response(null, { status: cors ? 204 : 403, headers: cors || {} });
    let res;
    try {
      res = await route(request, env, url);
    } catch (e) {
      if (e instanceof ApiError) {
        res = json({ error: { code: e.code, message: e.message } }, e.status);
      } else {
        console.error("copydesk-api error", e && e.stack ? e.stack : String(e));
        res = json({ error: { code: "server", message: "Something went wrong on the server. Try again." } }, 500);
      }
    }
    if (cors) for (const k in cors) res.headers.set(k, cors[k]);
    return res;
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(cleanup(env));
  },
};

