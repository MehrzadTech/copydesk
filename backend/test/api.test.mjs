// Runs the real Worker in Miniflare (workerd) with a local D1. `npm test`
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { generateKeyPairSync, createSign, randomBytes } from "node:crypto";
import { spawn } from "node:child_process";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const ADMIN = "test-admin-token-0123456789abcdef";
const CLIENT_ID = "test-web-client.apps.googleusercontent.com";

const ed = generateKeyPairSync("ed25519");
const edPriv = ed.privateKey.export({ format: "der", type: "pkcs8" }).toString("base64");
const edPub = ed.publicKey.export({ format: "der", type: "spki" }).subarray(-32).toString("base64");
const rsa = generateKeyPairSync("rsa", { modulusLength: 2048 });
const jwk = { ...rsa.publicKey.export({ format: "jwk" }), kid: "test-kid", alg: "RS256", use: "sig" };

function googleToken(claims, kid = "test-kid", key = rsa.privateKey) {
  const enc = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
  const now = Math.floor(Date.now() / 1000);
  const head = enc({ alg: "RS256", kid, typ: "JWT" });
  const body = enc({ iss: "https://accounts.google.com", aud: CLIENT_ID, iat: now, exp: now + 3600,
    email_verified: true, ...claims });
  const s = createSign("RSA-SHA256").update(head + "." + body).sign(key).toString("base64url");
  return head + "." + body + "." + s;
}

let server = null;
let base = "";
const state = mkdtempSync(join(tmpdir(), "copydesk-api-"));

function writeVars(trusted) {
  const vars = {
    ADMIN_TOKEN: ADMIN, LICENCE_SIGNING_KEY: edPriv, SIGNING_PUBLIC_KEY: edPub, SIGNING_KEY_ID: "mt-cloud-2027",
    ADMIN_EMAILS: "Boss@Example.com, second@example.com", MAIL_TEST_CAPTURE: "1",
    GOOGLE_CLIENT_IDS: CLIENT_ID, GOOGLE_JWKS: JSON.stringify({ keys: [jwk] }), TRUSTED_KEYS: JSON.stringify(trusted),
    PACKAGES: JSON.stringify([{ id: "basic", name: "Basic", plan: "counter", month: 3000, quarter: 8500, year: 30000 },
      { id: "pro", name: "Pro", plan: "pro", month: 5000, quarter: 0, year: 0 }]),
  };
  writeFileSync(join(state, ".dev.vars"), Object.entries(vars).map(([k, v]) => k + "='" + v + "'").join("\n") + "\n");
}

function wrangler(args, opts = {}) {
  return spawn(process.execPath, [join(root, "node_modules", "wrangler", "bin", "wrangler.js"), ...args],
    { cwd: root, env: { ...process.env, WRANGLER_SEND_METRICS: "false", CI: "1" }, ...opts });
}

function runOnce(args) {
  return new Promise((resolve, reject) => {
    const p = wrangler(args, { stdio: ["ignore", "pipe", "pipe"] });
    let out = "";
    p.stdout.on("data", (d) => (out += d));
    p.stderr.on("data", (d) => (out += d));
    p.on("exit", (code) => (code === 0 ? resolve(out) : reject(new Error(out))));
  });
}

async function startServer(trusted) {
  if (server) await stopServer();
  writeVars(trusted);
  const port = 18700 + Math.floor(Math.random() * 1000);
  server = wrangler(["dev", "--local", "--port", String(port), "--ip", "127.0.0.1", "--persist-to", join(state, "persist"),
    "--env-file", join(state, ".dev.vars"), "--show-interactive-dev-session=false"], { stdio: ["ignore", "pipe", "pipe"] });
  let log = "";
  server.stdout.on("data", (d) => { log += d; if (process.env.SHOWLOG) process.stderr.write(d); });
  server.stderr.on("data", (d) => { log += d; if (process.env.SHOWLOG) process.stderr.write(d); });
  base = "http://127.0.0.1:" + port;
  for (let i = 0; i < 120; i++) {
    try {
      const r = await fetch(base + "/v1/health");
      if (r.ok) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error("wrangler dev did not start:\n" + log);
}

async function stopServer() {
  if (!server) return;
  const p = server;
  server = null;
  await new Promise((resolve) => { p.on("exit", resolve); p.kill("SIGTERM"); setTimeout(resolve, 5000); });
}

async function call(method, path, { body, token, headers } = {}) {
  const h = { ...(headers || {}) };
  if (body !== undefined) h["content-type"] = "application/json";
  if (token) h.authorization = "Bearer " + token;
  const r = await fetch(base + path, { method, headers: h, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await r.text();
  let data = null;
  try { data = JSON.parse(text); } catch { data = text; }
  return { status: r.status, data };
}

const MACHINE = "ABCD-EFGH-IJKL-MNOP";
const shared = {};

before(async () => {
  await runOnce(["d1", "execute", "copydesk-db", "--local", "--persist-to", join(state, "persist"), "--file", join(root, "schema.sql")]);
  await startServer({});
});

after(async () => { await stopServer(); });

test("health answers", async () => {
  const r = await call("GET", "/v1/health");
  assert.equal(r.status, 200);
  assert.equal(r.data.ok, true);
});

test("admin routes need the admin token", async () => {
  assert.equal((await call("GET", "/v1/admin/shops")).status, 401);
  assert.equal((await call("GET", "/v1/admin/shops", { token: "wrong" })).status, 401);
  assert.equal((await call("GET", "/v1/admin/shops", { token: ADMIN })).status, 200);
});

test("full flow: shop, licence, activation, check-in, sync, owner sign-in, snapshot, renew, revoke", async () => {
  let r = await call("POST", "/v1/admin/shops", { token: ADMIN, body: { name: "Talani Photostate", city: "Jacobabad",
    owner_email: "Owner@Example.com", plan: "counter" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const shopId = r.data.shop.id;
  assert.equal(shopId, "JAC-0001");

  r = await call("POST", "/v1/admin/licences", { token: ADMIN, body: { shop_id: shopId, months: 12 } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const key = r.data.activation_key;
  const licenceId = r.data.licence_id;
  assert.match(key, /^[0-9A-Z]{5}(-[0-9A-Z]{5}){4}$/);

  r = await call("POST", "/v1/desktop/activate", { body: { activation_key: "bad", machine_code: MACHINE } });
  assert.equal(r.status, 400);

  r = await call("POST", "/v1/desktop/activate", { body: { activation_key: key.toLowerCase().replace(/-/g, " "),
    machine_code: MACHINE, app_version: "0.2.0", device_name: "Counter PC" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.licence.body.machine_fingerprint, MACHINE);
  assert.equal(r.data.licence.body.issuer_key_id, "mt-cloud-2027");
  assert.ok(r.data.code.startsWith("CDL1-"));
  let deviceKey = r.data.device_key;
  const lic = r.data.licence;
  shared.signed = lic;
  shared.code = r.data.code;

  // Same key on another PC is refused; on the same PC it is fine again.
  r = await call("POST", "/v1/desktop/activate", { body: { activation_key: key, machine_code: "ZZZZ-ZZZZ-ZZZZ-ZZZZ" } });
  assert.equal(r.status, 409);

  r = await call("POST", "/v1/desktop/checkin", { token: deviceKey, body: { licence: lic, machine_code: MACHINE, app_version: "0.2.0" } });
  assert.equal(r.status, 200);
  assert.equal(r.data.status, "ok");
  assert.equal(r.data.device_key, undefined);

  // Edited licence is refused.
  const edited = JSON.parse(JSON.stringify(lic));
  edited.body.valid_until = "2099-01-01";
  r = await call("POST", "/v1/desktop/checkin", { body: { licence: edited, machine_code: MACHINE } });
  assert.equal(r.status, 400);

  const today = (await call("GET", "/v1/health")).data.today;
  r = await call("POST", "/v1/desktop/sync", { token: deviceKey, body: {
    days: [{ day: today, totals: { jobs: 6, delivered: 3, billed: 1540, opening: 2000, cash_in: 850, cash_out: 150,
      digital_in: 500, new_udhaar: 300, udhaar_received: 0, udhaar_total: 9640, closed: false, counted: null,
      customer_phone: "03001234567" },
      tokens: [{ token_no: 1, time: "09:05", services: "ID copy x4", total: 180, paid: 180, status: "delivered", customer_name: "Ali" },
               { token_no: 2, time: "09:40", services: "B&W photocopy x35", total: 350, paid: 0, status: "ready" }] }],
    ledger_sync: true, ledger: [{ name: "Al-Noor Academy", balance: 2350, phone: "0300" }],
    capture_devices: [{ name: "Shop phone 1", last_seen: new Date().toISOString() }] } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.deepEqual(r.data.saved, [today]);

  r = await call("POST", "/v1/desktop/sync", { token: "cdk_wrong", body: { days: [] } });
  assert.equal(r.status, 401);

  // Owner signs in with Google; shop links by owner email.
  r = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "g-1", email: "owner@example.com", name: "Rashid" }), device_name: "Owner Pixel" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const session = r.data.token;
  assert.equal(r.data.shops.length, 1);
  assert.equal(r.data.shops[0].id, shopId);

  // Wrong audience, bad signature and unverified email are refused.
  assert.equal((await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "g-2", email: "x@example.com", aud: "other" }) } })).status, 401);
  const other = generateKeyPairSync("rsa", { modulusLength: 2048 }).privateKey;
  assert.equal((await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "g-2", email: "x@example.com" }, "test-kid", other) } })).status, 401);
  assert.equal((await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "g-3", email: "y@example.com", email_verified: false }) } })).status, 401);

  r = await call("GET", "/v1/owner/shops/" + shopId + "/snapshot", { token: session });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.totals.cash_in, 850);
  assert.equal(r.data.totals.udhaar_total, 9640);
  assert.equal(r.data.tokens.length, 2);
  assert.equal(r.data.ledger[0].name, "Al-Noor Academy");
  assert.equal(r.data.licence.state, "valid");
  const text = JSON.stringify(r.data);
  assert.ok(!text.includes("03001234567") && !text.includes("Ali\"") && !text.includes("\"0300\""), "private fields must be dropped");
  assert.ok(r.data.devices.some((d) => d.kind === "desktop" && d.name === r.data.shop.name), "a 1-PC shop names its PC after the shop");
  assert.ok(r.data.devices.some((d) => d.kind === "capture"));
  assert.ok(r.data.devices.some((d) => d.kind === "owner" && d.name === "Owner Pixel"));

  // Another owner can't see this shop.
  r = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "g-9", email: "else@example.com" }) } });
  assert.equal((await call("GET", "/v1/owner/shops/" + shopId + "/snapshot", { token: r.data.token })).status, 404);

  // Ledger sync switched off wipes the rows.
  r = await call("POST", "/v1/desktop/sync", { token: deviceKey, body: { days: [], ledger_sync: false } });
  assert.equal(r.status, 200);
  r = await call("GET", "/v1/owner/shops/" + shopId + "/snapshot", { token: session });
  assert.equal(r.data.ledger.length, 0);
  assert.equal(r.data.shop.ledger_sync, false);

  // Renew: the next check-in gets a new signed licence.
  r = await call("POST", "/v1/admin/licences/" + licenceId + "/renew", { token: ADMIN, body: { months: 12, plan: "pro" } });
  assert.equal(r.status, 200);
  r = await call("POST", "/v1/desktop/checkin", { token: deviceKey, body: { licence: lic, machine_code: MACHINE } });
  assert.equal(r.data.status, "renewed");
  assert.equal(r.data.licence.body.plan, "pro");
  assert.ok(r.data.licence.body.valid_until > lic.body.valid_until);
  shared.renewed = r.data.licence;

  // Check-in without a device key hands out a new one, and the old key stops working.
  r = await call("POST", "/v1/desktop/checkin", { body: { licence: shared.renewed, machine_code: MACHINE } });
  assert.equal(r.data.status, "ok");
  assert.ok(r.data.device_key);
  assert.equal((await call("POST", "/v1/desktop/sync", { token: deviceKey, body: { days: [] } })).status, 401);
  deviceKey = r.data.device_key;
  assert.equal((await call("POST", "/v1/desktop/sync", { token: deviceKey, body: { days: [] } })).status, 200);

  // Owner removes a device.
  r = await call("GET", "/v1/owner/shops/" + shopId + "/snapshot", { token: session });
  const cap = r.data.devices.find((d) => d.kind === "capture");
  assert.equal((await call("DELETE", "/v1/owner/shops/" + shopId + "/devices/" + cap.id, { token: session })).status, 200);

  // Transfer: old PC is told the licence moved.
  r = await call("POST", "/v1/admin/licences/" + licenceId + "/transfer", { token: ADMIN, body: {} });
  assert.equal(r.status, 200);
  const newKey = r.data.activation_key;
  r = await call("POST", "/v1/desktop/checkin", { body: { licence: shared.renewed, machine_code: MACHINE } });
  assert.equal(r.data.status, "revoked");
  r = await call("POST", "/v1/desktop/activate", { body: { activation_key: newKey, machine_code: "QRST-UVWX-YZ23-4567" } });
  assert.equal(r.status, 200);
  assert.equal((await call("POST", "/v1/desktop/activate", { body: { activation_key: key, machine_code: MACHINE } })).status, 404);

  // Revoke.
  r = await call("POST", "/v1/admin/licences/" + licenceId + "/revoke", { token: ADMIN, body: {} });
  assert.equal(r.status, 200);
  const moved = (await call("POST", "/v1/desktop/activate", { body: { activation_key: newKey, machine_code: "QRST-UVWX-YZ23-4567" } }));
  assert.equal(moved.status, 403);

  // Sign out.
  assert.equal((await call("POST", "/v1/auth/logout", { token: session })).status, 200);
  assert.equal((await call("GET", "/v1/owner/me", { token: session })).status, 401);

  const out = process.env.COPYDESK_LICENCE_OUT;
  if (out) writeFileSync(out, JSON.stringify({ public_key: edPub, signed: shared.signed, code: shared.code, renewed: shared.renewed }));
});

test("offline-signed licence with a trusted key registers at first check-in; unknown key is reported", async () => {
  const adm = generateKeyPairSync("ed25519");
  const admPub = adm.publicKey.export({ format: "der", type: "spki" }).subarray(-32).toString("base64");
  const { sign } = await import("node:crypto");
  const canon = (v) => Array.isArray(v) ? "[" + v.map(canon).join(",") + "]" : v && typeof v === "object"
    ? "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canon(v[k])).join(",") + "}" : JSON.stringify(v);
  const body = { shop_id: "LAR-0001", shop_name: "Larkana Copy Centre", machine_fingerprint: "WXYZ-WXYZ-WXYZ-WXYZ", plan: "id_desk",
    modules: ["id_copy"], issued_on: "2026-12-01", valid_until: "2027-12-01", grace_days: 15, issuer_key_id: "mt-2027" };
  const signed = { body, signature: sign(null, Buffer.from(canon(body)), adm.privateKey).toString("base64") };
  let r = await call("POST", "/v1/desktop/checkin", { body: { licence: signed, machine_code: body.machine_fingerprint } });
  assert.equal(r.data.status, "unknown");
  await startServer({ "mt-2027": admPub });
  r = await call("POST", "/v1/desktop/checkin", { body: { licence: signed, machine_code: body.machine_fingerprint } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.registered, true);
  assert.ok(r.data.device_key);
  r = await call("GET", "/v1/admin/shops", { token: ADMIN });
  assert.ok(r.data.shops.some((s) => s.id === "LAR-0001"));
});

test("website: sign up a shop, free trial, activation key, package order and approval", async () => {
  let r = await call("GET", "/v1/plans");
  assert.equal(r.status, 200);
  assert.equal(r.data.packages.find((p) => p.id === "basic").month, 3000);
  assert.equal(r.data.packages.find((p) => p.id === "basic").quarter, 8500);
  r = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "w-1", email: "newshop@example.com", name: "New Owner" }), device_name: "Website" } });
  const tok = r.data.token;
  r = await call("GET", "/v1/owner/portal", { token: tok });
  assert.equal(r.status, 200);
  assert.equal(r.data.shops.length, 0);
  assert.equal(r.data.trial_available, true);
  assert.equal((await call("POST", "/v1/owner/shops", { token: tok, body: { name: "", city: "Sukkur" } })).status, 400);
  assert.equal((await call("POST", "/v1/owner/shops", { token: tok, body: { name: "Bad Phone", city: "Sukkur", phone: "12" } })).status, 400);
  r = await call("POST", "/v1/owner/shops", { token: tok, body: { name: "Sukkur Copy House", city: "Sukkur", area_type: "town", phone: "0300 1234567" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const shopId = r.data.shop.id;
  assert.equal(shopId, "SUK-0001");
  assert.equal(r.data.shop.licence, null);
  // Key before any licence: refused.
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/activation-key", { token: tok, body: {} })).status, 404);
  r = await call("POST", "/v1/owner/shops/" + shopId + "/trial", { token: tok, body: {} });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const trialKey = r.data.activation_key;
  assert.equal(r.data.plan, "trial");
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/trial", { token: tok, body: {} })).status, 409);
  // A new key replaces the old one while no PC is activated.
  r = await call("POST", "/v1/owner/shops/" + shopId + "/activation-key", { token: tok, body: {} });
  assert.equal(r.status, 200);
  const key2 = r.data.activation_key;
  assert.equal((await call("POST", "/v1/desktop/activate", { body: { activation_key: trialKey, machine_code: "SUKR-SUKR-SUKR-SUKR" } })).status, 404);
  r = await call("POST", "/v1/desktop/activate", { body: { activation_key: key2, machine_code: "SUKR-SUKR-SUKR-SUKR" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.licence.body.plan, "trial");
  const trialLic = r.data.licence;
  // Once a PC is activated, the website can't make another key.
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/activation-key", { token: tok, body: {} })).status, 409);
  // Order a package.
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/orders", { token: tok, body: { package: "gold", period: "year", method: "jazzcash", reference: "TX12345" } })).status, 400);
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/orders", { token: tok, body: { package: "pro", period: "year", method: "jazzcash", reference: "TX12345" } })).status, 400);
  r = await call("POST", "/v1/owner/shops/" + shopId + "/orders", { token: tok, body: { package: "basic", period: "quarter", method: "jazzcash", reference: "TX12345" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.order.amount, 8500);
  const orderId = r.data.order.id;
  // Someone else's shop: refused.
  const other = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "w-2", email: "stranger@example.com" }) } });
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/orders", { token: other.data.token, body: { package: "basic", period: "month", method: "cash", reference: "XXXX" } })).status, 404);
  r = await call("GET", "/v1/admin/orders", { token: ADMIN });
  assert.ok(r.data.orders.some((o) => o.id === orderId && o.email === "newshop@example.com"));
  r = await call("POST", "/v1/admin/orders/" + orderId + "/approve", { token: ADMIN, body: {} });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.plan, "counter");
  const want = new Date(); want.setUTCHours(want.getUTCHours() + 5); want.setUTCMonth(want.getUTCMonth() + 3);
  assert.equal(r.data.valid_until.slice(0, 7), want.toISOString().slice(0, 7));
  assert.equal((await call("POST", "/v1/admin/orders/" + orderId + "/approve", { token: ADMIN, body: {} })).status, 409);
  // The PC's next check-in turns the trial into the paid package.
  r = await call("POST", "/v1/desktop/checkin", { body: { licence: trialLic, machine_code: "SUKR-SUKR-SUKR-SUKR" } });
  assert.equal(r.data.status, "renewed");
  assert.equal(r.data.licence.body.plan, "counter");
  r = await call("GET", "/v1/owner/portal", { token: tok });
  const shop = r.data.shops[0];
  assert.equal(shop.licence.plan, "counter");
  assert.equal(shop.licence.activated, true);
  assert.equal(shop.orders[0].status, "approved");
  assert.equal(r.data.trial_available, false);
  // A rejected order changes nothing.
  r = await call("POST", "/v1/owner/shops/" + shopId + "/orders", { token: tok, body: { package: "pro", period: "month", method: "easypaisa", reference: "EP-777" } });
  r = await call("POST", "/v1/admin/orders/" + r.data.order.id + "/reject", { token: ADMIN, body: { note: "No payment found" } });
  assert.equal(r.data.status, "rejected");
});

test("the admin Google account gets admin routes; others don't", async () => {
  let r = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "b-1", email: "boss@example.com", name: "Boss" }), device_name: "Website" } });
  assert.equal(r.status, 200);
  assert.equal(r.data.account.is_admin, true);
  const boss = r.data.token;
  r = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "o-1", email: "plain@example.com" }) } });
  assert.equal(r.data.account.is_admin, false);
  const plain = r.data.token;
  assert.equal((await call("GET", "/v1/admin/overview", { token: plain })).status, 403);
  assert.equal((await call("GET", "/v1/admin/shops", { token: plain })).status, 403);
  r = await call("GET", "/v1/admin/overview", { token: boss });
  assert.equal(r.status, 200);
  assert.equal(r.data.you, "boss@example.com");
  assert.ok(r.data.shops >= 1 && Array.isArray(r.data.recent));
  r = await call("GET", "/v1/owner/me", { token: boss });
  assert.equal(r.data.account.is_admin, true);
  assert.ok(r.data.shops.length >= 1, "admin sees every shop in owner mode");
  r = await call("GET", "/v1/owner/shops/" + r.data.shops[0].id + "/snapshot", { token: boss });
  assert.equal(r.status, 200);
  assert.equal((await call("GET", "/v1/owner/me", { token: plain })).data.shops.length, 0);
  // Admin can issue a licence from a Google sign-in; the audit names the admin.
  r = await call("POST", "/v1/admin/shops", { token: boss, body: { name: "Admin Shop", city: "Larkana" } });
  assert.equal(r.status, 200);
  r = await call("POST", "/v1/admin/licences", { token: boss, body: { shop_id: r.data.shop.id, months: 1 } });
  assert.match(r.data.activation_key, /^[0-9A-Z]{5}(-[0-9A-Z]{5}){4}$/);
  assert.ok((await call("GET", "/v1/admin/overview", { token: boss })).data.recent.some((a) => a.actor === "boss@example.com"));
  // Prices and payment details from the admin page win over the Worker variable.
  r = await call("POST", "/v1/admin/plans", { token: boss, body: { packages: [{ id: "basic", name: "Basic", plan: "counter", month: 3200, quarter: 9000, year: 31000 }],
    payment_details: "JazzCash 0300-0000000 (Mehrzad Technologies)" } });
  assert.equal(r.status, 200);
  assert.equal(r.data.packages.length, 1);
  assert.equal(r.data.packages[0].month, 3200);
  r = await call("GET", "/v1/plans");
  assert.equal(r.data.packages[0].year, 31000);
  assert.match(r.data.payment_details, /JazzCash/);
  assert.equal((await call("POST", "/v1/admin/plans", { token: boss, body: { packages: [{ id: "x", name: "X", plan: "counter" }] } })).status, 400);
  assert.equal((await call("POST", "/v1/admin/plans", { token: plain, body: { payment_details: "x" } })).status, 403);
  // The token still works too, and old routes keep the 401 for a wrong token.
  assert.equal((await call("GET", "/v1/admin/overview", { token: ADMIN })).data.you, "admin");
  assert.equal((await call("GET", "/v1/admin/overview", { token: "wrong" })).status, 401);
});

test("PCs per licence, per-PC totals, client records, key log, extra key, time ticket", async () => {
  let n = 0;
  const act = (key, machine, name) => call("POST", "/v1/desktop/activate", { headers: { "cf-connecting-ip": "10.9.0." + (++n) },
    body: { activation_key: key, machine_code: machine, app_version: "0.4.0", device_name: name } });
  let r = await call("POST", "/v1/admin/plans", { token: ADMIN, body: { packages: [{ id: "basic", name: "Basic", plan: "counter",
    month: 3000, quarter: 8500, year: 30000, extra_month: 1000, extra_quarter: 2800, extra_year: 10000 }] } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  r = await call("GET", "/v1/plans");
  assert.equal(r.data.packages[0].extra_month, 1000);
  assert.equal(r.data.max_pcs, 20);
  r = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "m-1", email: "multi@example.com", name: "Multi Owner" }) } });
  const tok = r.data.token;
  r = await call("POST", "/v1/owner/shops", { token: tok, body: { name: "Multi PC Copy", city: "Hyderabad", phone: "+92 300 1112223" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const shopId = r.data.shop.id;
  assert.equal(r.data.shop.phone, "923001112223");
  r = await call("POST", "/v1/owner/shops/" + shopId + "/orders", { token: tok, body: { package: "basic", period: "quarter", pcs: 3, method: "jazzcash", reference: "TXQ3" } });
  assert.equal(r.data.order.amount, 8500 + 2 * 2800);
  r = await call("POST", "/v1/owner/shops/" + shopId + "/orders", { token: tok, body: { package: "basic", period: "month", pcs: 3, method: "jazzcash", reference: "TXM3" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.order.amount, 5000);
  assert.equal(r.data.order.pcs, 3);
  r = await call("POST", "/v1/admin/orders/" + r.data.order.id + "/approve", { token: ADMIN, body: {} });
  assert.equal(r.data.pcs, 3);
  const licId = r.data.licence_id;
  // The key is made at approval and shows on the shop's own account and owner app.
  r = await call("GET", "/v1/owner/portal", { token: tok });
  const keys = r.data.shops[0].keys;
  assert.equal(keys.length, 1);
  assert.equal(keys[0].pcs, 3);
  const key = keys[0].activation_key;
  assert.match(key, /^[0-9A-Z]{5}(-[0-9A-Z]{5}){4}$/);
  assert.equal((await call("GET", "/v1/owner/shops/" + shopId + "/snapshot", { token: tok })).data.keys[0].activation_key, key);
  const stranger = (await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "m-2", email: "nosy@example.com" }) } })).data.token;
  assert.ok(!JSON.stringify((await call("GET", "/v1/owner/portal", { token: stranger })).data).includes(key));
  // A 3-PC key works on exactly 3 PCs.
  const a = await act(key, "AAAA-AAAA-AAAA-AAA1", "Counter 1");
  assert.equal(a.status, 200, JSON.stringify(a.data));
  const b = await act(key, "AAAA-AAAA-AAAA-AAA2", "Counter 2");
  const c = await act(key, "AAAA-AAAA-AAAA-AAA3", "Back office");
  assert.equal(b.status, 200);
  assert.equal(c.status, 200);
  r = await act(key, "AAAA-AAAA-AAAA-AAA4", "Fourth");
  assert.equal(r.status, 409);
  assert.match(r.data.error.message, /3 PCs/);
  assert.equal((await act(key, "AAAA-AAAA-AAAA-AAA1", "Counter 1")).status, 200, "same PC again is fine");
  // The server's signed time comes with activation.
  const tt = a.data.time_ticket;
  const { verify, createPublicKey } = await import("node:crypto");
  const canon = (v) => Array.isArray(v) ? "[" + v.map(canon).join(",") + "]" : v && typeof v === "object"
    ? "{" + Object.keys(v).sort().map((k) => JSON.stringify(k) + ":" + canon(v[k])).join(",") + "}" : JSON.stringify(v);
  const pub = createPublicKey({ key: Buffer.concat([Buffer.from("302a300506032b6570032100", "hex"), Buffer.from(edPub, "base64")]), format: "der", type: "spki" });
  assert.equal(tt.body.kind, "time");
  assert.equal(tt.body.machine_fingerprint, "AAAA-AAAA-AAAA-AAA1");
  assert.ok(verify(null, Buffer.from(canon(tt.body)), pub, Buffer.from(tt.signature, "base64")));
  assert.equal(a.data.licence.body.max_offline_days, 30);
  // Each PC's day is kept apart and the owner sees the sum.
  const devA = (await call("POST", "/v1/desktop/checkin", { body: { licence: a.data.licence, machine_code: "AAAA-AAAA-AAAA-AAA1" } })).data.device_key || a.data.device_key;
  const today = (await call("GET", "/v1/health")).data.today;
  const day = (cash, tok) => ({ days: [{ day: today, totals: { jobs: 1, cash_in: cash, udhaar_total: 100 }, tokens: [{ token_no: 1, time: tok, services: "Copy", total: cash, paid: cash, status: "delivered" }] }] });
  assert.equal((await call("POST", "/v1/desktop/sync", { token: devA, body: day(100, "09:00") })).status, 200);
  assert.equal((await call("POST", "/v1/desktop/sync", { token: b.data.device_key, body: day(250, "09:30") })).status, 200);
  assert.equal((await call("POST", "/v1/desktop/sync", { token: devA, body: day(120, "09:00") })).status, 200);
  r = await call("GET", "/v1/owner/shops/" + shopId + "/snapshot", { token: tok });
  assert.equal(r.data.totals.cash_in, 370);
  assert.equal(r.data.totals.udhaar_total, 200);
  assert.equal(r.data.tokens.length, 2);
  assert.equal(r.data.licence.pcs, 3);
  // The owner removing a PC doesn't free its place: only the admin does.
  const devB = r.data.devices.find((d) => d.kind === "desktop" && d.name === "Multi PC Copy PC-2");
  assert.ok(r.data.devices.find((d) => d.kind === "desktop" && d.name === "Multi PC Copy Main PC"), "PCs are named from the subscription");
  assert.equal(r.data.per_pc.length, 2);
  assert.equal((await call("DELETE", "/v1/owner/shops/" + shopId + "/devices/" + devB.id, { token: tok })).status, 200);
  assert.equal((await act(key, "AAAA-AAAA-AAAA-AAA4", "Fourth")).status, 409);
  // Client records.
  r = await call("GET", "/v1/admin/clients?q=multi", { token: ADMIN });
  const row = r.data.clients.find((x) => x.id === shopId);
  assert.equal(row.pcs, 3);
  assert.equal(row.pcs_used, 3);
  assert.equal(row.paid_total, 5000);
  assert.equal(row.phone, "923001112223");
  assert.equal(row.owner_email, "multi@example.com");
  r = await call("GET", "/v1/admin/clients/" + shopId, { token: ADMIN });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.owner.email, "multi@example.com");
  assert.equal(r.data.licences[0].activated_pcs.length, 3);
  assert.ok(r.data.licences[0].activated_pcs.some((p) => p.name === "Multi PC Copy PC-3"));
  assert.equal(r.data.orders.length, 2);
  assert.equal(r.data.keys[0].activation_key, key);
  assert.equal(r.data.key_log.filter((k) => k.kind === "pc_activated").length, 3);
  assert.ok(r.data.key_log.some((k) => k.kind === "payment_approved" && k.pcs === 3));
  // Admin frees one PC: that PC locks at check-in and the key takes one more PC.
  const pcC = r.data.licences[0].activated_pcs.find((p) => p.name === "Multi PC Copy PC-3").pc;
  r = await call("POST", "/v1/admin/licences/" + licId + "/pcs/" + pcC + "/free", { token: ADMIN, body: {} });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.pcs_used, 2);
  assert.equal((await call("POST", "/v1/desktop/checkin", { body: { licence: c.data.licence, machine_code: "AAAA-AAAA-AAAA-AAA3" } })).data.status, "revoked");
  assert.equal((await act(key, "AAAA-AAAA-AAAA-AAA4", "Fourth")).status, 200);
  // Extra key: pick shop, PCs and period; the key is made, logged and shows for the shop.
  r = await call("POST", "/v1/admin/licences", { token: ADMIN, body: { shop_id: shopId, pcs: 1, months: 1, reason: "extra" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.shop_phone, "923001112223");
  const extra = r.data;
  r = await call("GET", "/v1/owner/portal", { token: tok });
  assert.equal(r.data.shops[0].keys.length, 2);
  r = await call("GET", "/v1/admin/key-log", { token: ADMIN });
  assert.ok(r.data.log.some((k) => k.kind === "key_issued" && k.licence_id === extra.licence_id && /extra/.test(k.note)));
  assert.ok(r.data.log.some((k) => k.kind === "pc_freed" && k.pc === pcC));
  // A stopped licence's PC sends no more totals.
  const e = await act(extra.activation_key, "EEEE-EEEE-EEEE-EEEE", "Extra PC");
  assert.equal(e.status, 200);
  assert.equal((await act(extra.activation_key, "FFFF-FFFF-FFFF-FFFF", "Sixth")).status, 409);
  await call("POST", "/v1/admin/licences/" + extra.licence_id + "/revoke", { token: ADMIN, body: {} });
  assert.equal((await call("POST", "/v1/desktop/sync", { token: e.data.device_key, body: { days: [] } })).status, 401);
});

test("email and password: register, confirm, sign in, forgot and reset; admin needs a proven email", async () => {
  const H = (i) => ({ "cf-connecting-ip": "10.8.0." + i });
  let r = await call("POST", "/v1/auth/register", { headers: H(1), body: { email: "Shop@Example.org", password: "short" } });
  assert.equal(r.status, 400);
  r = await call("POST", "/v1/auth/register", { headers: H(1), body: { email: "shop@example.org", password: "photostate123", name: "Asif" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.account.email_verified, false);
  assert.equal(r.data.verify_sent, true);
  const tok = r.data.token;
  assert.equal((await call("POST", "/v1/auth/register", { headers: H(1), body: { email: "shop@example.org", password: "another123" } })).status, 409);
  // A registered account can make its own shop at once.
  r = await call("POST", "/v1/owner/shops", { token: tok, body: { name: "Email Shop", city: "Larkana", phone: "03001234567" } });
  assert.equal(r.status, 200);
  // Confirm the email with the link.
  let mail = (await call("GET", "/v1/test/last-mail")).data;
  assert.equal(mail.to, "shop@example.org");
  const vt = /verify\/\?t=([A-Za-z0-9_-]+)/.exec(mail.text)[1];
  assert.equal((await call("POST", "/v1/auth/verify", { body: { token: vt } })).status, 200);
  assert.equal((await call("POST", "/v1/auth/verify", { body: { token: vt } })).status, 400, "a link works once");
  assert.equal((await call("GET", "/v1/owner/me", { token: tok })).data.account.email_verified, true);
  // Sign in.
  assert.equal((await call("POST", "/v1/auth/login", { headers: H(2), body: { email: "shop@example.org", password: "wrongpass1" } })).status, 401);
  r = await call("POST", "/v1/auth/login", { headers: H(2), body: { email: "SHOP@example.org", password: "photostate123" } });
  assert.equal(r.status, 200);
  assert.equal(r.data.shops.length, 1);
  // Forgot password: a one-use link, old sessions end.
  r = await call("POST", "/v1/auth/forgot", { headers: H(3), body: { email: "nobody@example.org" } });
  assert.equal(r.status, 200);
  r = await call("POST", "/v1/auth/forgot", { headers: H(3), body: { email: "shop@example.org" } });
  assert.equal(r.status, 200);
  mail = (await call("GET", "/v1/test/last-mail")).data;
  assert.match(mail.subject, /Reset/);
  const rt = /reset\/\?t=([A-Za-z0-9_-]+)/.exec(mail.text)[1];
  assert.equal((await call("POST", "/v1/auth/reset", { headers: H(4), body: { token: rt, password: "x" } })).status, 400);
  r = await call("POST", "/v1/auth/reset", { headers: H(4), body: { token: rt, password: "newpassword9" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal((await call("GET", "/v1/owner/me", { token: tok })).status, 401, "old sessions end after a reset");
  assert.equal((await call("POST", "/v1/auth/reset", { headers: H(4), body: { token: rt, password: "again12345" } })).status, 400);
  assert.equal((await call("POST", "/v1/auth/login", { headers: H(5), body: { email: "shop@example.org", password: "newpassword9" } })).status, 200);
  // Someone registers the admin's email with a password: no admin until the email is proven.
  r = await call("POST", "/v1/auth/register", { headers: H(6), body: { email: "second@example.com", password: "imposter123" } });
  assert.equal(r.data.account.is_admin, false);
  const imposter = r.data.token;
  assert.equal((await call("GET", "/v1/admin/overview", { token: imposter })).status, 403);
  // The real owner signs in with Google: the password is wiped and the imposter is signed out.
  r = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "g-second", email: "second@example.com" }) } });
  assert.equal(r.data.account.is_admin, true);
  assert.equal((await call("GET", "/v1/owner/me", { token: imposter })).status, 401);
  assert.equal((await call("POST", "/v1/auth/login", { headers: H(7), body: { email: "second@example.com", password: "imposter123" } })).status, 401);
  // Licence timing rules are editable and reach the plans and new licences.
  r = await call("POST", "/v1/admin/rules", { token: ADMIN, body: { grace_days: 3, warn_days: 5 } });
  assert.equal(r.status, 200);
  assert.deepEqual((await call("GET", "/v1/plans")).data.rules, { grace_days: 3, warn_days: 5 });
  r = await call("POST", "/v1/admin/shops", { token: ADMIN, body: { name: "Rule Shop", city: "Dadu" } });
  r = await call("POST", "/v1/admin/licences", { token: ADMIN, body: { shop_id: r.data.shop.id, months: 1 } });
  const a = await call("POST", "/v1/desktop/activate", { headers: H(8), body: { activation_key: r.data.activation_key, machine_code: "RULE-RULE-RULE-RULE" } });
  assert.equal(a.data.licence.body.grace_days, 3);
  assert.equal(a.data.licence.body.warn_days, 5);
});

test("activation is rate limited per address", async () => {
  let last;
  for (let i = 0; i < 12; i++) last = await call("POST", "/v1/desktop/activate", {
    body: { activation_key: "AAAAA-AAAAA-AAAAA-AAAAA-AAAAA", machine_code: MACHINE } });
  assert.equal(last.status, 429);
});

test("job portal: admin posts jobs and forms in pieces; shops see live posts; drafts and old posts stay hidden", async () => {
  const today = (await call("GET", "/v1/health")).data.today;
  const addDays = (d, n) => { const x = new Date(d + "T00:00:00Z"); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
  let r = await call("POST", "/v1/admin/jobs", { body: { title: "x" } });
  assert.equal(r.status, 401);
  r = await call("POST", "/v1/admin/jobs", { token: ADMIN, body: { title: "Junior Clerk (BPS-11)", department: "Sindh Revenue Board", test_body: "SPSC",
    province: "Sindh", district: "Karachi", posts: 25, qualification: "Intermediate", age_limit: "18-30", fee: "Rs 500",
    official_url: "https://example.gov.pk/advert", last_date: addDays(today, 3), status: "published" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const jobId = r.data.job.id;
  assert.equal(r.data.job.published_on, today);
  assert.equal((await call("POST", "/v1/admin/jobs", { token: ADMIN, body: { title: "Bad", province: "Nowhere" } })).status, 400);
  assert.equal((await call("POST", "/v1/admin/jobs", { token: ADMIN, body: { title: "No date", status: "published" } })).status, 400);
  assert.equal((await call("POST", "/v1/admin/jobs", { token: ADMIN, body: { title: "Bad link", official_url: "javascript:alert(1)" } })).status, 400);
  const draft = (await call("POST", "/v1/admin/jobs", { token: ADMIN, body: { title: "Draft post", last_date: addDays(today, 10) } })).data.job.id;
  const old = (await call("POST", "/v1/admin/jobs", { token: ADMIN, body: { title: "Old post", last_date: addDays(today, -1), status: "published" } })).data.job.id;
  const notice = (await call("POST", "/v1/admin/jobs", { token: ADMIN, body: { kind: "notice", title: "Matric results announced", status: "published" } })).data.job.id;
  // A form of a bit over one piece, uploaded in two pieces.
  const bytes = randomBytes(400000);
  const b64 = bytes.toString("base64");
  r = await call("POST", "/v1/admin/jobs/" + jobId + "/files", { token: ADMIN, body: { name: "form", mime: "application/pdf", size: bytes.length, pieces: 2 } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const fid = r.data.file_id;
  const piece = (n, text) => fetch(base + "/v1/admin/job-files/" + fid + "/pieces/" + n, { method: "POST",
    headers: { authorization: "Bearer " + ADMIN, "content-type": "text/plain" }, body: text });
  assert.equal((await piece(0, b64.slice(0, 1000))).status, 400, "a short first piece is refused");
  assert.equal((await piece(0, b64.slice(0, 500000))).status, 200);
  // Not listed until every piece is in.
  r = await call("GET", "/v1/jobs");
  assert.equal(r.data.jobs.find((j) => j.id === jobId).files.length, 0);
  const done = await (await piece(1, b64.slice(500000))).json();
  assert.equal(done.complete, true);
  r = await call("GET", "/v1/jobs");
  const ids = r.data.jobs.map((j) => j.id);
  assert.ok(ids.includes(jobId) && ids.includes(notice));
  assert.ok(!ids.includes(draft) && !ids.includes(old));
  const job = r.data.jobs.find((j) => j.id === jobId);
  assert.equal(job.days_left, 3);
  assert.equal(job.is_new, true);
  assert.equal(job.files[0].name, "form.pdf");
  assert.ok(r.data.provinces.includes("Sindh"));
  const got = await fetch(base + job.files[0].url);
  assert.equal(got.status, 200);
  assert.equal(got.headers.get("content-type"), "application/pdf");
  assert.ok(Buffer.from(await got.arrayBuffer()).equals(bytes), "the form comes back byte for byte");
  // Admin sees everything; a removed post and its forms go.
  r = await call("GET", "/v1/admin/jobs", { token: ADMIN });
  assert.ok(r.data.jobs.some((j) => j.id === draft));
  assert.equal((await call("GET", "/v1/jobs/" + jobId)).data.job.title, "Junior Clerk (BPS-11)");
  assert.equal((await call("POST", "/v1/admin/jobs/" + jobId + "/delete", { token: ADMIN, body: {} })).status, 200);
  assert.equal((await fetch(base + "/v1/jobs/files/" + fid)).status, 404);
  assert.equal((await call("GET", "/v1/jobs/" + jobId)).status, 404);
});

test("one shop setup for all PCs, jobs from every PC on every PC", async () => {
  let n = 0;
  const act = (key, machine, name) => call("POST", "/v1/desktop/activate", { headers: { "cf-connecting-ip": "10.8.0." + (++n) },
    body: { activation_key: key, machine_code: machine, app_version: "0.6.0", device_name: name } });
  let r = await call("POST", "/v1/admin/shops", { token: ADMIN, body: { name: "Two Counter Copy", city: "Sukkur" } });
  const shopId = r.data.shop.id;
  r = await call("POST", "/v1/admin/licences", { token: ADMIN, body: { shop_id: shopId, months: 3, pcs: 2 } });
  const key = r.data.activation_key;
  const actA = await act(key, "BBBB-BBBB-BBBB-BBB1", "Front counter");
  assert.equal(actA.data.pc_name, "Two Counter Copy Main PC");
  const a = actA.data.device_key;
  const actB = await act(key, "BBBB-BBBB-BBBB-BBB2", "Back counter");
  assert.equal(actB.data.pc_name, "Two Counter Copy PC-2");
  const b = actB.data.device_key;
  // PC A shares its rate list first; PC B, new, takes it.
  r = await call("POST", "/v1/desktop/setup", { token: a, body: { changes: [{ key: "rate_list", value: [{ code: "bw", price: 10 }], base_rev: 0 }] } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.results[0].applied, true);
  const rev1 = r.data.results[0].rev;
  r = await call("GET", "/v1/desktop/setup?since=0", { token: b });
  assert.equal(r.data.items[0].value[0].price, 10);
  assert.equal(r.data.items[0].by, "Two Counter Copy Main PC");
  // Only the Main PC changes the shop's rates.
  r = await call("POST", "/v1/desktop/setup", { token: b, body: { changes: [{ key: "rate_list", value: [{ code: "bw", price: 99 }], base_rev: rev1 }] } });
  assert.equal(r.status, 403);
  assert.equal(r.data.error.code, "main_pc_only");
  // A change made from an older copy loses to the newer one, and the PC is told.
  r = await call("POST", "/v1/desktop/setup", { token: a, body: { changes: [{ key: "rate_list", value: [{ code: "bw", price: 12 }], base_rev: rev1 }] } });
  assert.equal(r.data.results[0].applied, true);
  r = await call("POST", "/v1/desktop/setup", { token: a, body: { since: rev1, changes: [{ key: "rate_list", value: [{ code: "bw", price: 15 }], base_rev: rev1 }] } });
  assert.equal(r.data.results[0].applied, false);
  assert.equal(r.data.items[0].value[0].price, 12);
  assert.equal((await call("POST", "/v1/desktop/setup", { token: a, body: { changes: [{ key: "staff_pins", value: 1, base_rev: 0 }] } })).status, 400);
  assert.equal((await call("GET", "/v1/desktop/setup?since=" + r.data.rev, { token: a })).data.items.length, 0);
  // Jobs: each PC sends its own; every PC sees all of them with the PC's name.
  const today = (await call("GET", "/v1/health")).data.today;
  const tok = (no, cash, extra) => ({ token_no: no, time: "10:0" + no, services: "Copy ×2", total: cash, paid: cash, status: "delivered", pages: 2, pay: "cash", customer: "Ali", ...extra });
  assert.equal((await call("POST", "/v1/desktop/sync", { token: a, body: { days: [{ day: today, totals: { jobs: 1, cash_in: 20 }, tokens: [tok(1, 20)] }] } })).status, 200);
  assert.equal((await call("POST", "/v1/desktop/sync", { token: b, body: { days: [{ day: today, totals: { jobs: 2, cash_in: 50 }, tokens: [tok(1, 30), tok(2, 20)] }] } })).status, 200);
  // Only the changed job comes next time; the others stay.
  assert.equal((await call("POST", "/v1/desktop/sync", { token: b, body: { days: [{ day: today, totals: { jobs: 2, cash_in: 60, pages: 14, stock: [{ name: "A4 paper", left: 1, unit: "ream" }] }, tokens_mode: "upsert", tokens: [tok(2, 30)] }] } })).status, 200);
  r = await call("GET", "/v1/desktop/shop-day", { token: a });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.tokens.length, 3);
  assert.equal(r.data.pcs.length, 2);
  const pc2 = r.data.pcs.find((p) => p.name === "Two Counter Copy PC-2");
  assert.equal(pc2.cash_in, 60);
  assert.equal(pc2.pages, 14);
  assert.equal(pc2.stock_low[0].name, "A4 paper");
  const mine = r.data.tokens.filter((t) => t.this_pc);
  assert.equal(mine.length, 1);
  assert.equal(r.data.tokens.find((t) => t.pc_name === "Two Counter Copy PC-2" && t.token_no === 2).total, 30);
  assert.equal(r.data.tokens[0].customer, "", "no customer names unless the owner switched ledger sync on");
  assert.equal(r.data.tokens[0].pages, 2);
});

test("a 1-PC shop's PC is named after the shop", async () => {
  let r = await call("POST", "/v1/admin/shops", { token: ADMIN, body: { name: "Solo Photostate", city: "Larkana" } });
  r = await call("POST", "/v1/admin/licences", { token: ADMIN, body: { shop_id: r.data.shop.id, months: 1 } });
  r = await call("POST", "/v1/desktop/activate", { headers: { "cf-connecting-ip": "10.7.0.1" },
    body: { activation_key: r.data.activation_key, machine_code: "CCCC-CCCC-CCCC-CCC1", app_version: "0.6.0", device_name: "DESKTOP-XYZ" } });
  assert.equal(r.data.pc_name, "Solo Photostate");
  const c = await call("POST", "/v1/desktop/checkin", { token: r.data.device_key, body: { licence: r.data.licence, machine_code: "CCCC-CCCC-CCCC-CCC1" } });
  assert.equal(c.data.pc_name, "Solo Photostate");
});

test("support: app update notice, crash report and feedback with a screenshot reach the admin", async () => {
  let r = await call("GET", "/v1/app/latest");
  assert.equal(r.data.desktop, null);
  assert.equal((await call("POST", "/v1/admin/app-release", { token: ADMIN, body: { version: "0.6.1", url: "http://x.example/s.exe", sha256: "a".repeat(64) } })).status, 400);
  r = await call("POST", "/v1/admin/app-release", { token: ADMIN, body: { version: "0.6.1", url: "https://github.com/MehrzadTech/copydesk/releases/download/v0.6.1/CopyDesk-Setup.exe", sha256: "ab".repeat(32), notes: "Fixes" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal((await call("GET", "/v1/app/latest")).data.desktop.version, "0.6.1");
  assert.equal((await call("POST", "/v1/reports/crash", { body: { message: "ZeroDivisionError", detail: "Traceback…", app_version: "0.6.0", os: "Windows 10" } })).status, 200);
  r = await call("POST", "/v1/reports/feedback", { body: { message: "Please add a Sindhi receipt", contact: "0300 1112223", screenshot: Buffer.from("fakejpeg").toString("base64") } });
  assert.equal(r.status, 200);
  assert.equal((await call("POST", "/v1/reports/feedback", { body: { message: "" } })).status, 400);
  r = await call("GET", "/v1/admin/reports?kind=feedback", { token: ADMIN });
  const fb = r.data.reports[0];
  assert.equal(fb.message, "Please add a Sindhi receipt");
  assert.equal(fb.has_screenshot, 1);
  assert.equal(Buffer.from((await call("GET", "/v1/admin/reports/" + fb.id + "/screenshot", { token: ADMIN })).data.jpeg_base64, "base64").toString(), "fakejpeg");
  assert.equal((await call("GET", "/v1/admin/reports?kind=crash", { token: ADMIN })).data.reports[0].message, "ZeroDivisionError");
  assert.equal((await call("GET", "/v1/admin/reports?kind=crash")).status, 401);
});

test("counter phone: owner edits the rate list for every PC and collects a PC's bill", async () => {
  let r = await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "c-1", email: "counter@example.com", name: "Counter Owner" }), device_name: "Counter phone" } });
  const tok = r.data.token;
  r = await call("POST", "/v1/owner/shops", { token: tok, body: { name: "Counter Copy", city: "Larkana", area_type: "town", phone: "0300 7654321" } });
  const shopId = r.data.shop.id;
  const key = (await call("POST", "/v1/owner/shops/" + shopId + "/trial", { token: tok, body: {} })).data.activation_key;
  r = await call("POST", "/v1/desktop/activate", { headers: { "cf-connecting-ip": "10.9.0.1" }, body: { activation_key: key, machine_code: "CNTR-CNTR-CNTR-CNT1", device_name: "PC" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const pcKey = r.data.device_key;
  // The phone sets the rates; the PC takes them.
  r = await call("POST", "/v1/owner/shops/" + shopId + "/setup", { token: tok, body: { changes: [{ key: "rate_list", value: [{ code: "bw_copy", price: 5 }, { code: "bw_copy.premium", price: 10 }], base_rev: 0 }] } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  assert.equal(r.data.results[0].applied, true);
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/setup", { token: tok, body: { changes: [{ key: "cert_header", value: {}, base_rev: 0 }] } })).status, 400);
  r = await call("GET", "/v1/desktop/setup?since=0", { token: pcKey });
  assert.equal(r.data.items[0].value[1].price, 10);
  assert.equal(r.data.items[0].by, "Counter phone");
  // A job on the PC shows on the phone; the phone collects it; the PC records it.
  const today = (await call("GET", "/v1/health")).data.today;
  await call("POST", "/v1/desktop/sync", { token: pcKey, body: { days: [{ day: today, totals: { jobs: 1 }, tokens: [{ token_no: 7, time: "11:00", services: "B&W copy ×10", total: 50, paid: 0, status: "ready", pages: 10, pay: "", staff: "Asif" }] }] } });
  r = await call("GET", "/v1/owner/shops/" + shopId + "/snapshot", { token: tok });
  const t = r.data.tokens.find((x) => x.token_no === 7);
  assert.equal(t.staff, "Asif");
  assert.equal(t.pc_name, "Counter Copy");
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/collect", { token: tok, body: { pc: t.pc, token_no: 99, method: "cash", amount: 50 } })).status, 404);
  assert.equal((await call("POST", "/v1/owner/shops/" + shopId + "/collect", { token: tok, body: { pc: t.pc, token_no: 7, method: "udhaar", amount: 50 } })).status, 400);
  r = await call("POST", "/v1/owner/shops/" + shopId + "/collect", { token: tok, body: { pc: t.pc, token_no: 7, method: "cash", amount: 50, ref: "qabc123" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  r = await call("POST", "/v1/owner/shops/" + shopId + "/collect", { token: tok, body: { pc: t.pc, token_no: 7, method: "cash", amount: 50, ref: "qabc123" } });
  assert.equal(r.data.repeat, true);
  r = await call("GET", "/v1/desktop/commands", { token: pcKey });
  assert.equal(r.data.commands.length, 1);
  assert.equal(r.data.commands[0].token_no, 7);
  assert.equal(r.data.commands[0].amount, 50);
  assert.equal((await call("POST", "/v1/desktop/commands/" + r.data.commands[0].id + "/done", { token: pcKey, body: { ok: true, message: "Rs 50 cash on token 7" } })).status, 200);
  assert.equal((await call("GET", "/v1/desktop/commands", { token: pcKey })).data.commands.length, 0);
  r = await call("GET", "/v1/owner/shops/" + shopId + "/snapshot", { token: tok });
  assert.equal(r.data.collections[0].state, "recorded");
});

test("template library: admin adds a template with its file and source; shops list and download it", async () => {
  let r = await call("POST", "/v1/admin/templates", { token: ADMIN, body: { folder: "Government forms", title: "Domicile application (sample)", layout: "a4",
    source_name: "Sample office", source_url: "https://example.gov.pk/forms", checked_on: "2026-12-26", status: "published" } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const id = r.data.template.id;
  assert.equal((await call("GET", "/v1/templates")).data.templates.length, 0); // no file yet
  const bytes = Buffer.from("PK\u0003\u0004 fake docx bytes");
  const b64 = bytes.toString("base64");
  r = await call("POST", "/v1/admin/jobs/" + id + "/files", { token: ADMIN, body: { name: "domicile.docx", mime: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", size: bytes.length, pieces: 1 } });
  assert.equal(r.status, 200, JSON.stringify(r.data));
  const piece = await fetch(base + "/v1/admin/job-files/" + r.data.file_id + "/pieces/0", { method: "POST", headers: { authorization: "Bearer " + ADMIN, "content-type": "text/plain" }, body: b64 });
  assert.equal(piece.status, 200);
  r = await call("GET", "/v1/templates");
  const t = r.data.templates.find((x) => x.id === id);
  assert.equal(t.kind, "docx");
  assert.equal(t.source_name, "Sample office");
  assert.equal(t.checked_on, "2026-12-26");
  const dl = await fetch(base + t.url);
  assert.equal(Buffer.from(await dl.arrayBuffer()).toString(), bytes.toString());
  assert.equal((await call("POST", "/v1/admin/templates", { token: ADMIN, body: { id, folder: "Government forms", title: "Domicile application (sample)", status: "draft" } })).status, 200);
  assert.equal((await call("GET", "/v1/templates")).data.templates.length, 0);
  assert.equal((await call("POST", "/v1/admin/templates/" + id + "/delete", { token: ADMIN, body: {} })).status, 200);
});

test("missed billing: pages printed and billed add up over a shop's PCs, and an older app sends none", async () => {
  let r = await call("POST", "/v1/admin/shops", { token: ADMIN, body: { name: "Missed Billing Copy", city: "Sukkur", owner_email: "missed@example.com" } });
  const shop = r.data.shop.id;
  const owner = (await call("POST", "/v1/auth/google", { body: { id_token: googleToken({ sub: "mb-1", email: "missed@example.com" }) } })).data.token;
  r = await call("POST", "/v1/admin/licences", { token: ADMIN, body: { shop_id: shop, months: 1, pcs: 2 } });
  const key = r.data.activation_key;
  const pc = async (machine, ip) => (await call("POST", "/v1/desktop/activate", { headers: { "cf-connecting-ip": ip },
    body: { activation_key: key, machine_code: machine, app_version: "0.6.0", device_name: "PC" } })).data.device_key;
  const a = await pc("DDDD-DDDD-DDDD-DDD1", "10.7.1.1"), b = await pc("DDDD-DDDD-DDDD-DDD2", "10.7.1.2");
  const today = (await call("GET", "/v1/health")).data.today;
  const send = (token, totals) => call("POST", "/v1/desktop/sync", { token, body: { days: [{ day: today, totals, tokens: [] }] } });
  const snap = async () => (await call("GET", "/v1/owner/shops/" + shop + "/snapshot?day=" + today, { token: owner })).data;
  assert.equal((await send(a, { jobs: 1 })).status, 200);
  let s = await snap();
  assert.equal(s.totals.printed, null);
  assert.equal((await send(a, { jobs: 1, printed: 120, printed_billed: 90 })).status, 200);
  assert.equal((await send(b, { jobs: 1, printed: 10, printed_billed: 25 })).status, 200);
  s = await snap();
  assert.equal(s.totals.printed, 130);
  assert.equal(s.totals.printed_billed, 115);
  assert.deepEqual(s.per_pc.map((p) => p.printed).sort((x, y) => x - y), [10, 120]);
  assert.equal((await send(a, { jobs: 1, printed: -4, printed_billed: 0 })).status, 400);
});
