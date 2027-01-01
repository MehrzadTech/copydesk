// CopyDesk cloud API (Cloudflare Worker + D1). Map: docs/BACKEND_ARCHITECTURE.md.
// One module with no imports, so it can be uploaded as it is.
// The cloud never stores scans, photos, ID numbers, form values or customer phone numbers.

const VERSION = "0.6.0";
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
// A package covers one PC; extra_* is the price of each further PC in the same shop for that period.
const DEFAULT_PACKAGES = [{ id: "basic", name: "Basic", plan: "counter", month: 3000, quarter: 8500, year: 30000,
  extra_month: 1000, extra_quarter: 2800, extra_year: 10000 }];
const MAX_PCS = 20;
// A cloud licence needs one online check-in in this many days (the PC's clock can't be trusted alone).
const MAX_OFFLINE_DAYS = 30;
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
    extra_month: Math.max(0, Math.round(Number(k.extra_month) || 0)),
    extra_quarter: Math.max(0, Math.round(Number(k.extra_quarter) || 0)),
    extra_year: Math.max(0, Math.round(Number(k.extra_year) || 0)),
  }));
}

// Price of a package for a period and a number of PCs. Returns 0 when that isn't offered.
function priceFor(pkg, period, pcs) {
  const base = pkg[period] || 0;
  if (!base) return 0;
  if (pcs <= 1) return base;
  const extra = pkg["extra_" + period] || 0;
  return extra ? base + (pcs - 1) * extra : 0;
}
const TRIAL_DAYS = 14;
// Licence timing (admin can change both on /admin): warn this many days before the end, then keep
// working this many days after it with a renew warning.
const DEFAULT_RULES = { grace_days: 3, warn_days: 5 };
// PBKDF2 rounds. Kept low enough for the Workers free plan's CPU limit per request; each hash stores its
// own count, and a sign-in moves an older hash up to this number.
const PW_ITER = 25000;
const SITE_URL = "https://copydesk.mehrzad.pk";
const SUPPORT_EMAIL = "copydesk@mehrzad.pk";
const SUPPORT_WHATSAPP = "923336366291";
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

/** When a shop day begins, as a stored UTC time: midnight in Karachi is 19:00 UTC the evening before. */
function dayStart(day) {
  return new Date(day + "T00:00:00+05:00").toISOString().replace(/\.\d{3}Z$/, "Z");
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

// Key log: every key issued and every PC activated or freed, for the admin's records.
async function logKey(env, actor, kind, shopId, licenceId, pcs, pc, note) {
  await env.DB.prepare("INSERT INTO key_log(at, actor, kind, shop_id, licence_id, pcs, pc, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
    .bind(nowIso(), actor, kind, shopId || "", licenceId || "", pcs || 1, pc || "", (note || "").slice(0, 200)).run();
}

// ------------------------------------------------------------------ passwords and email links

async function hashPassword(pw) {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const key = await crypto.subtle.importKey("raw", ENC.encode(pw), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: PW_ITER }, key, 256);
  return "pbkdf2$" + PW_ITER + "$" + b64(salt) + "$" + b64(bits);
}

async function checkPassword(pw, stored) {
  const parts = String(stored || "").split("$");
  if (parts.length !== 4 || parts[0] !== "pbkdf2") return false;
  const key = await crypto.subtle.importKey("raw", ENC.encode(pw), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: unb64(parts[2]), iterations: Number(parts[1]) }, key, 256);
  return safeEqual(b64(bits), parts[3]);
}

function cleanEmail(v) {
  const e = String(v || "").trim().toLowerCase();
  if (e.length > 120 || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(e)) fail(400, "bad_email", "Type a valid email address.");
  return e;
}

function cleanPassword(v) {
  const pw = String(v || "");
  if (pw.length < 8) fail(400, "weak_password", "Use a password of at least 8 characters.");
  if (pw.length > 200) fail(400, "bad_request", "That password is too long.");
  return pw;
}

function mailReady(env) {
  return !!env.RESEND_API_KEY || env.MAIL_TEST_CAPTURE === "1";
}

// Sends one email through Resend's HTTP API (free tier), from MAIL_FROM.
async function sendMail(env, to, subject, text) {
  if (env.MAIL_TEST_CAPTURE === "1") {
    await env.DB.prepare("INSERT INTO settings(key, value, updated_at) VALUES ('test_last_mail', ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at")
      .bind(JSON.stringify({ to, subject, text }), nowIso()).run();
    return;
  }
  if (!env.RESEND_API_KEY) fail(503, "mail_not_configured", "Email sending isn't set up yet. Sign in with Google, or contact Mehrzad Technologies.");
  const r = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: { authorization: "Bearer " + env.RESEND_API_KEY, "content-type": "application/json" },
    body: JSON.stringify({ from: env.MAIL_FROM || "CopyDesk <no-reply@mehrzad.pk>", to: [to], reply_to: env.MAIL_REPLY_TO || SUPPORT_EMAIL, subject, text }),
  });
  if (!r.ok) {
    console.error("mail failed", r.status, await r.text());
    fail(502, "mail_failed", "The email could not be sent just now. Try again in a few minutes.");
  }
}

async function newAuthToken(env, accountId, kind, minutes) {
  const token = randomId("", 24);
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("DELETE FROM auth_tokens WHERE account_id = ? AND kind = ? AND used_at IS NULL").bind(accountId, kind),
    env.DB.prepare("INSERT INTO auth_tokens(token_hash, account_id, kind, expires_at, created_at) VALUES (?, ?, ?, ?, ?)")
      .bind(await sha256hex("copydesk-link|" + token), accountId, kind, new Date(Date.now() + minutes * 60000).toISOString(), t),
  ]);
  return token;
}

async function useAuthToken(env, token, kind) {
  const h = await sha256hex("copydesk-link|" + String(token || ""));
  const row = await env.DB.prepare("SELECT * FROM auth_tokens WHERE token_hash = ? AND kind = ?").bind(h, kind).first();
  if (!row || row.used_at || row.expires_at < new Date().toISOString()) {
    fail(400, "link_expired", "This link has expired or was already used. Ask for a new one.");
  }
  await env.DB.prepare("UPDATE auth_tokens SET used_at = ? WHERE token_hash = ?").bind(nowIso(), h).run();
  return row.account_id;
}

async function sendVerifyMail(env, acc) {
  const token = await newAuthToken(env, acc.id, "verify", 60 * 48);
  await sendMail(env, acc.email, "Confirm your email for CopyDesk",
    "Assalam o Alaikum,\n\nPlease confirm this email address for your CopyDesk account:\n\n" + (env.SITE_URL || SITE_URL) +
      "/account/verify/?t=" + token + "\n\nThe link works for 48 hours. If you didn't make a CopyDesk account, ignore this email.\n\nMehrzad Technologies");
}

async function rules(env) {
  const v = await setting(env, "licence_rules");
  const out = { ...DEFAULT_RULES };
  if (v) {
    try {
      const r = JSON.parse(v);
      if (Number.isInteger(r.grace_days)) out.grace_days = r.grace_days;
      if (Number.isInteger(r.warn_days)) out.warn_days = r.warn_days;
    } catch (e) {
      // keep the defaults
    }
  }
  return out;
}

function daysLeft(validUntil) {
  return Math.round((Date.parse(validUntil + "T00:00:00Z") - Date.parse(todayIso() + "T00:00:00Z")) / 86400000);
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

// Activation keys are kept encrypted (AES-GCM, key derived from the signing secret) so the shop's
// own Google account can see its key again on My account and in the owner app. Only a hash is used
// to look a key up.
let vaultCache = null;

async function vaultKey(env) {
  if (!env.LICENCE_SIGNING_KEY) return null;
  if (!vaultCache || vaultCache.src !== env.LICENCE_SIGNING_KEY) {
    const raw = await crypto.subtle.digest("SHA-256", ENC.encode("copydesk-key-vault|" + env.LICENCE_SIGNING_KEY));
    vaultCache = { src: env.LICENCE_SIGNING_KEY, key: await crypto.subtle.importKey("raw", raw, { name: "AES-GCM" }, false, ["encrypt", "decrypt"]) };
  }
  return vaultCache.key;
}

async function sealKey(env, key) {
  const k = await vaultKey(env);
  if (!k) return null;
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, k, ENC.encode(key)));
  const out = new Uint8Array(12 + ct.length);
  out.set(iv);
  out.set(ct, 12);
  return b64(out);
}

async function openKey(env, sealed) {
  if (!sealed) return null;
  try {
    const k = await vaultKey(env);
    const a = unb64(sealed);
    return DEC.decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: a.slice(0, 12) }, k, a.slice(12)));
  } catch (e) {
    return null;
  }
}

// Shop phone (the shop's own WhatsApp number, not a customer's), kept as 92XXXXXXXXXX.
function normPhone(v, required) {
  const s = String(v || "").replace(/[\s()-]/g, "");
  if (!s) {
    if (required) fail(400, "bad_request", "Type the shop's mobile number (WhatsApp).");
    return "";
  }
  let d = s.replace(/^\+/, "");
  if (/^03\d{9}$/.test(d)) d = "92" + d.slice(1);
  else if (/^3\d{9}$/.test(d)) d = "92" + d;
  if (!/^\d{10,15}$/.test(d)) fail(400, "bad_request", "The mobile number should look like 03001234567.");
  return d;
}

function planOf(p) {
  const plan = String(p || "counter");
  if (!PLANS[plan]) fail(400, "bad_request", "plan must be one of: " + Object.keys(PLANS).join(", "));
  return plan;
}

function licenceBody(env, lic, shop, machineNorm, warnDays) {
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
    max_offline_days: MAX_OFFLINE_DAYS,
    warn_days: warnDays === undefined ? DEFAULT_RULES.warn_days : warnDays,
  };
}

// A signed note of the server's time for one PC. The desktop keeps the newest one and refuses a clock
// set earlier than it, and counts its days offline from it. It can't be made without the private key.
async function timeTicket(env, machineNorm) {
  return signLicence(env, { kind: "time", machine_fingerprint: prettyMachine(machineNorm), at: nowIso(), issuer_key_id: keyId(env) });
}

function shortPc(mh) {
  return String(mh || "").slice(0, 16);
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
    "SELECT s.id, s.account_id, s.expires_at, s.last_used_at, a.email, a.name, a.email_verified, a.password_hash IS NOT NULL AS has_password FROM sessions s JOIN accounts a ON a.id = s.account_id WHERE s.token_hash = ?"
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

// Admin needs a proven email: Google sign-in, or an email address confirmed by link.
function isAdmin(env, s) {
  return !!s.email_verified && isAdminEmail(env, s.email);
}

function accountJson(env, s) {
  return { email: s.email, name: s.name || "", is_admin: isAdmin(env, s), email_verified: !!s.email_verified, has_password: !!s.has_password };
}

// Admin is either the ADMIN_TOKEN secret (admin-tools on a PC) or a Google sign-in whose verified
// email is in ADMIN_EMAILS (copydesk.mehrzad.pk/admin and the Android app). Returns who acted.
async function adminAuth(env, request) {
  const sent = bearer(request);
  const t = env.ADMIN_TOKEN || "";
  if (t.length >= 24 && safeEqual(sent, t)) return "admin";
  if (sent.startsWith("cds_")) {
    const s = await ownerAuth(env, request);
    if (isAdmin(env, s)) return s.email;
    fail(403, "not_admin", "This account is not a CopyDesk admin.");
  }
  if (t.length < 24 && !adminEmails(env).length) {
    fail(503, "admin_not_configured", "Set the ADMIN_TOKEN secret (24 characters or more) or ADMIN_EMAILS to use admin routes.");
  }
  fail(401, "not_admin", "Wrong admin token.");
}

// One cloud key per PC. A new key replaces only this PC's old one, so other PCs on the licence keep theirs.
async function newDesktopDevice(env, shopId, licenceId, name, appVersion, mh) {
  const token = randomId("cdk_", 32);
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("UPDATE devices SET removed_at = ?, token_hash = NULL WHERE shop_id = ? AND kind = 'desktop' AND removed_at IS NULL AND (licence_id = ? OR licence_id IS NULL) AND (machine_hash = ? OR machine_hash IS NULL)")
      .bind(t, shopId, licenceId, mh),
    env.DB.prepare("INSERT INTO devices(id, shop_id, licence_id, kind, name, token_hash, app_version, last_seen, created_at, machine_hash) VALUES (?, ?, ?, 'desktop', ?, ?, ?, ?, ?, ?)")
      .bind(randomId("dev_"), shopId, licenceId, name || "Shop PC", await sha256hex(token), appVersion, t, t, mh),
  ]);
  return token;
}

async function pcsUsed(env, licenceId) {
  const r = await env.DB.prepare("SELECT COUNT(*) AS n FROM licence_pcs WHERE licence_id = ?").bind(licenceId).first();
  return r ? r.n : 0;
}

// PC names come from the subscription: 1 PC is called after the shop; with 2 or more the first is
// "<Shop> Main PC" and the others "<Shop> PC-2", "PC-3", in the order they were activated.
function autoPcName(shopName, seats, no) {
  if (seats <= 1) return shopName;
  return no === 1 ? shopName + " Main PC" : shopName + " PC-" + no;
}

// Gives this PC its number and name on the licence, and renames the others when the PC count changes.
async function namePcs(env, lic, shop) {
  const rows = (await env.DB.prepare("SELECT machine_hash, pc_no, pc_name, added_at FROM licence_pcs WHERE licence_id = ? ORDER BY pc_no = 0, pc_no, added_at").bind(lic.id).all()).results;
  const used = new Set(rows.filter((r) => r.pc_no > 0).map((r) => r.pc_no));
  const seats = lic.seats || 1;
  const stmts = [];
  for (const r of rows) {
    let no = r.pc_no;
    if (!no) {
      no = 1;
      while (used.has(no)) no += 1;
      used.add(no);
      r.pc_no = no;
    }
    const name = autoPcName(shop.name, seats, no);
    if (name !== r.pc_name || no !== r.pc_no) r.changed = true;
    stmts.push(env.DB.prepare("UPDATE licence_pcs SET pc_no = ?, pc_name = ? WHERE licence_id = ? AND machine_hash = ?").bind(no, name, lic.id, r.machine_hash));
    stmts.push(env.DB.prepare("UPDATE devices SET name = ? WHERE licence_id = ? AND machine_hash = ? AND kind = 'desktop' AND removed_at IS NULL").bind(name, lic.id, r.machine_hash));
    r.pc_name = name;
  }
  if (stmts.length) await env.DB.batch(stmts);
  const out = {};
  for (const r of rows) out[r.machine_hash] = { no: r.pc_no, name: r.pc_name };
  return out;
}

function pcName(perPcRows, pc) {
  const i = perPcRows.findIndex((x) => x.pc === pc);
  if (i < 0) return "";
  return perPcRows[i].name || ("PC " + (i + 1));
}

function pcWord(n) {
  return n === 1 ? "1 PC" : n + " PCs";
}

async function shopsForAccount(env, accountId, all) {
  // The admin (Mehrzad Technologies) sees every shop in owner mode; an owner sees their own.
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
    await env.DB.prepare("INSERT INTO accounts(id, email, name, google_sub, created_at, last_login_at, email_verified) VALUES (?, ?, ?, ?, ?, ?, 1)")
      .bind(acc.id, g.email, g.name, g.sub, t, t).run();
  } else {
    if (!acc.email_verified && acc.password_hash) {
      // Someone registered this email with a password but never proved it. The real owner (Google) takes it over.
      await env.DB.batch([
        env.DB.prepare("UPDATE accounts SET password_hash = NULL WHERE id = ?").bind(acc.id),
        env.DB.prepare("DELETE FROM sessions WHERE account_id = ?").bind(acc.id),
      ]);
    }
    await env.DB.prepare("UPDATE accounts SET google_sub = ?, email = ?, name = CASE WHEN ? <> '' THEN ? ELSE name END, last_login_at = ?, email_verified = 1 WHERE id = ?")
      .bind(g.sub, g.email, g.name, g.name, t, acc.id).run();
  }
  return json(await startSession(env, acc.id, deviceName));
}

// Shops registered by Mehrzad Technologies for this email join the account once the email is proven.
async function linkShopsByEmail(env, accountId, email) {
  await env.DB.prepare("UPDATE shops SET account_id = ?, updated_at = ? WHERE lower(owner_email) = ? AND account_id IS NULL")
    .bind(accountId, nowIso(), email).run();
}

async function startSession(env, accountId, deviceName) {
  const acc = await env.DB.prepare("SELECT id, email, name, email_verified, password_hash IS NOT NULL AS has_password FROM accounts WHERE id = ?").bind(accountId).first();
  if (acc.email_verified) await linkShopsByEmail(env, acc.id, acc.email);
  const t = nowIso();
  const token = randomId("cds_", 32);
  const expires = new Date(Date.now() + SESSION_DAYS * 86400 * 1000).toISOString();
  await env.DB.prepare("INSERT INTO sessions(id, token_hash, account_id, device_name, created_at, last_used_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)")
    .bind(randomId("ses_"), await sha256hex(token), acc.id, deviceName || "Owner phone", t, t, expires).run();
  await env.DB.prepare("UPDATE accounts SET last_login_at = ? WHERE id = ?").bind(t, acc.id).run();
  return { token, expires_at: expires, account: accountJson(env, acc), shops: await shopsForAccount(env, acc.id, isAdmin(env, acc)) };
}

async function authRegister(env, request) {
  await rateLimit(env, "reg:" + clientIp(request), 6, 3600);
  const b = await body(request);
  const email = cleanEmail(b.email);
  const pw = cleanPassword(b.password);
  const name = str(b.name, "Name", 80);
  const old = await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(email).first();
  if (old) fail(409, "email_taken", "An account with this email already exists. Sign in, or press Forgot password.");
  const id = randomId("acc_");
  const t = nowIso();
  await env.DB.prepare("INSERT INTO accounts(id, email, name, created_at, last_login_at, password_hash, email_verified) VALUES (?, ?, ?, ?, ?, ?, 0)")
    .bind(id, email, name, t, t, await hashPassword(pw)).run();
  await audit(env, email, "registered", "email and password");
  let verifySent = false;
  if (mailReady(env)) {
    try {
      await sendVerifyMail(env, { id, email });
      verifySent = true;
    } catch (e) {
      verifySent = false;
    }
  }
  return json({ ...(await startSession(env, id, str(b.device_name, "device_name", 60) || "Website")), verify_sent: verifySent });
}

async function authLogin(env, request) {
  await rateLimit(env, "login:" + clientIp(request), 10, 60);
  const b = await body(request);
  const email = cleanEmail(b.email);
  await rateLimit(env, "login-acc:" + email, 8, 900);
  const acc = await env.DB.prepare("SELECT id, password_hash FROM accounts WHERE email = ?").bind(email).first();
  const ok = acc && acc.password_hash ? await checkPassword(String(b.password || ""), acc.password_hash) : false;
  if (ok && Number(String(acc.password_hash).split("$")[1]) < PW_ITER) {
    await env.DB.prepare("UPDATE accounts SET password_hash = ? WHERE id = ?").bind(await hashPassword(String(b.password)), acc.id).run();
  }
  if (!ok) {
    fail(401, "wrong_password", "Wrong email or password. If you signed up with Google, press Sign in with Google, or use Forgot password to set a password.");
  }
  return json(await startSession(env, acc.id, str(b.device_name, "device_name", 60) || "Website"));
}

async function authForgot(env, request) {
  await rateLimit(env, "forgot:" + clientIp(request), 5, 3600);
  const b = await body(request);
  const email = cleanEmail(b.email);
  if (!mailReady(env)) fail(503, "mail_not_configured", "Password reset by email isn't set up yet. Sign in with Google, or contact Mehrzad Technologies on WhatsApp.");
  await rateLimit(env, "forgot-acc:" + email, 3, 3600);
  const acc = await env.DB.prepare("SELECT id, email FROM accounts WHERE email = ?").bind(email).first();
  if (acc) {
    const token = await newAuthToken(env, acc.id, "reset", 30);
    await sendMail(env, acc.email, "Reset your CopyDesk password",
      "Assalam o Alaikum,\n\nTo set a new password for your CopyDesk account, open this link:\n\n" + (env.SITE_URL || SITE_URL) +
        "/account/reset/?t=" + token + "\n\nThe link works once, for 30 minutes. If you didn't ask for this, ignore this email; your password stays the same.\n\nMehrzad Technologies");
    await audit(env, acc.email, "password_reset_sent", "");
  }
  return json({ ok: true, message: "If an account uses this email, a reset link is on its way. Check Gmail, and the Spam folder." });
}

async function authReset(env, request) {
  await rateLimit(env, "reset:" + clientIp(request), 10, 3600);
  const b = await body(request);
  const pw = cleanPassword(b.password);
  const accountId = await useAuthToken(env, b.token, "reset");
  await env.DB.batch([
    env.DB.prepare("UPDATE accounts SET password_hash = ?, email_verified = 1 WHERE id = ?").bind(await hashPassword(pw), accountId),
    env.DB.prepare("DELETE FROM sessions WHERE account_id = ?").bind(accountId),
  ]);
  const acc = await env.DB.prepare("SELECT email FROM accounts WHERE id = ?").bind(accountId).first();
  await audit(env, acc.email, "password_reset", "");
  return json(await startSession(env, accountId, str(b.device_name, "device_name", 60) || "Website"));
}

async function authVerify(env, request) {
  const b = await body(request);
  const accountId = await useAuthToken(env, b.token, "verify");
  await env.DB.prepare("UPDATE accounts SET email_verified = 1 WHERE id = ?").bind(accountId).run();
  const acc = await env.DB.prepare("SELECT email FROM accounts WHERE id = ?").bind(accountId).first();
  await linkShopsByEmail(env, accountId, acc.email);
  return json({ ok: true, email: acc.email, message: "Email confirmed." });
}

async function authResendVerify(env, request) {
  const s = await ownerAuth(env, request);
  if (s.email_verified) return json({ ok: true, message: "This email is already confirmed." });
  await rateLimit(env, "verify:" + s.account_id, 3, 3600);
  await sendVerifyMail(env, { id: s.account_id, email: s.email });
  return json({ ok: true, message: "A confirmation link is on its way to " + s.email + "." });
}

async function authLogout(env, request) {
  const s = await ownerAuth(env, request);
  await env.DB.prepare("DELETE FROM sessions WHERE id = ?").bind(s.id).run();
  return json({ ok: true });
}

async function ownerMe(env, request) {
  const s = await ownerAuth(env, request);
  return json({ account: accountJson(env, s), shops: await shopsForAccount(env, s.account_id, isAdmin(env, s)) });
}

async function ownedShop(env, s, shopId) {
  const shop = isAdmin(env, s)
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
  const [tot, latest, tokens, ledger, lic, devices, owners, perPc] = await db.batch([
    db.prepare("SELECT COUNT(*) AS pcs, SUM(jobs) AS jobs, SUM(delivered) AS delivered, SUM(billed) AS billed, SUM(opening) AS opening, " +
      "SUM(cash_in) AS cash_in, SUM(cash_out) AS cash_out, SUM(digital_in) AS digital_in, SUM(new_udhaar) AS new_udhaar, " +
      "SUM(udhaar_received) AS udhaar_received, SUM(udhaar_total) AS udhaar_total, MIN(closed) AS closed, SUM(counted) AS counted, " +
      "MAX(updated_at) AS updated_at, SUM(pages) AS pages, SUM(printed) AS printed, SUM(printed_billed) AS printed_billed FROM daily_totals WHERE shop_id = ? AND day = ?").bind(shop.id, day),
    db.prepare("SELECT SUM(d.udhaar_total) AS udhaar_total, MAX(d.updated_at) AS updated_at FROM daily_totals d WHERE d.shop_id = ? " +
      "AND d.day = (SELECT MAX(day) FROM daily_totals x WHERE x.shop_id = d.shop_id AND x.pc = d.pc)").bind(shop.id),
    db.prepare("SELECT token_no, time, services, total, paid, status, pc, pages, pay, customer, staff FROM token_lines WHERE shop_id = ? AND day = ? ORDER BY time, token_no").bind(shop.id, day),
    db.prepare("SELECT display_name, SUM(balance) AS balance, MAX(updated_at) AS updated_at FROM ledger_sync WHERE shop_id = ? GROUP BY display_name HAVING SUM(balance) <> 0 ORDER BY 2 DESC LIMIT 500").bind(shop.id),
    db.prepare("SELECT id, plan, valid_until, grace_days, status, last_checkin_at, seats FROM licences WHERE shop_id = ? ORDER BY status = 'active' DESC, valid_until DESC LIMIT 1").bind(shop.id),
    db.prepare("SELECT id, kind, name, last_seen FROM devices WHERE shop_id = ? AND removed_at IS NULL ORDER BY kind, name").bind(shop.id),
    db.prepare("SELECT id, device_name, last_used_at FROM sessions WHERE account_id = ? AND expires_at > ? ORDER BY last_used_at DESC LIMIT 5").bind(s.account_id, nowIso()),
    db.prepare("SELECT d.pc, d.jobs, d.delivered, d.billed, d.cash_in, d.cash_out, d.digital_in, d.new_udhaar, d.closed, d.counted, d.updated_at, d.pages, d.stock, d.printed, d.printed_billed, " +
      "(SELECT v.name FROM devices v WHERE v.shop_id = d.shop_id AND v.kind = 'desktop' AND substr(v.machine_hash, 1, 16) = d.pc ORDER BY v.last_seen DESC LIMIT 1) AS name " +
      "FROM daily_totals d WHERE d.shop_id = ? AND d.day = ? ORDER BY d.pc").bind(shop.id, day),
  ]);
  const t = tot.results[0] && tot.results[0].pcs ? tot.results[0] : null;
  const last = latest.results[0] && latest.results[0].updated_at ? latest.results[0] : null;
  const totals = t ? {
    jobs: t.jobs, delivered: t.delivered, billed: t.billed, opening: t.opening, cash_in: t.cash_in, cash_out: t.cash_out,
    digital_in: t.digital_in, new_udhaar: t.new_udhaar, udhaar_received: t.udhaar_received, udhaar_total: t.udhaar_total,
    closed: !!t.closed, counted: t.counted, pcs: t.pcs, pages: t.pages || 0,
    printed: t.printed, printed_billed: t.printed_billed,
  } : {
    jobs: 0, delivered: 0, billed: 0, opening: 0, cash_in: 0, cash_out: 0, digital_in: 0, new_udhaar: 0, udhaar_received: 0,
    udhaar_total: last ? last.udhaar_total : 0, closed: false, counted: null,
  };
  const cmds = (await db.prepare("SELECT id, pc, payload, created_at, done_at, ok, result FROM shop_commands WHERE shop_id = ? AND created_at >= ? ORDER BY id DESC LIMIT 100")
    .bind(shop.id, dayStart(day)).all()).results;
  const l = lic.results[0];
  const devs = devices.results.map((d) => ({ id: d.id, kind: d.kind, name: d.name, last_seen: d.last_seen }));
  for (const o of owners.results) devs.push({ id: o.id, kind: "owner", name: o.device_name || "Owner phone", last_seen: o.last_used_at });
  return json({
    shop: { id: shop.id, name: shop.name, city: shop.city, plan: shop.plan, ledger_sync: !!shop.ledger_sync },
    day,
    has_data: !!t,
    totals,
    tokens: tokens.results.map((k) => ({ token_no: k.token_no, time: k.time, services: k.services, total: k.total, paid: k.paid, status: k.status,
      pc: k.pc, pc_name: pcName(perPc.results, k.pc), pages: k.pages, pay: k.pay, customer: shop.ledger_sync ? k.customer : "", staff: k.staff })),
    ledger: shop.ledger_sync ? ledger.results.map((r) => ({ name: r.display_name, balance: r.balance, updated_on: r.updated_at.slice(0, 10) })) : [],
    licence: l ? { plan: l.plan, valid_until: l.valid_until, grace_days: l.grace_days, status: l.status, pcs: l.seats || 1,
      days_left: daysLeft(l.valid_until), warn_days: (await rules(env)).warn_days,
      state: licenceState(l.valid_until, l.grace_days, l.status), last_checkin_at: l.last_checkin_at } : null,
    devices: devs,
    per_pc: perPc.results.map((x, i) => ({ pc: x.pc, name: x.name || ("PC " + (i + 1)), jobs: x.jobs, delivered: x.delivered, billed: x.billed,
      cash_in: x.cash_in, cash_out: x.cash_out, digital_in: x.digital_in, new_udhaar: x.new_udhaar, closed: !!x.closed, counted: x.counted,
      pages: x.pages || 0, printed: x.printed, printed_billed: x.printed_billed, stock_low: x.stock ? JSON.parse(x.stock) : [], updated_at: x.updated_at })),
    keys: await shopKeys(env, shop.id),
    collections: cmds.map((c) => { const v = JSON.parse(c.payload); return { id: c.id, pc: c.pc, pc_name: pcName(perPc.results, c.pc), day: v.day, token_no: v.token_no,
      method: v.method, amount: v.amount, customer: v.customer, at: c.created_at, state: !c.done_at ? "sent" : (c.ok ? "recorded" : "failed"), result: c.result || "" }; }),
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
    // This only stops the PC sending totals. Its place on the licence stays taken: only the admin frees a PC.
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
  const t = nowIso();
  const here = await env.DB.prepare("SELECT 1 FROM licence_pcs WHERE licence_id = ? AND machine_hash = ?").bind(lic.id, mh).first();
  if (!here) {
    // Take a free PC place in one statement, so two PCs can't take the last place at once.
    const took = await env.DB.prepare(
      "INSERT INTO licence_pcs(licence_id, machine_hash, added_at, last_checkin_at, app_version) " +
        "SELECT ?, ?, ?, ?, ? WHERE (SELECT COUNT(*) FROM licence_pcs WHERE licence_id = ?) < ?"
    ).bind(lic.id, mh, t, t, appVersion, lic.id, lic.seats || 1).run();
    if (!took.meta.changes) {
      const seats = lic.seats || 1;
      fail(409, "used_elsewhere", "This licence covers " + pcWord(seats) + " and " + (seats === 1 ? "it is" : "all are") +
        " already activated. Add a PC on copydesk.mehrzad.pk (My account), or ask Mehrzad Technologies for a PC change.");
    }
  } else {
    await env.DB.prepare("UPDATE licence_pcs SET last_checkin_at = ?, app_version = ? WHERE licence_id = ? AND machine_hash = ?").bind(t, appVersion, lic.id, mh).run();
  }
  const shop = await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(lic.shop_id).first();
  await env.DB.prepare("UPDATE licences SET machine_hash = COALESCE(machine_hash, ?), activated_at = COALESCE(activated_at, ?), last_checkin_at = ?, app_version = ?, updated_at = ? WHERE id = ?")
    .bind(mh, t, t, appVersion, t, lic.id).run();
  const signed = await signLicence(env, licenceBody(env, lic, shop, machine, (await rules(env)).warn_days));
  const deviceKey = await newDesktopDevice(env, shop.id, lic.id, str(b.device_name, "device_name", 60), appVersion, mh);
  const named = (await namePcs(env, lic, shop))[mh] || { no: 1, name: shop.name };
  await audit(env, "desktop", "activated", lic.id + " " + shop.id);
  if (!here) await logKey(env, "desktop", "pc_activated", shop.id, lic.id, lic.seats || 1, shortPc(mh), named.name);
  return json({ status: "activated", licence: signed, code: await licenceCode(signed), device_key: deviceKey, pc_name: named.name, pc_no: named.no,
    shop: { id: shop.id, name: shop.name }, time_ticket: await timeTicket(env, machine), server_time: nowIso() });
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
    lic = await env.DB.prepare("SELECT l.* FROM licences l JOIN licence_pcs p ON p.licence_id = l.id WHERE l.shop_id = ? AND p.machine_hash = ? ORDER BY l.status = 'active' DESC, l.valid_until DESC LIMIT 1")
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
    await env.DB.prepare("INSERT INTO licence_pcs(licence_id, machine_hash, added_at, last_checkin_at, app_version) VALUES (?, ?, ?, ?, ?)")
      .bind(id, mh, t, t, appVersion).run();
    const key = await newDesktopDevice(env, lb.shop_id, id, str(b.device_name, "device_name", 60), appVersion, mh);
    await audit(env, "desktop", "registered_offline_licence", id + " " + lb.shop_id);
    return json({ status: "ok", registered: true, device_key: key, valid_until: lb.valid_until, time_ticket: await timeTicket(env, machine), server_time: nowIso() });
  }
  if (lic.status === "revoked") {
    return json({ status: "revoked", message: "This licence was stopped by Mehrzad Technologies. New jobs are locked; the ledger stays open." });
  }
  const onLicence = await env.DB.prepare("SELECT 1 FROM licence_pcs WHERE licence_id = ? AND machine_hash = ?").bind(lic.id, mh).first();
  if (!onLicence) {
    return json({ status: "revoked", message: "This PC was taken off the licence (PC change). Contact Mehrzad Technologies." });
  }
  await env.DB.batch([
    env.DB.prepare("UPDATE licences SET last_checkin_at = ?, app_version = ?, updated_at = ? WHERE id = ?").bind(t, appVersion, t, lic.id),
    env.DB.prepare("UPDATE licence_pcs SET last_checkin_at = ?, app_version = ? WHERE licence_id = ? AND machine_hash = ?").bind(t, appVersion, lic.id, mh),
  ]);
  // Make sure this PC has a working cloud key for daily totals.
  let deviceKey = null;
  const sent = bearer(request);
  const dev = sent ? await env.DB.prepare("SELECT id FROM devices WHERE token_hash = ? AND shop_id = ? AND removed_at IS NULL")
    .bind(await sha256hex(sent), lic.shop_id).first() : null;
  if (dev) {
    await env.DB.prepare("UPDATE devices SET last_seen = ?, app_version = ?, machine_hash = ? WHERE id = ?").bind(t, appVersion, mh, dev.id).run();
  } else {
    deviceKey = await newDesktopDevice(env, lic.shop_id, lic.id, str(b.device_name, "device_name", 60), appVersion, mh);
  }
  const modules = JSON.parse(lic.modules);
  const rl = await rules(env);
  const same = lb.valid_until === lic.valid_until && lb.plan === lic.plan && Number(lb.grace_days) === lic.grace_days &&
    JSON.stringify(lb.modules) === JSON.stringify(modules) && lb.max_offline_days === MAX_OFFLINE_DAYS && lb.licence_id === lic.id &&
    lb.warn_days === rl.warn_days;
  const shopRow = await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(lic.shop_id).first();
  const named = (await namePcs(env, lic, shopRow))[mh] || { no: 1, name: shopRow.name };
  const out = { status: "ok", valid_until: lic.valid_until, days_left: daysLeft(lic.valid_until), plan: lic.plan, pcs: lic.seats || 1,
    pc_name: named.name, pc_no: named.no, time_ticket: await timeTicket(env, machine), server_time: nowIso() };
  if (deviceKey) out.device_key = deviceKey;
  if (!same) {
    const shop = await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(lic.shop_id).first();
    const signed = await signLicence(env, licenceBody(env, lic, shop, machine, rl.warn_days));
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
    pages: int(t.pages || 0, "pages", 0, 10000000),
    stock: cleanStock(t.stock),
    printed: optPages(t.printed, "printed"), printed_billed: optPages(t.printed_billed, "printed_billed"),
  };
}

// Page counts are missing from a PC that doesn't count its prints; that is not the same as 0.
function optPages(v, name) {
  return v === null || v === undefined ? null : int(v, name, 0, 10000000);
}

// Stock running low on a PC: item name, what is left and its unit. Nothing about customers.
function cleanStock(v) {
  if (!Array.isArray(v)) return "";
  const out = v.slice(0, 20).map((x) => ({ name: str(x && x.name, "stock name", 40), left: Math.round(Number(x && x.left) || 0), unit: str(x && x.unit, "stock unit", 20) }))
    .filter((x) => x.name);
  return out.length ? JSON.stringify(out) : "";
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
    pages: int(x.pages || 0, "pages", 0, 100000),
    pay: ["cash", "digital", "udhaar", "mixed", ""].indexOf(String(x.pay || "")) >= 0 ? String(x.pay || "") : "",
    customer: str(x.customer, "customer", 60),
    staff: str(x.staff, "staff", 40),
  };
}

async function desktopSync(env, request) {
  const dev = await desktopAuth(env, request);
  if (dev.licence_id) {
    const l = await env.DB.prepare("SELECT valid_until, grace_days, status FROM licences WHERE id = ?").bind(dev.licence_id).first();
    const st = l ? licenceState(l.valid_until, l.grace_days, l.status) : "revoked";
    if (st === "revoked" || st === "expired") fail(402, "licence_inactive", "This PC's licence is not active, so the owner's app gets no new totals. Renew to continue.");
  }
  const b = await body(request);
  const days = Array.isArray(b.days) ? b.days : [];
  // Each PC keeps its own day; the owner's view adds the PCs of a shop together.
  const pc = dev.machine_hash ? dev.machine_hash.slice(0, 16) : dev.id;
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
      "INSERT INTO daily_totals(shop_id, pc, day, jobs, delivered, billed, opening, cash_in, cash_out, digital_in, new_udhaar, udhaar_received, udhaar_total, closed, counted, updated_at, pages, stock, printed, printed_billed) " +
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(shop_id, pc, day) DO UPDATE SET jobs = excluded.jobs, delivered = excluded.delivered, pages = excluded.pages, stock = excluded.stock, " +
        "billed = excluded.billed, opening = excluded.opening, cash_in = excluded.cash_in, cash_out = excluded.cash_out, digital_in = excluded.digital_in, " +
        "new_udhaar = excluded.new_udhaar, udhaar_received = excluded.udhaar_received, udhaar_total = excluded.udhaar_total, closed = excluded.closed, " +
        "counted = excluded.counted, updated_at = excluded.updated_at, printed = excluded.printed, printed_billed = excluded.printed_billed"
    ).bind(dev.shop_id, pc, d.day, x.jobs, x.delivered, x.billed, x.opening, x.cash_in, x.cash_out, x.digital_in, x.new_udhaar,
      x.udhaar_received, x.udhaar_total, x.closed, x.counted, t, x.pages, x.stock, x.printed, x.printed_billed));
    // Rows from before PCs were counted apart belong to this PC's day now.
    stmts.push(db.prepare("DELETE FROM daily_totals WHERE shop_id = ? AND pc = '' AND day = ?").bind(dev.shop_id, d.day));
    if (Array.isArray(d.tokens)) {
      if (d.tokens.length > MAX_TOKENS_PER_DAY) fail(400, "bad_request", "Too many tokens for one day");
      // "upsert" sends only the jobs that changed since the last send, to keep database writes low.
      if (d.tokens_mode !== "upsert") {
        stmts.push(db.prepare("DELETE FROM token_lines WHERE shop_id = ? AND (pc = ? OR pc = '') AND day = ?").bind(dev.shop_id, pc, d.day));
      }
      const names = b.ledger_sync === true;
      for (const raw of d.tokens) {
        const k = cleanToken(raw);
        stmts.push(db.prepare("INSERT OR REPLACE INTO token_lines(shop_id, pc, day, token_no, time, services, total, paid, status, pages, pay, customer, staff) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
          .bind(dev.shop_id, pc, d.day, k.token_no, k.time, k.services, k.total, k.paid, k.status, k.pages, k.pay, names ? k.customer : "", k.staff));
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
      stmts.push(db.prepare("DELETE FROM ledger_sync WHERE shop_id = ? AND (pc = ? OR pc = '')").bind(dev.shop_id, pc));
      for (const r of b.ledger) {
        if (!r || typeof r !== "object") fail(400, "bad_request", "Each ledger row must be an object");
        const name = str(r.name, "name", 60, true);
        stmts.push(db.prepare("INSERT OR REPLACE INTO ledger_sync(shop_id, pc, display_name, balance, updated_at) VALUES (?, ?, ?, ?, ?)")
          .bind(dev.shop_id, pc, name, int(r.balance, "balance", -1e9, 1e9), t));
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
  const phone = normPhone(b.phone, false);
  await env.DB.prepare(
    "INSERT INTO shops(id, name, city, area_type, plan, owner_email, account_id, created_at, updated_at, phone) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) " +
      "ON CONFLICT(id) DO UPDATE SET name = excluded.name, city = excluded.city, area_type = excluded.area_type, plan = excluded.plan, phone = excluded.phone, " +
      "owner_email = excluded.owner_email, account_id = COALESCE(excluded.account_id, CASE WHEN shops.owner_email = excluded.owner_email THEN shops.account_id ELSE NULL END), updated_at = excluded.updated_at"
  ).bind(id, name, city, str(b.area_type, "area_type", 20), planOf(b.plan), email, acc ? acc.id : null, t, t, phone).run();
  await audit(env, actor, "shop_saved", id);
  return json({ shop: await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(id).first() });
}

async function adminListShops(env, request) {
  const actor = await adminAuth(env, request);
  const r = await env.DB.prepare(
    "SELECT s.id, s.name, s.city, s.plan, s.owner_email, s.account_id IS NOT NULL AS owner_linked, l.id AS licence_id, l.valid_until, l.status, " +
      "l.machine_hash IS NOT NULL AS activated, l.last_checkin_at, COALESCE(l.seats, 1) AS pcs, " +
      "(SELECT COUNT(*) FROM licence_pcs p WHERE p.licence_id = l.id) AS pcs_used FROM shops s LEFT JOIN licences l ON l.shop_id = s.id ORDER BY s.id, l.valid_until DESC"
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
  const seats = int(b.pcs === undefined ? 1 : b.pcs, "pcs", 1, MAX_PCS);
  await env.DB.batch([
    env.DB.prepare(
      "INSERT INTO licences(id, shop_id, plan, modules, issued_on, valid_until, grace_days, activation_key_hash, status, key_id, created_at, updated_at, seats, key_enc) " +
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)"
    ).bind(id, shop.id, plan, JSON.stringify(PLANS[plan]), todayIso(), until, int(b.grace_days === undefined ? (await rules(env)).grace_days : b.grace_days, "grace_days", 0, 90),
      await activationHash(normActivationKey(key)), keyId(env), t, t, seats, await sealKey(env, key)),
    env.DB.prepare("UPDATE shops SET plan = ?, updated_at = ? WHERE id = ?").bind(plan, t, shop.id),
  ]);
  const reason = ["new", "extra", "free", "replacement"].indexOf(String(b.reason || "")) >= 0 ? String(b.reason) : "new";
  await audit(env, actor, "licence_created", id + " " + shop.id + " " + plan + " " + pcWord(seats) + " until " + until);
  await logKey(env, actor, "key_issued", shop.id, id, seats, "", reason + " key, " + plan + " until " + until + (b.note ? ", " + str(b.note, "note", 100) : ""));
  return json({ licence_id: id, shop_id: shop.id, shop_name: shop.name, shop_phone: shop.phone || "", owner_email: shop.owner_email || "",
    plan, pcs: seats, valid_until: until, activation_key: key,
    note: "This key activates up to " + pcWord(seats) + ". It also shows on the shop's My account and owner app when they sign in with " + (shop.owner_email || "the shop's Gmail") + "." });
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
  const seats = b.pcs === undefined ? (lic.seats || 1) : int(b.pcs, "pcs", 1, MAX_PCS);
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("UPDATE licences SET valid_until = ?, plan = ?, modules = ?, grace_days = ?, seats = ?, status = 'active', updated_at = ? WHERE id = ?")
      .bind(until, plan, JSON.stringify(PLANS[plan]), grace, seats, t, id),
    env.DB.prepare("UPDATE shops SET plan = ?, updated_at = ? WHERE id = ?").bind(plan, t, lic.shop_id),
  ]);
  await audit(env, actor, "licence_renewed", id + " " + plan + " " + pcWord(seats) + " until " + until);
  await logKey(env, actor, "renewed", lic.shop_id, id, seats, "", plan + " until " + until);
  return json({ licence_id: id, plan, pcs: seats, valid_until: until, note: "The PC picks this up at its next check-in." });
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
  const lr = await licenceById(env, id);
  await logKey(env, actor, "stopped", lr.shop_id, id, lr.seats || 1, "", "licence stopped");
  return json({ licence_id: id, status: "revoked" });
}

async function adminTransfer(env, request, id) {
  const actor = await adminAuth(env, request);
  const lic = await licenceById(env, id);
  const key = newActivationKey();
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("UPDATE licences SET machine_hash = NULL, activation_key_hash = ?, key_enc = ?, transfers = transfers + 1, status = 'active', updated_at = ? WHERE id = ?")
      .bind(await activationHash(normActivationKey(key)), await sealKey(env, key), t, id),
    env.DB.prepare("DELETE FROM licence_pcs WHERE licence_id = ?").bind(id),
    env.DB.prepare("UPDATE devices SET removed_at = ?, token_hash = NULL WHERE licence_id = ? AND kind = 'desktop' AND removed_at IS NULL").bind(t, id),
  ]);
  await audit(env, actor, "licence_transfer", id + " transfers " + (lic.transfers + 1));
  await logKey(env, actor, "pc_change_key", lic.shop_id, id, lic.seats || 1, "", "all PCs freed, new key");
  return json({ licence_id: id, activation_key: key, transfers: lic.transfers + 1,
    note: "Every PC on this licence locks at its next check-in. Activate the PCs again with this key." });
}

// ------------------------------------------------------------------ routes: website account (owner)

const DEFAULT_PAY_DETAILS = "Ask Mehrzad Technologies on WhatsApp (0333 6366291) for the JazzCash, Easypaisa or bank account details.";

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
    max_pcs: MAX_PCS,
    rules: await rules(env),
    payment_methods: PAY_METHODS,
    payment_details: await paymentDetailsNow(env),
    support: { email: SUPPORT_EMAIL, whatsapp: SUPPORT_WHATSAPP },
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
        year: int(k.year || 0, "year price", 0, 10000000),
        extra_month: int(k.extra_month || 0, "extra PC month price", 0, 10000000),
        extra_quarter: int(k.extra_quarter || 0, "extra PC 3-month price", 0, 10000000),
        extra_year: int(k.extra_year || 0, "extra PC year price", 0, 10000000) };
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

async function adminSaveRules(env, request) {
  const actor = await adminAuth(env, request);
  const b = await body(request);
  const r = { grace_days: int(b.grace_days, "Grace days", 0, 30), warn_days: int(b.warn_days, "Warning days", 0, 60) };
  await env.DB.batch([
    env.DB.prepare("INSERT INTO settings(key, value, updated_at) VALUES ('licence_rules', ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at")
      .bind(JSON.stringify(r), nowIso()),
    env.DB.prepare("UPDATE licences SET grace_days = ?, updated_at = ? WHERE status = 'active' AND plan <> 'trial'").bind(r.grace_days, nowIso()),
  ]);
  await audit(env, actor, "rules_saved", "grace " + r.grace_days + ", warn " + r.warn_days);
  return json({ rules: r, note: "Shop PCs pick this up at their next check-in." });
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

// The shop's active licences with their keys, for the shop's own account (website and owner app).
async function shopKeys(env, shopId) {
  const r = await env.DB.prepare(
    "SELECT id, plan, valid_until, grace_days, status, COALESCE(seats, 1) AS pcs, key_enc, " +
      "(SELECT COUNT(*) FROM licence_pcs p WHERE p.licence_id = licences.id) AS pcs_used FROM licences WHERE shop_id = ? AND status = 'active' ORDER BY valid_until DESC"
  ).bind(shopId).all();
  const out = [];
  for (const l of r.results) {
    out.push({ licence_id: l.id, plan: l.plan, valid_until: l.valid_until, state: licenceState(l.valid_until, l.grace_days, l.status),
      days_left: daysLeft(l.valid_until), grace_days: l.grace_days, pcs: l.pcs, pcs_used: l.pcs_used, activation_key: await openKey(env, l.key_enc) });
  }
  return out;
}

async function portalShop(env, shop) {
  const db = env.DB;
  const [lic, orders] = await db.batch([
    db.prepare("SELECT id, plan, valid_until, grace_days, status, machine_hash IS NOT NULL AS activated, activation_key_hash IS NOT NULL AS has_key, last_checkin_at, " +
      "COALESCE(seats, 1) AS pcs, (SELECT COUNT(*) FROM licence_pcs p WHERE p.licence_id = licences.id) AS pcs_used FROM licences WHERE shop_id = ? ORDER BY status = 'active' DESC, valid_until DESC LIMIT 1").bind(shop.id),
    db.prepare("SELECT id, package, plan, period, pcs, amount, method, reference, status, note, created_at, decided_at FROM orders WHERE shop_id = ? ORDER BY created_at DESC LIMIT 10").bind(shop.id),
  ]);
  const l = lic.results[0];
  return {
    id: shop.id, name: shop.name, city: shop.city, area_type: shop.area_type, plan: shop.plan, phone: shop.phone || "",
    keys: await shopKeys(env, shop.id),
    licence: l ? { id: l.id, plan: l.plan, valid_until: l.valid_until, status: l.status, state: licenceState(l.valid_until, l.grace_days, l.status),
      activated: !!l.activated, last_checkin_at: l.last_checkin_at, pcs: l.pcs, pcs_used: l.pcs_used, days_left: daysLeft(l.valid_until),
      grace_days: l.grace_days } : null,
    orders: orders.results,
  };
}

async function ownerPortal(env, request) {
  const s = await ownerAuth(env, request);
  const shops = (await env.DB.prepare("SELECT * FROM shops WHERE account_id = ? ORDER BY created_at").bind(s.account_id).all()).results;
  const out = [];
  for (const shop of shops) out.push(await portalShop(env, shop));
  const acc = await env.DB.prepare("SELECT trial_used_at FROM accounts WHERE id = ?").bind(s.account_id).first();
  return json({ account: accountJson(env, s), trial_available: !(acc && acc.trial_used_at), shops: out, mail_ready: mailReady(env) });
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
  const phone = normPhone(b.phone, false); // the website asks for it; older pages may not send it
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
  await env.DB.prepare("INSERT INTO shops(id, name, city, area_type, plan, owner_email, account_id, created_at, updated_at, phone) VALUES (?, ?, ?, ?, 'counter', ?, ?, ?, ?, ?)")
    .bind(id, name, city, area, s.email, s.account_id, t, t, phone).run();
  await audit(env, s.email, "shop_created_on_website", id);
  return json({ shop: await portalShop(env, await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(id).first()) });
}

async function ownerSavePhone(env, request, shopId) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  const b = await body(request);
  await env.DB.prepare("UPDATE shops SET phone = ?, updated_at = ? WHERE id = ?").bind(normPhone(b.phone, true), nowIso(), shop.id).run();
  return json({ shop: await portalShop(env, await env.DB.prepare("SELECT * FROM shops WHERE id = ?").bind(shop.id).first()) });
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
    "INSERT INTO licences(id, shop_id, plan, modules, issued_on, valid_until, grace_days, activation_key_hash, status, key_id, created_at, updated_at, key_enc) VALUES (?, ?, 'trial', ?, ?, ?, 0, ?, 'active', ?, ?, ?, ?)"
  ).bind(id, shop.id, JSON.stringify(PLANS.trial), todayIso(), addDays(todayIso(), TRIAL_DAYS), await activationHash(normActivationKey(key)), keyId(env), t, t, await sealKey(env, key)).run();
  await env.DB.prepare("UPDATE accounts SET trial_used_at = ? WHERE id = ?").bind(t, s.account_id).run();
  await audit(env, s.email, "trial_started", id + " " + shop.id);
  await logKey(env, s.email, "key_issued", shop.id, id, 1, "", "free trial until " + addDays(todayIso(), TRIAL_DAYS));
  return json({ licence_id: id, plan: "trial", valid_until: addDays(todayIso(), TRIAL_DAYS), activation_key: key });
}

async function ownerNewKey(env, request, shopId) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  await rateLimit(env, "key:" + s.account_id, 10, 3600);
  const lic = await env.DB.prepare("SELECT * FROM licences WHERE shop_id = ? AND status = 'active' ORDER BY valid_until DESC LIMIT 1").bind(shop.id).first();
  if (!lic) fail(404, "no_licence", "This shop has no licence yet. Start the free trial or choose a package.");
  const used = await pcsUsed(env, lic.id);
  if (used >= (lic.seats || 1)) {
    fail(409, "already_active", "Every PC place on this licence is in use (" + pcWord(lic.seats || 1) + "). Add a PC with a payment, or contact Mehrzad Technologies for a PC change.");
  }
  const key = newActivationKey();
  await env.DB.prepare("UPDATE licences SET activation_key_hash = ?, key_enc = ?, updated_at = ? WHERE id = ?").bind(await activationHash(normActivationKey(key)), await sealKey(env, key), nowIso(), lic.id).run();
  await audit(env, s.email, "activation_key_made", lic.id);
  await logKey(env, s.email, "key_issued", shop.id, lic.id, lic.seats || 1, "", "owner made a new key on the website (" + used + " of " + pcWord(lic.seats || 1) + " in use)");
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
  const pcs = int(b.pcs === undefined ? 1 : b.pcs, "Number of PCs", 1, MAX_PCS);
  const amount = priceFor(pkg, period, pcs);
  if (!amount) fail(400, "bad_request", pkg.name + " is for one PC only for this period.");
  const method = String(b.method || "").toLowerCase();
  if (PAY_METHODS.indexOf(method) < 0) fail(400, "bad_request", "Choose how you paid: " + PAY_METHODS.join(", "));
  const reference = str(b.reference, "Payment reference", 60, true);
  if (reference.length < 4) fail(400, "bad_request", "Type the transaction ID or reference from your payment.");
  const pending = await env.DB.prepare("SELECT COUNT(*) AS n FROM orders WHERE shop_id = ? AND status = 'pending'").bind(shop.id).first();
  if (pending && pending.n >= 3) fail(409, "too_many_pending", "This shop already has payments waiting for a check.");
  const id = randomId("ord_");
  await env.DB.prepare("INSERT INTO orders(id, shop_id, account_id, package, plan, period, amount, method, reference, status, created_at, pcs) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)")
    .bind(id, shop.id, s.account_id, pkg.name, pkg.plan, period, amount, method, reference, nowIso(), pcs).run();
  await audit(env, s.email, "order_placed", id + " " + shop.id + " " + pkg.id + "/" + period + " " + pcWord(pcs));
  return json({ order: { id, package: pkg.name, plan: pkg.plan, period, pcs, amount, method, reference, status: "pending" },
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
    await env.DB.prepare("UPDATE licences SET plan = ?, modules = ?, valid_until = ?, grace_days = ?, seats = ?, updated_at = ? WHERE id = ?")
      .bind(o.plan, JSON.stringify(PLANS[o.plan]), until, (await rules(env)).grace_days, o.pcs || 1, t, lic.id).run();
  } else {
    until = addMonths(todayIso(), months);
    licenceId = randomId("lic_");
    const key = newActivationKey();
    await env.DB.prepare(
      "INSERT INTO licences(id, shop_id, plan, modules, issued_on, valid_until, grace_days, status, key_id, created_at, updated_at, seats, activation_key_hash, key_enc) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?)"
    ).bind(licenceId, o.shop_id, o.plan, JSON.stringify(PLANS[o.plan]), todayIso(), until, (await rules(env)).grace_days, keyId(env), t, t, o.pcs || 1,
      await activationHash(normActivationKey(key)), await sealKey(env, key)).run();
  }
  await env.DB.batch([
    env.DB.prepare("UPDATE orders SET status = 'approved', note = ?, licence_id = ?, decided_at = ? WHERE id = ?").bind(str(b.note, "note", 200), licenceId, t, id),
    env.DB.prepare("UPDATE shops SET plan = ?, updated_at = ? WHERE id = ?").bind(o.plan, t, o.shop_id),
  ]);
  await audit(env, actor, "order_approved", id + " " + licenceId + " until " + until);
  await logKey(env, actor, "payment_approved", o.shop_id, licenceId, o.pcs || 1, "", o.package + " " + o.period + " Rs " + o.amount + " until " + until);
  return json({ order_id: id, status: "approved", licence_id: licenceId, plan: o.plan, pcs: o.pcs || 1, valid_until: until,
    note: lic && lic.machine_hash ? "The shop PC picks this up at its next check-in." : "The activation key shows on the shop's My account and owner app." });
}

async function adminFreePc(env, request, id, pc) {
  const actor = await adminAuth(env, request);
  const lic = await licenceById(env, id);
  const row = await env.DB.prepare("SELECT machine_hash FROM licence_pcs WHERE licence_id = ? AND substr(machine_hash, 1, 16) = ?").bind(id, pc).first();
  if (!row) fail(404, "no_pc", "That PC is not on this licence.");
  const t = nowIso();
  await env.DB.batch([
    env.DB.prepare("DELETE FROM licence_pcs WHERE licence_id = ? AND machine_hash = ?").bind(id, row.machine_hash),
    env.DB.prepare("UPDATE devices SET removed_at = ?, token_hash = NULL WHERE licence_id = ? AND machine_hash = ? AND removed_at IS NULL").bind(t, id, row.machine_hash),
    env.DB.prepare("UPDATE licences SET machine_hash = (SELECT machine_hash FROM licence_pcs WHERE licence_id = ? AND machine_hash <> ? LIMIT 1), updated_at = ? WHERE id = ?").bind(id, row.machine_hash, t, id),
  ]);
  await audit(env, actor, "pc_freed", id + " " + pc);
  await logKey(env, actor, "pc_freed", lic.shop_id, id, lic.seats || 1, pc, "place freed; that PC locks at its next check-in");
  return json({ licence_id: id, freed: pc, pcs_used: await pcsUsed(env, id), pcs: lic.seats || 1,
    note: "That PC locks at its next check-in. The shop's key now activates one more PC." });
}

async function adminClients(env, request, url) {
  await adminAuth(env, request);
  const q = "%" + String(url.searchParams.get("q") || "").trim().toLowerCase().slice(0, 40) + "%";
  const r = await env.DB.prepare(
    "SELECT s.id, s.name, s.city, s.area_type, s.plan, s.phone, s.created_at, COALESCE(a.email, s.owner_email) AS owner_email, a.name AS owner_name, a.last_login_at, " +
      "(SELECT COUNT(*) FROM licences l WHERE l.shop_id = s.id AND l.status = 'active') AS licences, " +
      "(SELECT MAX(valid_until) FROM licences l WHERE l.shop_id = s.id AND l.status = 'active') AS valid_until, " +
      "(SELECT COALESCE(SUM(seats), 0) FROM licences l WHERE l.shop_id = s.id AND l.status = 'active') AS pcs, " +
      "(SELECT COUNT(*) FROM licence_pcs p JOIN licences l ON l.id = p.licence_id WHERE l.shop_id = s.id AND l.status = 'active') AS pcs_used, " +
      "(SELECT COALESCE(SUM(amount), 0) FROM orders o WHERE o.shop_id = s.id AND o.status = 'approved') AS paid_total, " +
      "(SELECT COUNT(*) FROM orders o WHERE o.shop_id = s.id AND o.status = 'pending') AS pending, " +
      "(SELECT MAX(last_checkin_at) FROM licences l WHERE l.shop_id = s.id) AS last_checkin_at " +
      "FROM shops s LEFT JOIN accounts a ON a.id = s.account_id WHERE lower(s.id || ' ' || s.name || ' ' || COALESCE(s.city, '') || ' ' || COALESCE(a.email, s.owner_email, '') || ' ' || s.phone) LIKE ? " +
      "ORDER BY s.created_at DESC LIMIT 300"
  ).bind(q).all();
  return json({ clients: r.results });
}

async function adminClient(env, request, shopId) {
  await adminAuth(env, request);
  const db = env.DB;
  const shop = await db.prepare("SELECT * FROM shops WHERE id = ?").bind(shopId).first();
  if (!shop) fail(404, "no_shop", "No shop with that id.");
  const [owner, lics, pcs, orders, log, devs] = await db.batch([
    db.prepare("SELECT email, name, created_at, last_login_at, trial_used_at FROM accounts WHERE id = ?").bind(shop.account_id || ""),
    db.prepare("SELECT id, plan, valid_until, grace_days, status, COALESCE(seats, 1) AS pcs, issued_on, created_at, activated_at, last_checkin_at, app_version, transfers FROM licences WHERE shop_id = ? ORDER BY created_at DESC").bind(shop.id),
    db.prepare("SELECT p.licence_id, p.machine_hash, p.added_at, p.last_checkin_at, p.app_version, p.pc_name, p.pc_no FROM licence_pcs p JOIN licences l ON l.id = p.licence_id WHERE l.shop_id = ? ORDER BY p.pc_no, p.added_at").bind(shop.id),
    db.prepare("SELECT id, package, plan, period, pcs, amount, method, reference, status, note, created_at, decided_at FROM orders WHERE shop_id = ? ORDER BY created_at DESC LIMIT 100").bind(shop.id),
    db.prepare("SELECT at, actor, kind, licence_id, pcs, pc, note FROM key_log WHERE shop_id = ? ORDER BY id DESC LIMIT 100").bind(shop.id),
    db.prepare("SELECT name, machine_hash, last_seen FROM devices WHERE shop_id = ? AND kind = 'desktop' AND machine_hash IS NOT NULL ORDER BY last_seen DESC").bind(shop.id),
  ]);
  const names = {};
  for (const d of devs.results) if (!names[d.machine_hash]) names[d.machine_hash] = d.name;
  const licences = lics.results.map((l) => ({ ...l, state: licenceState(l.valid_until, l.grace_days, l.status),
    activated_pcs: pcs.results.filter((p) => p.licence_id === l.id).map((p) => ({ pc: shortPc(p.machine_hash), name: p.pc_name || names[p.machine_hash] || "Shop PC", no: p.pc_no,
      added_at: p.added_at, last_checkin_at: p.last_checkin_at, app_version: p.app_version })) }));
  const o = owner.results[0] || null;
  return json({
    shop: { id: shop.id, name: shop.name, city: shop.city, area_type: shop.area_type, plan: shop.plan, phone: shop.phone || "", owner_email: shop.owner_email || "",
      created_at: shop.created_at, ledger_sync: !!shop.ledger_sync },
    keys: await shopKeys(env, shop.id),
    owner: o ? o : (shop.owner_email ? { email: shop.owner_email, name: "", created_at: null, last_login_at: null } : null),
    licences,
    orders: orders.results,
    paid_total: orders.results.filter((x) => x.status === "approved").reduce((a, x) => a + x.amount, 0),
    key_log: log.results,
  });
}

async function adminKeyLog(env, request, url) {
  await adminAuth(env, request);
  const shop = url.searchParams.get("shop");
  const r = shop
    ? await env.DB.prepare("SELECT k.*, s.name AS shop_name FROM key_log k LEFT JOIN shops s ON s.id = k.shop_id WHERE k.shop_id = ? ORDER BY k.id DESC LIMIT 300").bind(shop).all()
    : await env.DB.prepare("SELECT k.*, s.name AS shop_name FROM key_log k LEFT JOIN shops s ON s.id = k.shop_id ORDER BY k.id DESC LIMIT 300").all();
  return json({ log: r.results });
}

// Every job of the shop today, from all its PCs, for the "Shop today" screen on each PC.
async function desktopShopDay(env, request, url) {
  const dev = await setupDevice(env, request);
  const day = url.searchParams.get("day") || todayIso();
  if (!isDay(day)) fail(400, "bad_request", "day must be YYYY-MM-DD");
  const shop = await env.DB.prepare("SELECT ledger_sync FROM shops WHERE id = ?").bind(dev.shop_id).first();
  const db = env.DB;
  const [per, toks] = await db.batch([
    db.prepare("SELECT d.pc, d.jobs, d.delivered, d.billed, d.cash_in, d.cash_out, d.digital_in, d.new_udhaar, d.closed, d.updated_at, d.pages, d.stock, " +
      "(SELECT v.name FROM devices v WHERE v.shop_id = d.shop_id AND v.kind = 'desktop' AND substr(v.machine_hash, 1, 16) = d.pc ORDER BY v.last_seen DESC LIMIT 1) AS name " +
      "FROM daily_totals d WHERE d.shop_id = ? AND d.day = ? ORDER BY d.pc").bind(dev.shop_id, day),
    db.prepare("SELECT token_no, time, services, total, paid, status, pc, pages, pay, customer, staff FROM token_lines WHERE shop_id = ? AND day = ? ORDER BY time DESC, token_no DESC LIMIT 1500").bind(dev.shop_id, day),
  ]);
  const me = dev.machine_hash ? dev.machine_hash.slice(0, 16) : dev.id;
  return json({
    day, this_pc: me,
    pcs: per.results.map((x, i) => ({ pc: x.pc, name: x.name || ("PC " + (i + 1)), this_pc: x.pc === me, jobs: x.jobs, billed: x.billed,
      cash_in: x.cash_in, digital_in: x.digital_in, new_udhaar: x.new_udhaar, closed: !!x.closed, updated_at: x.updated_at,
      pages: x.pages || 0, stock_low: x.stock ? JSON.parse(x.stock) : [] })),
    tokens: toks.results.map((k) => ({ token_no: k.token_no, time: k.time, services: k.services, total: k.total, paid: k.paid, status: k.status,
      pc: k.pc, pc_name: pcName(per.results, k.pc), this_pc: k.pc === me, pages: k.pages, pay: k.pay, customer: shop && shop.ledger_sync ? k.customer : "", staff: k.staff })),
  });
}

// ------------------------------------------------------------------ shop setup shared by a shop's PCs
// rate_list, doc_presets, cert_header and shop_profile are kept once per shop. A PC sends a change with
// the rev it last saw; if another PC changed the same item since, the newer copy wins and the PC is told.
const SETUP_KEYS = ["rate_list", "doc_presets", "cert_header", "shop_profile", "paper_types"];
const SETUP_MAX_CHARS = 700000;

async function setupSince(env, shopId, since) {
  const r = await env.DB.prepare("SELECT key, value, rev, updated_at, pc_name FROM shop_settings WHERE shop_id = ? AND rev > ? ORDER BY rev")
    .bind(shopId, since).all();
  const top = await env.DB.prepare("SELECT COALESCE(MAX(rev), 0) AS rev FROM shop_settings WHERE shop_id = ?").bind(shopId).first();
  return { rev: top.rev, items: r.results.map((x) => ({ key: x.key, value: JSON.parse(x.value), rev: x.rev, updated_at: x.updated_at, by: x.pc_name })) };
}

async function setupDevice(env, request) {
  const dev = await desktopAuth(env, request);
  if (dev.licence_id) {
    const l = await env.DB.prepare("SELECT valid_until, grace_days, status FROM licences WHERE id = ?").bind(dev.licence_id).first();
    const st = l ? licenceState(l.valid_until, l.grace_days, l.status) : "revoked";
    if (st === "revoked" || st === "expired") fail(402, "licence_inactive", "This PC's licence is not active, so the shop setup isn't shared. Renew to continue.");
  }
  return dev;
}

async function desktopSetupGet(env, request, url) {
  const dev = await setupDevice(env, request);
  const since = int(url.searchParams.get("since") || 0, "since", 0, 1e12);
  return json(await setupSince(env, dev.shop_id, since));
}

async function desktopSetupPush(env, request) {
  const dev = await setupDevice(env, request);
  if (dev.licence_id && dev.machine_hash) {
    const lp = await env.DB.prepare("SELECT pc_no, pc_name FROM licence_pcs WHERE licence_id = ? AND machine_hash = ?").bind(dev.licence_id, dev.machine_hash).first();
    if (lp && lp.pc_no > 1) fail(403, "main_pc_only", "Rates and shop settings are changed on the shop's Main PC; " + (lp.pc_name || "this PC") + " takes them from there.");
  }
  await rateLimit(env, "setup:" + dev.id, 30, 60);
  const b = await body(request);
  const pc = dev.machine_hash ? dev.machine_hash.slice(0, 16) : dev.id;
  const results = await applySetup(env, dev.shop_id, b.changes, SETUP_KEYS, pc, dev.name || "Shop PC");
  if (results.some((r) => r.applied)) await audit(env, "desktop", "setup_shared", dev.shop_id + " " + results.filter((r) => r.applied).map((r) => r.key).join(","));
  const since = int(b.since || 0, "since", 0, 1e12);
  return json({ results, ...(await setupSince(env, dev.shop_id, since)) });
}

// Saves shared setup items; a change made from an older copy (base_rev) is refused, and the caller gets the newer one.
async function applySetup(env, shopId, rawChanges, allowed, pc, byName) {
  const changes = Array.isArray(rawChanges) ? rawChanges.slice(0, SETUP_KEYS.length) : [];
  const t = nowIso();
  const results = [];
  for (const c of changes) {
    const key = String(c && c.key || "");
    if (allowed.indexOf(key) < 0) fail(400, "bad_request", "Unknown setup item " + key);
    if (key === "rate_list" && !Array.isArray(c.value)) fail(400, "bad_request", "The rate list should be a list.");
    const value = JSON.stringify(c.value === undefined ? null : c.value);
    if (value.length > SETUP_MAX_CHARS) fail(413, "too_large", "The " + key + " is too large to share (logos may be too big).");
    const base = int(c.base_rev || 0, "base_rev", 0, 1e12);
    const top = await env.DB.prepare("SELECT COALESCE(MAX(rev), 0) + 1 AS rev FROM shop_settings WHERE shop_id = ?").bind(shopId).first();
    let changed = 0;
    if (base === 0) {
      changed = (await env.DB.prepare("INSERT INTO shop_settings(shop_id, key, value, rev, updated_at, pc, pc_name) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(shop_id, key) DO NOTHING")
        .bind(shopId, key, value, top.rev, t, pc, byName).run()).meta.changes;
    } else {
      changed = (await env.DB.prepare("UPDATE shop_settings SET value = ?, rev = ?, updated_at = ?, pc = ?, pc_name = ? WHERE shop_id = ? AND key = ? AND rev = ?")
        .bind(value, top.rev, t, pc, byName, shopId, key, base).run()).meta.changes;
    }
    results.push({ key, applied: changed > 0, rev: changed > 0 ? top.rev : null });
  }
  return results;
}

const OWNER_SETUP_KEYS = ["rate_list", "paper_types"];

// The counter phone (the shop owner's account) reads and changes the shop's rates.
async function ownerSetup(env, request, shopId, url) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  if (request.method === "GET") {
    const since = int(url.searchParams.get("since") || 0, "since", 0, 1e12);
    return json(await setupSince(env, shop.id, since));
  }
  await rateLimit(env, "osetup:" + s.account_id, 30, 60);
  const b = await body(request);
  const results = await applySetup(env, shop.id, b.changes, OWNER_SETUP_KEYS, "phone", "Counter phone");
  if (results.some((r) => r.applied)) await audit(env, s.email, "setup_shared", shop.id + " phone " + results.filter((r) => r.applied).map((r) => r.key).join(","));
  const since = int(b.since || 0, "since", 0, 1e12);
  return json({ results, ...(await setupSince(env, shop.id, since)) });
}

// ------------------------------------------------------------------ counter phone: collect a bill from a PC's job

const COLLECT_METHODS = ["cash", "easypaisa", "jazzcash", "raast", "bank", "card", "udhaar"];

async function ownerCollect(env, request, shopId) {
  const s = await ownerAuth(env, request);
  const shop = await ownedShop(env, s, shopId);
  await rateLimit(env, "collect:" + s.account_id, 120, 600);
  const b = await body(request);
  const pc = str(b.pc, "pc", 40, true);
  const day = String(b.day || todayIso());
  if (!isDay(day)) fail(400, "bad_request", "day must be YYYY-MM-DD");
  const tokenNo = int(b.token_no, "token_no", 1, 100000);
  const method = String(b.method || "cash");
  if (COLLECT_METHODS.indexOf(method) < 0) fail(400, "bad_request", "Payment method: " + COLLECT_METHODS.join(", "));
  const amount = Number(b.amount);
  if (!(amount > 0) || amount > 10000000) fail(400, "bad_request", "Enter the amount.");
  const customer = str(b.customer, "Customer name", 60);
  if (method === "udhaar" && !customer) fail(400, "bad_request", "Udhaar needs the customer's name.");
  const line = await env.DB.prepare("SELECT token_no FROM token_lines WHERE shop_id = ? AND pc = ? AND day = ? AND token_no = ?").bind(shop.id, pc, day, tokenNo).first();
  if (!line) fail(404, "no_token", "That token isn't on the shop's list yet. Wait a minute for the PC to send it.");
  const ref = /^[a-z0-9]{4,30}$/.test(String(b.ref || "")) ? String(b.ref) : "";
  if (ref) {
    const seen = await env.DB.prepare("SELECT id FROM shop_commands WHERE shop_id = ? AND kind = 'collect' AND json_extract(payload, '$.ref') = ?").bind(shop.id, ref).first();
    if (seen) return json({ ok: true, id: seen.id, repeat: true, message: "Already sent to the PC." });
  }
  const payload = JSON.stringify({ day, token_no: tokenNo, method, amount: Math.round(amount * 100) / 100, customer, note: str(b.note, "note", 80), ref });
  const r = await env.DB.prepare("INSERT INTO shop_commands(shop_id, pc, kind, payload, created_at, created_by) VALUES (?, ?, 'collect', ?, ?, ?)")
    .bind(shop.id, pc, payload, nowIso(), s.email).run();
  return json({ ok: true, id: r.meta.last_row_id, message: "Sent to the PC. It records the payment within a minute." });
}

async function desktopCommands(env, request) {
  const dev = await desktopAuth(env, request);
  const pc = dev.machine_hash ? dev.machine_hash.slice(0, 16) : dev.id;
  const r = await env.DB.prepare("SELECT id, kind, payload, created_at, created_by FROM shop_commands WHERE shop_id = ? AND pc = ? AND done_at IS NULL ORDER BY id LIMIT 50")
    .bind(dev.shop_id, pc).all();
  return json({ commands: r.results.map((c) => ({ id: c.id, kind: c.kind, created_at: c.created_at, by: c.created_by, ...JSON.parse(c.payload) })) });
}

async function desktopCommandDone(env, request, id) {
  const dev = await desktopAuth(env, request);
  const pc = dev.machine_hash ? dev.machine_hash.slice(0, 16) : dev.id;
  const b = await body(request);
  await env.DB.prepare("UPDATE shop_commands SET done_at = ?, ok = ?, result = ? WHERE id = ? AND shop_id = ? AND pc = ?")
    .bind(nowIso(), b.ok ? 1 : 0, str(b.message, "message", 200), id, dev.shop_id, pc).run();
  return json({ ok: true });
}

// ------------------------------------------------------------------ support: updates, crash reports, feedback

const RELEASE_KEY = "app_release_desktop";

// The latest desktop version the admin published, for the app's update check.
async function appLatest(env) {
  const v = await setting(env, RELEASE_KEY);
  const r = v ? JSON.parse(v) : null;
  return json({ desktop: r }, 200, { "cache-control": "public, max-age=300" });
}

async function adminSaveRelease(env, request) {
  const actor = await adminAuth(env, request);
  const b = await body(request);
  const version = str(b.version, "Version", 20, true);
  if (!/^\d+\.\d+(\.\d+)?$/.test(version)) fail(400, "bad_request", "Version should look like 0.6.0.");
  const url = cleanUrl(b.url);
  if (!url || !/^https:\/\//i.test(url)) fail(400, "bad_request", "The download link must start with https://");
  const sha = String(b.sha256 || "").toLowerCase().trim();
  if (!/^[0-9a-f]{64}$/.test(sha)) fail(400, "bad_request", "Paste the installer's SHA-256 (64 letters and numbers), so PCs can check the download.");
  const r = { version, url, sha256: sha, notes: str(b.notes, "Notes", 600), mandatory: !!b.mandatory, published_at: nowIso() };
  await env.DB.prepare("INSERT INTO settings(key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at")
    .bind(RELEASE_KEY, JSON.stringify(r), nowIso()).run();
  await audit(env, actor, "release_published", "desktop " + version);
  return json({ desktop: r });
}

// Crash reports and feedback. A PC with a cloud key is linked to its shop; others are kept anonymous.
async function appReport(env, request, kind) {
  await rateLimit(env, "rep:" + clientIp(request), kind === "crash" ? 20 : 10, 3600);
  const len = Number(request.headers.get("content-length") || 0);
  if (len > 900000) fail(413, "too_large", "The report is too large. Send it without the screenshot.");
  const b = await body(request);
  let shopId = "", pcName = "";
  const tok = bearer(request);
  if (tok && tok.startsWith("cdk_")) {
    const d = await env.DB.prepare("SELECT shop_id, name FROM devices WHERE token_hash = ? AND removed_at IS NULL").bind(await sha256hex(tok)).first();
    if (d) { shopId = d.shop_id; pcName = d.name || ""; }
  }
  let shot = "";
  if (kind === "feedback" && b.screenshot) {
    shot = String(b.screenshot);
    if (shot.length > 800000 || !/^[A-Za-z0-9+/]+={0,2}$/.test(shot)) fail(400, "bad_request", "The screenshot should be a JPEG under 600 KB.");
  }
  const message = str(b.message, "Message", kind === "crash" ? 300 : 2000, kind === "feedback");
  await env.DB.prepare("INSERT INTO app_reports(kind, at, shop_id, pc_name, app, app_version, os, message, detail, contact, screenshot) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
    .bind(kind, nowIso(), shopId, pcName, b.app === "android" ? "android" : "desktop", str(b.app_version, "app_version", 20), str(b.os, "os", 80),
      message, str(b.detail, "detail", 8000), str(b.contact, "contact", 80), shot).run();
  return json({ ok: true, message: kind === "feedback" ? "Thank you. Mehrzad Technologies has your note." : "Report sent." });
}

async function adminReports(env, request, url) {
  await adminAuth(env, request);
  const kind = url.searchParams.get("kind") === "crash" ? "crash" : "feedback";
  const r = await env.DB.prepare("SELECT r.id, r.kind, r.at, r.shop_id, s.name AS shop_name, r.pc_name, r.app, r.app_version, r.os, r.message, r.detail, r.contact, " +
    "length(r.screenshot) > 0 AS has_screenshot, r.status FROM app_reports r LEFT JOIN shops s ON s.id = r.shop_id WHERE r.kind = ? ORDER BY r.id DESC LIMIT 200").bind(kind).all();
  return json({ reports: r.results });
}

async function adminReportShot(env, request, id) {
  await adminAuth(env, request);
  const r = await env.DB.prepare("SELECT screenshot FROM app_reports WHERE id = ?").bind(id).first();
  if (!r || !r.screenshot) fail(404, "no_screenshot", "No screenshot.");
  return json({ jpeg_base64: r.screenshot });
}

async function adminReportStatus(env, request, id) {
  await adminAuth(env, request);
  const b = await body(request);
  const st = ["new", "seen", "done"].indexOf(String(b.status)) >= 0 ? String(b.status) : "seen";
  await env.DB.prepare("UPDATE app_reports SET status = ? WHERE id = ?").bind(st, id).run();
  return json({ ok: true });
}

// ------------------------------------------------------------------ Word and Excel template library

const TPL_LAYOUTS = ["a4", "legal", "stamp", "letter"];

function tplJson(t, f) {
  return { id: t.id, folder: t.folder, title: t.title, description: t.description, kind: t.kind, layout: t.layout, tags: t.tags,
    source_name: t.source_name, source_url: t.source_url, checked_on: t.checked_on, status: t.status, version: t.version, updated_at: t.updated_at,
    file: f ? { id: f.id, name: f.name, size: f.size, complete: f.have === undefined ? true : f.have >= f.pieces } : null,
    url: f ? "/v1/jobs/files/" + f.id + "/" + encodeURIComponent(f.name) : null };
}

async function publicTemplates(env) {
  const r = await env.DB.prepare("SELECT t.*, f.id AS fid, f.name AS fname, f.size AS fsize, f.pieces, (SELECT COUNT(*) FROM job_file_pieces p WHERE p.file_id = f.id) AS have " +
    "FROM doc_templates t JOIN job_files f ON f.job_id = t.id WHERE t.status = 'published' ORDER BY t.folder, t.title").all();
  const out = r.results.filter((x) => x.have >= x.pieces).map((x) => tplJson(x, { id: x.fid, name: x.fname, size: x.fsize }));
  return json({ templates: out }, 200, { "cache-control": "public, max-age=300" });
}

async function adminTemplates(env, request) {
  await adminAuth(env, request);
  const r = await env.DB.prepare("SELECT t.*, f.id AS fid, f.name AS fname, f.size AS fsize, f.pieces, (SELECT COUNT(*) FROM job_file_pieces p WHERE p.file_id = f.id) AS have " +
    "FROM doc_templates t LEFT JOIN job_files f ON f.job_id = t.id ORDER BY t.folder, t.title").all();
  return json({ layouts: TPL_LAYOUTS, max_file_mb: JOB_FILE_MAX / 1048576, piece_chars: PIECE_CHARS,
    templates: r.results.map((x) => tplJson(x, x.fid ? { id: x.fid, name: x.fname, size: x.fsize, pieces: x.pieces, have: x.have } : null)) });
}

async function adminSaveTemplate(env, request) {
  const actor = await adminAuth(env, request);
  const b = await body(request);
  const t = nowIso();
  const layout = TPL_LAYOUTS.indexOf(String(b.layout)) >= 0 ? String(b.layout) : "a4";
  const checked = b.checked_on ? String(b.checked_on) : "";
  if (checked && !isDay(checked)) fail(400, "bad_request", "Last checked should be a date.");
  const v = { folder: str(b.folder, "Folder", 60, true), title: str(b.title, "Title", 120, true), description: str(b.description, "Description", 300),
    layout, tags: str(b.tags, "Tags", 120), source_name: str(b.source_name, "Source", 120), source_url: cleanUrl(b.source_url) || "", checked_on: checked,
    status: b.status === "published" ? "published" : "draft" };
  let id = str(b.id, "id", 40);
  const old = id ? await env.DB.prepare("SELECT * FROM doc_templates WHERE id = ?").bind(id).first() : null;
  if (id && !old && !b.create_with_id) fail(404, "no_template", "No template with that id.");
  if (!old) {
    id = b.create_with_id && /^tpl_[a-z0-9-]{3,40}$/.test(String(id)) ? id : randomId("tpl_", 9);
    await env.DB.prepare("INSERT INTO doc_templates(id, folder, title, description, kind, layout, tags, source_name, source_url, checked_on, status, version, created_at, updated_at) " +
      "VALUES (?, ?, ?, ?, 'docx', ?, ?, ?, ?, ?, ?, 1, ?, ?)")
      .bind(id, v.folder, v.title, v.description, v.layout, v.tags, v.source_name, v.source_url, v.checked_on, v.status, t, t).run();
  } else {
    await env.DB.prepare("UPDATE doc_templates SET folder = ?, title = ?, description = ?, layout = ?, tags = ?, source_name = ?, source_url = ?, checked_on = ?, status = ?, version = version + 1, updated_at = ? WHERE id = ?")
      .bind(v.folder, v.title, v.description, v.layout, v.tags, v.source_name, v.source_url, v.checked_on, v.status, t, id).run();
  }
  await audit(env, actor, old ? "template_updated" : "template_added", id + " " + v.title.slice(0, 60));
  const row = await env.DB.prepare("SELECT * FROM doc_templates WHERE id = ?").bind(id).first();
  return json({ template: tplJson(row, null) });
}

async function adminDeleteTemplate(env, request, id) {
  const actor = await adminAuth(env, request);
  const t = await env.DB.prepare("SELECT title FROM doc_templates WHERE id = ?").bind(id).first();
  if (!t) fail(404, "no_template", "No template with that id.");
  await deleteJobFiles(env, "job_id = ?", id);
  await env.DB.prepare("DELETE FROM doc_templates WHERE id = ?").bind(id).run();
  await audit(env, actor, "template_deleted", id + " " + t.title.slice(0, 60));
  return json({ ok: true });
}

// ------------------------------------------------------------------ Job Portal
// Government jobs, results, admissions, scholarships and notices, posted by Mehrzad Technologies on
// /admin and read by every shop (desktop, phone, website). Nothing here needs a new app release:
// the apps fetch this list and the forms on demand.

const JOB_KINDS = ["job", "result", "admit_card", "admission", "scholarship", "notice"];
const PROVINCES = ["All Pakistan", "Federal / Islamabad", "Punjab", "Sindh", "Khyber Pakhtunkhwa", "Balochistan",
  "Azad Kashmir", "Gilgit-Baltistan"];
const JOB_FILE_MAX = 6 * 1024 * 1024;
const PIECE_CHARS = 500000; // base64 characters per stored piece (a multiple of 4)
const MAX_FILES_PER_JOB = 6;
const JOB_FILE_TYPES = {
  "application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp",
  "application/msword": "doc", "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
};
// A post with no last date stays up this many days after it was published.
const NO_DATE_DAYS = 30;
const LIVE_SQL = "j.status = 'published' AND COALESCE(j.last_date, date(j.published_on, '+" + NO_DATE_DAYS + " days')) >= ?";

function cleanUrl(v) {
  const s = str(v, "Link", 400);
  if (!s) return "";
  if (!/^https?:\/\/[^\s<>"]+$/i.test(s)) fail(400, "bad_request", "The link should start with https://");
  return s;
}

function b64ToBytes(s) {
  if (typeof Uint8Array.fromBase64 === "function") return Uint8Array.fromBase64(s);
  return unb64(s);
}

function jobJson(j, files) {
  const end = j.last_date || (j.published_on ? addDays(j.published_on, NO_DATE_DAYS) : null);
  return {
    id: j.id, kind: j.kind, title: j.title, department: j.department, test_body: j.test_body, province: j.province,
    district: j.district, posts: j.posts, qualification: j.qualification, age_limit: j.age_limit, fee: j.fee,
    how_to_apply: j.how_to_apply, official_url: j.official_url, last_date: j.last_date, published_on: j.published_on,
    status: j.status, updated_at: j.updated_at, days_left: end ? daysLeft(end) : null,
    is_new: !!j.published_on && daysLeft(j.published_on) >= -3,
    files: (files || []).map((f) => ({ id: f.id, name: f.name, mime: f.mime, size: f.size, label: f.label,
      complete: f.have === undefined ? true : f.have >= f.pieces,
      url: "/v1/jobs/files/" + f.id + "/" + encodeURIComponent(f.name) })),
  };
}

function groupFiles(rows) {
  const by = {};
  for (const f of rows) (by[f.job_id] = by[f.job_id] || []).push(f);
  return by;
}

const COMPLETE_SQL = "(SELECT COUNT(*) FROM job_file_pieces p WHERE p.file_id = f.id) >= f.pieces";

async function publicJobs(env) {
  const t = todayIso();
  const [jobs, files] = await env.DB.batch([
    env.DB.prepare("SELECT j.* FROM jobs j WHERE " + LIVE_SQL + " ORDER BY COALESCE(j.last_date, '9999-12-31'), j.published_on DESC LIMIT 500").bind(t),
    env.DB.prepare("SELECT f.id, f.job_id, f.name, f.mime, f.size, f.label FROM job_files f JOIN jobs j ON j.id = f.job_id WHERE " + LIVE_SQL +
      " AND " + COMPLETE_SQL + " ORDER BY f.created_at").bind(t),
  ]);
  const by = groupFiles(files.results);
  const list = jobs.results.map((j) => jobJson(j, by[j.id]));
  const version = list.reduce((a, j) => (j.updated_at > a ? j.updated_at : a), "") + "/" + list.length;
  return json({ version, today: t, kinds: JOB_KINDS, provinces: PROVINCES, jobs: list }, 200, { "cache-control": "public, max-age=60" });
}

async function publicJob(env, id) {
  const j = await env.DB.prepare("SELECT * FROM jobs j WHERE j.id = ? AND j.status = 'published'").bind(id).first();
  if (!j) fail(404, "no_job", "This post was removed.");
  const files = await env.DB.prepare("SELECT f.id, f.job_id, f.name, f.mime, f.size, f.label FROM job_files f WHERE f.job_id = ? AND " + COMPLETE_SQL + " ORDER BY f.created_at").bind(id).all();
  const out = jobJson(j, files.results);
  out.expired = out.days_left !== null && out.days_left < 0;
  return json({ job: out });
}

async function jobFile(env, request, ctx, fileId) {
  // The file must still be on a published post; the bytes may come from Cloudflare's cache.
  const f = await env.DB.prepare("SELECT f.* FROM job_files f WHERE f.id = ? AND (EXISTS (SELECT 1 FROM jobs j WHERE j.id = f.job_id AND j.status = 'published') " +
    "OR EXISTS (SELECT 1 FROM doc_templates t WHERE t.id = f.job_id AND t.status = 'published'))").bind(fileId).first();
  if (!f) fail(404, "no_file", "This form was removed.");
  const cache = typeof caches !== "undefined" ? caches.default : null;
  const key = new Request(new URL(request.url).origin + "/v1/jobs/files/" + fileId);
  if (cache) {
    const hit = await cache.match(key);
    if (hit) return hit;
  }
  const pieces = await env.DB.prepare("SELECT n, data FROM job_file_pieces WHERE file_id = ? ORDER BY n").bind(fileId).all();
  if (pieces.results.length < f.pieces) fail(404, "no_file", "This form is still uploading. Try again in a minute.");
  const parts = pieces.results.map((p) => b64ToBytes(p.data));
  const safeName = f.name.replace(/[^A-Za-z0-9._ -]/g, "_").slice(0, 100) || "form";
  const res = new Response(new Blob(parts, { type: f.mime }), { headers: {
    "content-type": f.mime, "content-disposition": "inline; filename=\"" + safeName + "\"",
    "cache-control": "public, max-age=604800, immutable", "x-content-type-options": "nosniff",
  } });
  if (cache && ctx) ctx.waitUntil(cache.put(key, res.clone()));
  return res;
}

async function adminJobs(env, request) {
  await adminAuth(env, request);
  const [jobs, files] = await env.DB.batch([
    env.DB.prepare("SELECT j.* FROM jobs j ORDER BY j.updated_at DESC LIMIT 500"),
    env.DB.prepare("SELECT f.id, f.job_id, f.name, f.mime, f.size, f.label, f.pieces, (SELECT COUNT(*) FROM job_file_pieces p WHERE p.file_id = f.id) AS have FROM job_files f ORDER BY f.created_at"),
  ]);
  const by = groupFiles(files.results);
  return json({ kinds: JOB_KINDS, provinces: PROVINCES, max_file_mb: JOB_FILE_MAX / 1048576, piece_chars: PIECE_CHARS,
    file_types: Object.keys(JOB_FILE_TYPES), jobs: jobs.results.map((j) => jobJson(j, by[j.id])) });
}

async function adminSaveJob(env, request) {
  const actor = await adminAuth(env, request);
  const b = await body(request);
  const t = nowIso();
  const kind = String(b.kind || "job");
  if (JOB_KINDS.indexOf(kind) < 0) fail(400, "bad_request", "Choose a type: " + JOB_KINDS.join(", "));
  const province = String(b.province || "All Pakistan");
  if (PROVINCES.indexOf(province) < 0) fail(400, "bad_request", "Choose a province from the list.");
  const status = b.status === "published" ? "published" : "draft";
  let last = b.last_date ? String(b.last_date) : null;
  if (last && !isDay(last)) fail(400, "bad_request", "Last date should be a date.");
  if (!last && (kind === "job" || kind === "admission") && status === "published") fail(400, "bad_request", "Jobs and admissions need a last date.");
  const posts = b.posts === undefined || b.posts === null || b.posts === "" ? null : int(b.posts, "Posts", 0, 1000000);
  const v = {
    kind, province, status, last_date: last, posts,
    title: str(b.title, "Title", 160, true), department: str(b.department, "Department", 120), test_body: str(b.test_body, "Test by", 40),
    district: str(b.district, "District", 60), qualification: str(b.qualification, "Qualification", 800), age_limit: str(b.age_limit, "Age limit", 80),
    fee: str(b.fee, "Fee", 120), how_to_apply: str(b.how_to_apply, "How to apply", 1500), official_url: cleanUrl(b.official_url),
  };
  let id = str(b.id, "id", 40);
  let old = id ? await env.DB.prepare("SELECT * FROM jobs WHERE id = ?").bind(id).first() : null;
  if (id && !old) fail(404, "no_job", "No post with that id.");
  const publishedOn = status === "published" ? (old && old.published_on ? old.published_on : todayIso()) : (old ? old.published_on : null);
  if (!old) {
    id = randomId("job_", 9);
    await env.DB.prepare("INSERT INTO jobs(id, kind, title, department, test_body, province, district, posts, qualification, age_limit, fee, how_to_apply, official_url, last_date, published_on, status, created_by, created_at, updated_at) " +
      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
      .bind(id, v.kind, v.title, v.department, v.test_body, v.province, v.district, v.posts, v.qualification, v.age_limit, v.fee, v.how_to_apply,
        v.official_url, v.last_date, publishedOn, v.status, actor, t, t).run();
  } else {
    await env.DB.prepare("UPDATE jobs SET kind = ?, title = ?, department = ?, test_body = ?, province = ?, district = ?, posts = ?, qualification = ?, age_limit = ?, fee = ?, " +
      "how_to_apply = ?, official_url = ?, last_date = ?, published_on = ?, status = ?, updated_at = ? WHERE id = ?")
      .bind(v.kind, v.title, v.department, v.test_body, v.province, v.district, v.posts, v.qualification, v.age_limit, v.fee, v.how_to_apply,
        v.official_url, v.last_date, publishedOn, v.status, t, id).run();
  }
  await audit(env, actor, old ? "job_updated" : "job_added", id + " " + v.status + " " + v.title.slice(0, 60));
  const j = await env.DB.prepare("SELECT * FROM jobs WHERE id = ?").bind(id).first();
  return json({ job: jobJson(j, []) });
}

async function deleteJobFiles(env, where, param) {
  await env.DB.batch([
    env.DB.prepare("DELETE FROM job_file_pieces WHERE file_id IN (SELECT id FROM job_files WHERE " + where + ")").bind(param),
    env.DB.prepare("DELETE FROM job_files WHERE " + where).bind(param),
  ]);
}

async function adminDeleteJob(env, request, id) {
  const actor = await adminAuth(env, request);
  const j = await env.DB.prepare("SELECT title FROM jobs WHERE id = ?").bind(id).first();
  if (!j) fail(404, "no_job", "No post with that id.");
  await deleteJobFiles(env, "job_id = ?", id);
  await env.DB.prepare("DELETE FROM jobs WHERE id = ?").bind(id).run();
  await audit(env, actor, "job_deleted", id + " " + j.title.slice(0, 60));
  return json({ ok: true });
}

async function adminAddJobFile(env, request, jobId) {
  const actor = await adminAuth(env, request);
  const isTpl = jobId.startsWith("tpl_");
  const j = await env.DB.prepare(isTpl ? "SELECT id FROM doc_templates WHERE id = ?" : "SELECT id FROM jobs WHERE id = ?").bind(jobId).first();
  if (!j) fail(404, "no_job", "Save the post first.");
  const b = await body(request);
  const mime = String(b.mime || "").toLowerCase();
  if (!JOB_FILE_TYPES[mime]) fail(400, "bad_type", "Upload a PDF, a picture (JPG, PNG) or a Word file.");
  const size = int(b.size, "size", 1, JOB_FILE_MAX + 1);
  if (size > JOB_FILE_MAX) fail(413, "too_large", "Files can be up to " + (JOB_FILE_MAX / 1048576) + " MB. Make the PDF smaller, or put the official link instead.");
  const need = Math.ceil(Math.ceil(size / 3) * 4 / PIECE_CHARS);
  const pieces = int(b.pieces, "pieces", 1, 40);
  if (pieces !== need) fail(400, "bad_request", "pieces should be " + need);
  if (isTpl) await deleteJobFiles(env, "job_id = ?", jobId); // a template has one file: a new upload replaces it
  const n = await env.DB.prepare("SELECT COUNT(*) AS n FROM job_files WHERE job_id = ?").bind(jobId).first();
  if (n && n.n >= MAX_FILES_PER_JOB) fail(409, "too_many_files", "A post can have " + MAX_FILES_PER_JOB + " files. Remove one first.");
  let name = str(b.name, "File name", 100, true).replace(/[\\/:*?"<>|]/g, "_");
  const ext = JOB_FILE_TYPES[mime];
  if (!name.toLowerCase().endsWith("." + ext) && !(ext === "jpg" && /\.jpeg$/i.test(name))) name += "." + ext;
  const id = randomId("jf_", 9);
  await env.DB.prepare("INSERT INTO job_files(id, job_id, name, mime, size, pieces, label, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)")
    .bind(id, jobId, name, mime, size, pieces, str(b.label, "label", 60) || "Application form", nowIso()).run();
  if (isTpl) await env.DB.prepare("UPDATE doc_templates SET updated_at = ?, kind = ? WHERE id = ?").bind(nowIso(), ext, jobId).run();
  else await env.DB.prepare("UPDATE jobs SET updated_at = ? WHERE id = ?").bind(nowIso(), jobId).run();
  await audit(env, actor, "job_file_added", jobId + " " + name);
  return json({ file_id: id, pieces, piece_chars: PIECE_CHARS });
}

async function adminPutPiece(env, request, fileId, n) {
  await adminAuth(env, request);
  const len = Number(request.headers.get("content-length") || 0);
  if (len > PIECE_CHARS + 1000) fail(413, "too_large", "Piece is too large.");
  const f = await env.DB.prepare("SELECT id, job_id, pieces FROM job_files WHERE id = ?").bind(fileId).first();
  if (!f) fail(404, "no_file", "No such file.");
  const i = int(n, "piece", 0, f.pieces - 1);
  const data = (await request.text()).trim();
  if (!data || data.length > PIECE_CHARS || !/^[A-Za-z0-9+/]+={0,2}$/.test(data)) fail(400, "bad_request", "The piece is not base64 text.");
  if (i < f.pieces - 1 && data.length !== PIECE_CHARS) fail(400, "bad_request", "Every piece but the last has " + PIECE_CHARS + " characters.");
  await env.DB.prepare("INSERT OR REPLACE INTO job_file_pieces(file_id, n, data) VALUES (?, ?, ?)").bind(fileId, i, data).run();
  const have = await env.DB.prepare("SELECT COUNT(*) AS n FROM job_file_pieces WHERE file_id = ?").bind(fileId).first();
  if (have.n >= f.pieces) await env.DB.prepare(f.job_id.startsWith("tpl_") ? "UPDATE doc_templates SET updated_at = ? WHERE id = ?" : "UPDATE jobs SET updated_at = ? WHERE id = ?").bind(nowIso(), f.job_id).run();
  return json({ ok: true, have: have.n, pieces: f.pieces, complete: have.n >= f.pieces });
}

async function adminDeleteJobFile(env, request, fileId) {
  const actor = await adminAuth(env, request);
  const f = await env.DB.prepare("SELECT job_id, name FROM job_files WHERE id = ?").bind(fileId).first();
  if (!f) fail(404, "no_file", "No such file.");
  await deleteJobFiles(env, "id = ?", fileId);
  await env.DB.prepare("UPDATE jobs SET updated_at = ? WHERE id = ?").bind(nowIso(), f.job_id).run();
  await audit(env, actor, "job_file_deleted", f.job_id + " " + f.name);
  return json({ ok: true });
}

// ------------------------------------------------------------------ router

function corsHeaders(request) {
  const o = request.headers.get("origin");
  if (!o || CORS_ORIGINS.indexOf(o) < 0) return null;
  return { "access-control-allow-origin": o, "access-control-allow-methods": "GET, POST, DELETE, OPTIONS",
    "access-control-allow-headers": "authorization, content-type", "access-control-max-age": "86400", vary: "origin" };
}

async function route(request, env, url, ctx) {
  const p = url.pathname.replace(/\/+$/, "") || "/";
  const m = request.method;
  let x;
  if (p === "/" || p === "/v1" || p === "/v1/health") {
    const db = await env.DB.prepare("SELECT COUNT(*) AS n FROM shops").first().then(() => true, () => false);
    const google = String(env.GOOGLE_CLIENT_IDS || "").indexOf(".apps.googleusercontent.com") > 0;
    return json({ ok: db, service: "copydesk-api", version: VERSION, time: nowIso(), today: todayIso(), database: db,
      licence_signing: !!env.LICENCE_SIGNING_KEY, google_sign_in: google, admin: (env.ADMIN_TOKEN || "").length >= 24,
      admin_google: adminEmails(env).length > 0, email_sign_in: true, mail: mailReady(env), jobs: true }, db ? 200 : 503);
  }
  if (p === "/v1/licence-keys" && m === "GET") return json({ signing_key_id: keyId(env), keys: trustedKeys(env) });
  if (p === "/v1/plans" && m === "GET") return publicPlans(env);
  if (p === "/v1/jobs" && m === "GET") return publicJobs(env);
  if (p === "/v1/templates" && m === "GET") return publicTemplates(env);
  if (p === "/v1/admin/templates" && m === "GET") return adminTemplates(env, request);
  if (p === "/v1/admin/templates" && m === "POST") return adminSaveTemplate(env, request);
  if ((x = /^\/v1\/admin\/templates\/([A-Za-z0-9_-]+)\/delete$/.exec(p)) && m === "POST") return adminDeleteTemplate(env, request, x[1]);
  if (p === "/v1/app/latest" && m === "GET") return appLatest(env);
  if (p === "/v1/admin/app-release" && m === "POST") return adminSaveRelease(env, request);
  if (p === "/v1/reports/crash" && m === "POST") return appReport(env, request, "crash");
  if (p === "/v1/reports/feedback" && m === "POST") return appReport(env, request, "feedback");
  if (p === "/v1/admin/reports" && m === "GET") return adminReports(env, request, url);
  if ((x = /^\/v1\/admin\/reports\/(\d+)\/screenshot$/.exec(p)) && m === "GET") return adminReportShot(env, request, x[1]);
  if ((x = /^\/v1\/admin\/reports\/(\d+)\/status$/.exec(p)) && m === "POST") return adminReportStatus(env, request, x[1]);
  if ((x = /^\/v1\/jobs\/files\/([A-Za-z0-9_-]+)(\/[^/]*)?$/.exec(p)) && m === "GET") return jobFile(env, request, ctx, x[1]);
  if ((x = /^\/v1\/jobs\/([A-Za-z0-9_-]+)$/.exec(p)) && m === "GET") return publicJob(env, x[1]);
  if (p === "/v1/admin/jobs" && m === "GET") return adminJobs(env, request);
  if (p === "/v1/admin/jobs" && m === "POST") return adminSaveJob(env, request);
  if ((x = /^\/v1\/admin\/jobs\/([A-Za-z0-9_-]+)\/delete$/.exec(p)) && m === "POST") return adminDeleteJob(env, request, x[1]);
  if ((x = /^\/v1\/admin\/jobs\/([A-Za-z0-9_-]+)\/files$/.exec(p)) && m === "POST") return adminAddJobFile(env, request, x[1]);
  if ((x = /^\/v1\/admin\/job-files\/([A-Za-z0-9_-]+)\/pieces\/(\d+)$/.exec(p)) && m === "POST") return adminPutPiece(env, request, x[1], x[2]);
  if ((x = /^\/v1\/admin\/job-files\/([A-Za-z0-9_-]+)\/delete$/.exec(p)) && m === "POST") return adminDeleteJobFile(env, request, x[1]);
  if (p === "/v1/admin/plans" && m === "POST") return adminSavePlans(env, request);
  if (p === "/v1/admin/overview" && m === "GET") return adminOverview(env, request);
  if (p === "/v1/admin/clients" && m === "GET") return adminClients(env, request, url);
  if ((x = /^\/v1\/admin\/clients\/([A-Za-z0-9-]+)$/.exec(p)) && m === "GET") return adminClient(env, request, x[1]);
  if (p === "/v1/admin/key-log" && m === "GET") return adminKeyLog(env, request, url);
  if ((x = /^\/v1\/admin\/licences\/([A-Za-z0-9_-]+)\/pcs\/([a-f0-9]{16})\/free$/.exec(p)) && m === "POST") return adminFreePc(env, request, x[1], x[2]);
  if (p === "/v1/owner/portal" && m === "GET") return ownerPortal(env, request);
  if (p === "/v1/owner/shops" && m === "POST") return ownerCreateShop(env, request);
  if ((x = /^\/v1\/owner\/shops\/([A-Za-z0-9-]+)\/(trial|activation-key|orders|phone)$/.exec(p)) && m === "POST") {
    if (x[2] === "trial") return ownerStartTrial(env, request, x[1]);
    if (x[2] === "phone") return ownerSavePhone(env, request, x[1]);
    if (x[2] === "activation-key") return ownerNewKey(env, request, x[1]);
    return ownerPlaceOrder(env, request, x[1]);
  }
  if (p === "/v1/admin/orders" && m === "GET") return adminListOrders(env, request, url);
  if ((x = /^\/v1\/admin\/orders\/([A-Za-z0-9_-]+)\/(approve|reject)$/.exec(p)) && m === "POST") return adminDecideOrder(env, request, x[1], x[2] === "approve");
  if (p === "/v1/auth/google" && m === "POST") return authGoogle(env, request);
  if (p === "/v1/auth/register" && m === "POST") return authRegister(env, request);
  if (p === "/v1/auth/login" && m === "POST") return authLogin(env, request);
  if (p === "/v1/auth/forgot" && m === "POST") return authForgot(env, request);
  if (p === "/v1/auth/reset" && m === "POST") return authReset(env, request);
  if (p === "/v1/auth/verify" && m === "POST") return authVerify(env, request);
  if (p === "/v1/auth/resend-verify" && m === "POST") return authResendVerify(env, request);
  if (p === "/v1/admin/rules" && m === "POST") return adminSaveRules(env, request);
  if (p === "/v1/test/last-mail" && m === "GET" && env.MAIL_TEST_CAPTURE === "1") return json(JSON.parse((await setting(env, "test_last_mail")) || "null"));
  if (p === "/v1/auth/logout" && m === "POST") return authLogout(env, request);
  if (p === "/v1/owner/me" && m === "GET") return ownerMe(env, request);
  if ((x = /^\/v1\/owner\/shops\/([A-Za-z0-9-]+)\/snapshot$/.exec(p)) && m === "GET") return ownerSnapshot(env, request, x[1], url);
  if ((x = /^\/v1\/owner\/shops\/([A-Za-z0-9-]+)\/devices\/([A-Za-z0-9_-]+)$/.exec(p)) && m === "DELETE") return ownerRemoveDevice(env, request, x[1], x[2]);
  if (p === "/v1/desktop/activate" && m === "POST") return desktopActivate(env, request);
  if (p === "/v1/desktop/checkin" && m === "POST") return desktopCheckin(env, request);
  if (p === "/v1/desktop/sync" && m === "POST") return desktopSync(env, request);
  if (p === "/v1/desktop/setup" && m === "GET") return desktopSetupGet(env, request, url);
  if (p === "/v1/desktop/shop-day" && m === "GET") return desktopShopDay(env, request, url);
  if (p === "/v1/desktop/setup" && m === "POST") return desktopSetupPush(env, request);
  if (p === "/v1/desktop/commands" && m === "GET") return desktopCommands(env, request);
  if ((x = /^\/v1\/desktop\/commands\/(\d+)\/done$/.exec(p)) && m === "POST") return desktopCommandDone(env, request, x[1]);
  if ((x = /^\/v1\/owner\/shops\/([A-Za-z0-9-]+)\/setup$/.exec(p)) && (m === "GET" || m === "POST")) return ownerSetup(env, request, x[1], url);
  if ((x = /^\/v1\/owner\/shops\/([A-Za-z0-9-]+)\/collect$/.exec(p)) && m === "POST") return ownerCollect(env, request, x[1]);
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
    env.DB.prepare("DELETE FROM auth_tokens WHERE expires_at < ?").bind(new Date(Date.now() - 86400000).toISOString()),
  ]);
  // Posts that ended four months ago go, with their forms; so do uploads that never finished.
  const old = addDays(todayIso(), -120);
  await deleteJobFiles(env, "job_id IN (SELECT id FROM jobs WHERE COALESCE(last_date, published_on, substr(created_at, 1, 10)) < ?)", old);
  await env.DB.prepare("DELETE FROM jobs WHERE COALESCE(last_date, published_on, substr(created_at, 1, 10)) < ?").bind(old).run();
  await env.DB.prepare("DELETE FROM app_reports WHERE at < ?").bind(new Date(Date.now() - 180 * 86400000).toISOString()).run();
  await env.DB.prepare("DELETE FROM shop_commands WHERE created_at < ?").bind(new Date(Date.now() - 30 * 86400000).toISOString()).run();
  await deleteJobFiles(env, "created_at < ? AND (SELECT COUNT(*) FROM job_file_pieces p WHERE p.file_id = job_files.id) < pieces",
    new Date(Date.now() - 2 * 86400000).toISOString());
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const cors = corsHeaders(request);
    if (request.method === "OPTIONS") return new Response(null, { status: cors ? 204 : 403, headers: cors || {} });
    let res;
    try {
      res = await route(request, env, url, ctx);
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

