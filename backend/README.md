# CopyDesk cloud API

Cloudflare Worker + D1 on the free plan. Map and data model: `docs/BACKEND_ARCHITECTURE.md`.

- Live: https://copydesk-api.mehrzad.pk (also https://copydesk-api.mehrzadtechnologies.workers.dev)
- Worker `copydesk-api`, D1 database `copydesk-db`, daily clean-up cron at 02:17 Karachi time.
- Health: `GET /v1/health` shows whether the database, licence signing, Google sign-in and admin
  routes are set up.

## Files

| File | What |
|---|---|
| `src/worker.js` | The whole API in one module (no imports, no build step) |
| `schema.sql` | D1 tables. Safe to run again (`CREATE … IF NOT EXISTS`) |
| `test/api.test.mjs` | Runs the Worker locally with `wrangler dev` and a local D1, then calls every route |
| `wrangler.toml` | Same settings as the live Worker, for `wrangler dev` and `wrangler deploy` |

```sh
npm ci
npm test          # 5 tests: sign-in, activation, check-in, renew, transfer, revoke, sync, privacy, limits
```

## Two setup steps for Mehrzad Technologies

### 1. Admin token (to create shops and licences)

Cloudflare dashboard → Workers & Pages → **copydesk-api** → Settings → Variables and Secrets →
Add → type **Secret**, name `ADMIN_TOKEN`, value: a long random password of at least 24 characters
(keep it in your password manager). Then use `admin-tools/cloud_admin.py`:

```sh
export COPYDESK_ADMIN_TOKEN=...            # PowerShell: $env:COPYDESK_ADMIN_TOKEN = "..."
python admin-tools/cloud_admin.py add-shop --name "Talani Photostate" --city Jacobabad --owner-email owner@gmail.com
python admin-tools/cloud_admin.py issue --shop JAC-0001 --plan counter --months 12
python admin-tools/cloud_admin.py shops
```

`issue` prints the 25-character activation key once. The shop types it in CopyDesk →
Settings → Licence and updates → **Activate online**.

### 2. Google sign-in for owner mode (free)

In Google Cloud console (console.cloud.google.com), with any project:

1. APIs & Services → OAuth consent screen: app name CopyDesk, user type External, your support
   email. Publish it (only basic profile and email are used, so Google needs no review).
2. Credentials → Create credentials → OAuth client ID → **Web application**, name
   "CopyDesk server". Copy its client ID (ends in `.apps.googleusercontent.com`).
3. Credentials → Create credentials → OAuth client ID → **Android**, package name
   `pk.mehrzad.copydesk`, SHA-1 of the signing key:
   - test APKs from GitHub Actions: `android/keystore/README.md` gives the SHA-1 of the debug key in the repo;
   - your Play Store release key: add a second Android client with its SHA-1 (Play Console → App integrity).
4. Cloudflare dashboard → **copydesk-api** → Settings → Variables and Secrets → edit
   `GOOGLE_CLIENT_IDS` (type Text) → paste the **Web** client ID.
5. In `android/app/build.gradle.kts`, set `GOOGLE_WEB_CLIENT_ID` to the same Web client ID and
   push, so a new APK is built.

Until both are done, owner mode says "Google sign-in isn't set up yet" and offers the sample-data demo.

### 3. Website "My account" (package activation)

copydesk.mehrzad.pk/account lets an owner sign in with Google, register a shop, start the 14-day
free trial, get an activation key and send a package payment (Basic: Rs 3,000 a month,
Rs 8,500 for 3 months, Rs 30,000 a year). Payment stays manual for now:

1. Google Cloud → Credentials → the **Web** client → **Authorized JavaScript origins** → add
   `https://copydesk.mehrzad.pk` (without it, the Google button on the website shows an error).
2. Cloudflare → copydesk-api → Settings → Variables → add `PAYMENT_DETAILS` (Text): the JazzCash,
   Easypaisa or bank account the owner should pay to. Until then the page says to ask on WhatsApp.
3. When an owner pays: `python admin-tools/cloud_admin.py orders`, check the reference in your
   JazzCash/Easypaisa/bank app, then `approve ORDER_ID` (or `reject ORDER_ID --note "..."`).
   Approving extends the shop's licence; the PC picks it up at its next check-in, and a shop that
   isn't activated yet gets its key on the website.

Prices and payment details can be changed on copydesk.mehrzad.pk/admin (Prices and payment); what is
saved there wins over the `PACKAGES` and `PAYMENT_DETAILS` variables. The admin page and the Android
app's Admin screen work for the Google accounts in `ADMIN_EMAILS`; `ADMIN_TOKEN` stays for
admin-tools on a PC.

## Deploying changes

This repo's sessions deploy through the Cloudflare API (upload `src/worker.js` with the bindings
below). With a Cloudflare API token on your own PC, `npx wrangler deploy` does the same; `keep_vars`
keeps what you set in the dashboard. **Keep the `LICENCE_SIGNING_KEY` secret**: an upload through
the API must pass `keep_bindings: ["secret_text"]`, or the key is lost and every PC would need a
desktop app with a new public key.

| Binding | Type | Value |
|---|---|---|
| `DB` | D1 | `copydesk-db` (dd4f460d-aa2b-4895-8c6a-28102a5dcdf5) |
| `LICENCE_SIGNING_KEY` | secret | Ed25519 private key, made inside Cloudflare, never shown |
| `SIGNING_PUBLIC_KEY` | text | `RLtKnAig4i747BQZzdEZ//4YCqT7bq6696rAotNOulk=` (also in `desktop/app/licence/issuer_keys.json`) |
| `SIGNING_KEY_ID` | text | `mt-cloud-2027` |
| `GOOGLE_CLIENT_IDS` | text | the Web OAuth client ID (step 2) |
| `TRUSTED_KEYS` | text | JSON of other trusted licence keys, e.g. the offline `licence_tool.py` key: `{"mt-2027": "<base64>"}` |
| `ADMIN_TOKEN` | secret | step 1 |
| `ADMIN_EMAILS` | text | Google email(s), comma separated, that are admin on copydesk.mehrzad.pk/admin and in the Android app |
| `PACKAGES` | text | `[{"id":"basic","name":"Basic","plan":"counter","month":3000,"quarter":8500,"year":30000}]` |
| `PAYMENT_DETAILS` | text | where owners send payment (step 3) |

Schema changes: add `ALTER TABLE` lines to a new file under `migrations/` and run them in the
Cloudflare dashboard (D1 → copydesk-db → Console) or with `wrangler d1 execute copydesk-db --remote`.
