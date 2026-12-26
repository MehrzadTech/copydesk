# CopyDesk cloud backend: architecture

Written before the code, as the map for it. It follows the plan's sections "Three connected
parts", "How they connect", "One account and licence across the three" and "Cloud backend",
with one change: the plan named Firebase, and this build uses **Cloudflare Workers + D1** on the
free plan (lower cost as shops grow, no download charges). Firebase stays an option for push
alerts only, later.

## 1. What the cloud does, and what it never sees

| Link | Carries | Never carries |
|---|---|---|
| Desktop PC → cloud (only when online) | Licence activation and check-in (shop id, hashed machine code, app version), the day's totals, token lines (services and money only), optional ledger sync (customer display name + balance) | Scans, photos, CNIC or card images, form values, customer phone numbers, job purposes |
| Android owner mode ↔ cloud | Owner sign-in, the shop's daily totals, token lines, licence and devices, alerts | Customer records unless the owner turned ledger sync on |
| Android capture mode | Nothing. It talks only to the shop PC on the local link | Everything |
| Mehrzad Technologies admin ↔ cloud | Shops, licences, activation keys, renewals, revocations | Shop data beyond the account |

Ledger sync is **off by default** and switched on in the desktop settings. When it is switched off,
the next upload wipes the shop's ledger rows from the cloud.

## 2. Parts

```
┌──────────────────────────────┐      HTTPS JSON       ┌──────────────────────────────────────┐
│ Windows desktop (Python)     │ ───────────────────►  │ Worker "copydesk-api"                │
│  app/sync/cloud.py           │  /v1/desktop/*        │  src/index.js   router, errors, CORS │
│  CloudClient + CloudSync     │                       │  src/auth.js    Google ID tokens,     │
│  (QThread, every 15 min)     │                       │                 sessions, device keys │
└──────────────────────────────┘                       │  src/licence.js Ed25519 sign/verify, │
┌──────────────────────────────┐                       │                 canonical JSON,       │
│ Android owner mode (Kotlin)  │ ───────────────────►  │                 activation keys       │
│  core/owner/CloudApi         │  /v1/auth/*           │  src/routes/*   desktop, owner, admin │
│  CloudOwnerRepository        │  /v1/owner/*          └──────────────┬───────────────────────┘
│  OwnerSignInScreen (Google)  │                                      │ D1 binding "DB"
└──────────────────────────────┘                       ┌──────────────▼───────────────────────┐
┌──────────────────────────────┐                       │ D1 "copydesk-db" (SQLite)            │
│ admin-tools/cloud_admin.py   │ ───────────────────►  │  accounts, sessions, shops, licences, │
│ (Mehrzad Technologies only)  │  /v1/admin/*          │  devices, daily_totals, token_lines,  │
└──────────────────────────────┘                       │  ledger_sync, audit                   │
                                                       └──────────────────────────────────────┘
```

Address: `https://copydesk-api.mehrzad.pk` (Workers custom domain), also
`https://copydesk-api.mehrzadtechnologies.workers.dev`.

Secrets (Worker secrets, never in the repo):

| Name | What | Who sets it |
|---|---|---|
| `LICENCE_SIGNING_KEY` | Ed25519 private key (PKCS#8, base64) for key id `mt-cloud-2027` | Generated inside Cloudflare at deploy, never shown |
| `ADMIN_TOKEN` | Long random token for `/v1/admin/*` | Mehrzad Technologies, in the Cloudflare dashboard |

Plain variables: `GOOGLE_CLIENT_IDS` (comma list of OAuth client ids accepted as the token
audience), `SIGNING_KEY_ID`, `TRUSTED_KEYS` (JSON map key id → public key, base64, for
licences signed offline by `admin-tools/licence_tool.py`).

## 3. Data model (D1)

All money is whole rupees (INTEGER). Dates are `YYYY-MM-DD`, times are ISO UTC.

| Table | Key fields | Notes |
|---|---|---|
| `accounts` | `id`, `email` (unique), `name`, `google_sub` (unique), `created_at`, `last_login_at` | One per owner. Created at first Google sign-in |
| `sessions` | `token_hash` (PK), `account_id`, `device_id`, `created_at`, `expires_at` | Owner phone sessions, 90 days. Only a SHA-256 of the token is stored |
| `shops` | `id` (e.g. `JCB-0001`), `name`, `city`, `area_type`, `plan`, `owner_email`, `account_id`, `ledger_sync`, `created_at` | The owner is linked when a Google account with `owner_email` signs in |
| `licences` | `id`, `shop_id`, `plan`, `modules` (JSON), `issued_on`, `valid_until`, `grace_days`, `machine_hash`, `activation_key_hash`, `status` (`active`/`revoked`), `key_id`, `last_checkin_at`, `transfers` | One active licence per shop. `machine_hash` = SHA-256 of the normalised machine code, set at activation |
| `devices` | `id`, `shop_id`, `kind` (`desktop`/`capture`/`owner`), `name`, `token_hash`, `app_version`, `last_seen`, `removed_at` | Desktop gets a device key at activation or first check-in. Owner phones are listed from sessions |
| `daily_totals` | PK (`shop_id`, `day`): `jobs`, `delivered`, `billed`, `opening`, `cash_in`, `cash_out`, `digital_in`, `new_udhaar`, `udhaar_received`, `udhaar_total`, `closed`, `counted`, `updated_at` | Mirrors the desktop's cash-close summary |
| `token_lines` | PK (`shop_id`, `day`, `token_no`): `time`, `services`, `total`, `paid`, `status` | Services from the price list only. No customer, purpose or file |
| `ledger_sync` | PK (`shop_id`, `display_name`): `balance`, `updated_at` | Opt-in. Replaced in full at each upload, wiped when switched off |
| `audit` | `id`, `at`, `actor`, `action`, `detail` | Admin and licence actions |

Retention: token lines older than 60 days are deleted by a daily cron; daily totals are kept.

## 4. Licences

* Same signed format the desktop already reads (`licence.mzl`): `{"body": {...}, "signature": b64}`,
  where the signature is Ed25519 over canonical JSON (keys sorted, no spaces, UTF-8, the same as
  Python's `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)`).
* The Worker signs with key id `mt-cloud-2027`. Its public key is added to
  `desktop/app/licence/issuer_keys.json`, so the desktop verifies cloud licences **offline**.
* **25-character activation key** (`XXXXX-XXXXX-XXXXX-XXXXX-XXXXX`, Crockford base32): made by the
  admin, shown once, stored only as a hash. The desktop sends key + machine code; the Worker binds
  the licence to that machine and returns the signed licence plus a device key.
* **Check-in** (when online, at start-up and every 24 hours; the plan's minimum is every 30 days):
  the desktop sends its signed licence and machine code. The Worker answers:
  `ok` (nothing new), `renewed` (a newer signed licence, for renewal without a visit), `revoked`
  (the desktop then locks new jobs, keeping the ledger readable), or `unknown` (a licence signed
  offline by a key the cloud does not trust). An offline-issued licence with a trusted signature is
  registered in the cloud at its first check-in.
* **PC change**: the admin resets the machine binding (`transfer`, one free a year); the shop
  activates again with a new key.

## 5. Owner sign-in

The plan asks for OTP sign-in by phone or email. Free options from Pakistan:

* **SMS OTP**: charged per SMS on every provider. Not used.
* **Email code**: Cloudflare Email Sending sends to any address only on the paid Workers plan
  ($5 a month). Not used in v0.1; the route can be added later without app changes.
* **Google sign-in**: free, no SMS, and every Android phone has a Google account. **Used.**

Flow: Android Credential Manager → Google ID token → `POST /v1/auth/google` → the Worker checks the
token against Google's public keys (signature RS256, issuer, audience = our client id, expiry,
verified email) → creates or finds the account → links shops whose `owner_email` matches → returns
a 90-day session token, kept in the phone's private storage.

Setup only Mehrzad Technologies can do (Google Cloud console, free): an OAuth **Web** client id
(the audience) and an **Android** client id for package `pk.mehrzad.copydesk` with the signing
key's SHA-1. Until then the app shows "Google sign-in isn't set up yet" and keeps the sample-data
demo.

## 6. API (all JSON, `/v1`)

| Method and path | Auth | Body → answer |
|---|---|---|
| `GET /v1/health` | none | `{ok, version, time}` |
| `GET /v1/licence-keys` | none | trusted public keys |
| `POST /v1/auth/google` | none | `{id_token, device_name}` → `{token, account, shops}` |
| `POST /v1/auth/logout` | owner | ends the session |
| `GET /v1/owner/me` | owner | `{account, shops}` |
| `GET /v1/owner/shops/{id}/snapshot?day=` | owner | shop, day totals, token lines, ledger (if on), licence, devices, `synced_at` |
| `DELETE /v1/owner/shops/{id}/devices/{deviceId}` | owner | removes a device |
| `POST /v1/desktop/activate` | none (activation key) | `{activation_key, machine_code, app_version, device_name}` → `{licence, code, device_key}` |
| `POST /v1/desktop/checkin` | none (signed licence + machine code) | `{licence, machine_code, app_version, device_name}` → `{status, licence?, device_key?}` |
| `POST /v1/desktop/sync` | desktop device key | `{days: [{day, totals, tokens}], ledger_sync, ledger?}` → `{saved}` |
| `POST /v1/admin/shops` | admin | create or update a shop |
| `GET /v1/admin/shops` | admin | list shops with licence state |
| `POST /v1/admin/licences` | admin | `{shop_id, plan, months|valid_until, grace_days}` → `{licence_id, activation_key}` (once) |
| `POST /v1/admin/licences/{id}/renew` | admin | new `valid_until`/plan; the PC picks it up at its next check-in |
| `POST /v1/admin/licences/{id}/revoke` | admin | status `revoked` |
| `POST /v1/admin/licences/{id}/transfer` | admin | clears the machine binding and issues a new activation key |
| `GET /v1/plans` | none | packages and prices (from `PACKAGES`), trial days, payment methods and details |
| `GET /v1/owner/portal` | owner | account, `trial_available`, shops with licence state and last 10 orders |
| `POST /v1/owner/shops` | owner | `{name, city, area_type}` → new shop on this account (5 at most) |
| `POST /v1/owner/shops/{id}/trial` | owner | 14-day trial licence (once per account) → `{activation_key}` |
| `POST /v1/owner/shops/{id}/activation-key` | owner | new key, only while no PC is activated |
| `POST /v1/owner/shops/{id}/orders` | owner | `{package, period: month|quarter|year, method, reference}` → pending order |
| `GET /v1/admin/orders?status=` | admin | orders to check |
| `POST /v1/admin/orders/{id}/approve` or `/reject` | admin | approve extends (or creates) the licence; a trial becomes paid from today |

Errors: `{error: {code, message}}` with HTTP 400/401/403/404/409/429/500. Activation and sign-in
are limited per IP (10 a minute) with a small D1 counter.

## 7. Flows

**Sale and activation.** Admin `POST /admin/shops` (name, city, owner email) → `POST /admin/licences`
→ activation key sent to the shop on WhatsApp → shop types it in Settings > Licence > Activate
online → signed licence saved as `licence.mzl`, device key saved in the shop database.

**Daily.** The desktop's CloudSync runs at start-up and every 15 minutes while the app is open:
check-in once a day, then upload today's totals and token lines (and up to 14 unsent earlier
days). No internet: nothing happens and nothing is lost; it retries later.

**Owner.** Owner mode → Google sign-in (once) → picks the shop if more than one → Today, Jobs,
Udhaar, Licence tabs from `/snapshot`, with pull-to-refresh. The last snapshot is kept on the phone,
so owner mode opens offline with "Last synced at …".

**Website.** copydesk.mehrzad.pk/account → Google sign-in → register shop → free trial or
"Buy Basic" (period, how paid, transaction reference) → Mehrzad Technologies approves the order →
the licence is extended; the owner copies the activation key into the desktop's Settings > Licence.
The `orders` table keeps package, period, amount, method, reference and status; no card or
account numbers.

**Renewal.** Admin renews → the PC's next check-in gets the new signed licence automatically. The
owner sees the new date in the Licence tab.

## 8. Testing

* `backend/test/*.test.mjs` run the real Worker in Miniflare (workerd) with a local D1:
  sign-in with test Google tokens, activation, check-in, renew, revoke, sync, snapshot, privacy
  (fields outside the allow-list are dropped), admin auth.
* A cross-check signs a licence in the Worker and verifies it with the desktop's Python code.
* Desktop: `tests/test_cloud_sync.py` against a fake server. Android: `CloudOwnerRepositoryTest`
  against OkHttp MockWebServer.
* CI (`.github/workflows/backend.yml`) runs the tests and a smoke check of the live address.
