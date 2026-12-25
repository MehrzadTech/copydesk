# CopyDesk Android — Architecture, data model and UI flow

The CopyDesk Android app is the shop phone's half of the Mehrzad Technologies photostate-shop
product. It has two modes in one app, as the product plan of 25 December 2026 sets out:

* **Capture mode** (any plan, up to 2 phones): pairs with the shop PC by QR code, photographs
  card fronts and backs, document pages and passport photos, and sends each photo straight to
  the PC over the shop's own link (Wi-Fi, hotspot or USB tethering). Nothing goes to the gallery.
* **Owner mode** (Counter and Pro plans): today's jobs, cash, udhaar and licence status for the
  shop owner.

This document is written before the code and is the map for it. The look follows the desktop
app (docs/ARCHITECTURE.md, desktop/app/ui/theme.py).

---

## 1. System architecture

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ UI (Jetpack Compose, one Activity, navigation-compose)                        │
│  Splash (Android 12+ SplashScreen API) → Onboarding → Home                    │
│  Capture: Pair (QR) · Capture hub · Camera (card / pages / photo) · Send queue│
│  Owner: Today · Jobs · Udhaar · Licence          Settings / About             │
├───────────────────────────────────────────────────────────────────────────────┤
│ Android services (app/)                                                       │
│  camera/    CameraX preview + ImageCapture + ImageAnalysis                    │
│             QrAnalyzer (ML Kit, bundled model, offline)                       │
│             auto-capture feed (luma grid → AutoShutter)                       │
│  link/      LinkManager: picks the route to the PC (Wi-Fi network first,      │
│             then the default route for hotspot / USB tethering), status flow  │
│  data/      Prefs (SharedPreferences): pairing, phone name, auto-capture,     │
│             onboarding done                                                   │
│  capture/   CaptureFiles: private cache folder, purged on start and unpair    │
├───────────────────────────────────────────────────────────────────────────────┤
│ core/ (pure Kotlin/JVM, no Android imports, unit-tested)                      │
│  pairing/   PairingCode: parse + validate the desktop QR                      │
│  link/      PcClient: the desktop phone-server protocol over OkHttp           │
│  queue/     SendQueue: one-at-a-time sender, retry, delete-after-send         │
│  capture/   JobKind, CaptureState (front→back, pages, photo), AutoShutter,    │
│             LumaGrid, FrameGeometry                                           │
│  owner/     owner-mode models, CloudApi, CloudOwnerRepository, sample data    │
│  util/      Money (Rs formatting)                                             │
└───────────────────────────────────────────────────────────────────────────────┘
```

Rules that shape the code:

* **Photos never touch the gallery.** CameraX writes into the app's private cache
  (`cache/capture/`), the file is uploaded and then deleted at once. Leftovers are purged when the
  app starts, when the phone is unpaired and from Settings. No MediaStore, no storage permission.
* **The photo leaves the phone only to the paired shop PC.** The QR is accepted only when it
  points at a private LAN address (10.x, 172.16–31.x, 192.168.x, 169.254.x) with a valid
  one-time key. The app makes no internet calls in capture mode.
* **Upright pixels.** The app rotates the photo itself and writes a fresh JPEG without EXIF, so
  the PC's OpenCV pipeline gets the card the right way up whatever the phone's EXIF handling.
* **Screen privacy.** The camera screen sets `FLAG_SECURE`, so ID cards don't appear in
  screenshots or the recent-apps preview. Backups are off (`allowBackup=false`).
* **core/ has no Android imports**, so the protocol, queue, capture flow and owner logic are
  tested on a plain JVM, including against the real desktop phone server.

### The PC link (matches desktop/app/devices/phone_server.py exactly)

The desktop runs an aiohttp server on port 8765 and shows a QR code holding
`http://<pc-ip>:8765/p/<key>`, where `<key>` is `secrets.token_urlsafe(12)`.

| Call | Request | Desktop reply |
|---|---|---|
| Status / ping | `GET /s/<key>` | `200 {"prompt": "front"}`; `403` text when the key changed |
| Upload | `POST /u/<key>` multipart: `side` (≤10 chars), `device` (≤40 chars), `file` (`.jpg`) | `200 {"ok": true, "count": 1}`; `415 {"ok": false, "error": …}`; `413` too large (25 MB); `403` key changed |

`side` is `front`, `back`, `page` or `photo`. The desktop's capture bar uses `front`/`back` for
ID copy and its own current slot for the other modules, so pages and photos land in whichever
module is open on the PC. The key stays the same while the PC app runs, until the operator presses
**New code**; then the phone shows "Pairing code expired, scan the new QR".

Routing: if the phone is a Wi-Fi client of a hotspot or router with no internet, Android may
send traffic over mobile data. LinkManager therefore tries a socket bound to the Wi-Fi (or
Ethernet) network first, then the default route, which covers the phone being the hotspot
and USB tethering. Cleartext HTTP is allowed only because the link is the shop LAN.

Bluetooth (plan's fallback) is not in v0.1: the desktop server has no Bluetooth side yet.

### Owner mode and the cloud

Owner mode reads through one interface, `OwnerRepository.load(today)`:

* `CloudOwnerRepository` (core/owner/CloudOwner.kt) reads `GET /v1/owner/shops/{id}/snapshot`
  from the CopyDesk cloud (`https://copydesk-api.mehrzad.pk`, backend/, docs/BACKEND_ARCHITECTURE.md)
  and keeps the last answer per shop, so owner mode opens offline with a banner.
* `SampleOwnerRepository` stays as the "Try it with sample data" demo.

Sign-in: Google through Android's Credential Manager (`auth/GoogleSignIn.kt`) gives an ID token;
`POST /v1/auth/google` returns a 90-day CopyDesk session. The phone keeps only the session token,
the shop list and the last snapshot (`data/OwnerAccountStore.kt`, private storage, backups off).
A shop appears when its owner email (set by Mehrzad Technologies) matches the Google account.
The Web OAuth client id goes in `GOOGLE_WEB_CLIENT_ID` (app/build.gradle.kts); until it is set
the sign-in button is off and the demo is offered. Debug APKs are signed with the fixed key in
`android/keystore/` so the Android OAuth client's SHA-1 stays the same.

The PC's local server still exposes no owner data: owner numbers come only from the cloud, which
the PC fills when online (desktop/app/sync/cloud.py).

### Folder layout (inside the agreed monorepo)

```
copydesk/
  android/
    settings.gradle.kts, build.gradle.kts, gradle/libs.versions.toml, gradlew
    core/                      pure Kotlin library + JUnit tests
    app/                       Android app (Compose)
      src/main/java/pk/mehrzad/copydesk/
        MainActivity.kt, CopyDeskApp.kt (AppContainer)
        camera/  link/  data/  capture/
        ui/theme/ ui/components/ ui/nav/ ui/screens/
      src/main/res/            splash theme, adaptive icon, Nastaliq font, network config
  docs/ANDROID_ARCHITECTURE.md this file
```

Package and application id: `pk.mehrzad.copydesk`. minSdk 26 (Android 8), target/compile SDK 35.

---

## 2. Data model

### On the phone (SharedPreferences `copydesk`, private)

| Key | Type | Notes |
|---|---|---|
| onboarded | Boolean | onboarding seen |
| pc_host, pc_port, pc_key | String, Int, String | the pairing; cleared by Unpair |
| paired_at | Long (ms) | shown in Settings |
| phone_name | String | sent as `device`, default `CopyDesk app · <model>` |
| auto_capture | Boolean | default on |

No photo, card number, customer name or job data is stored on the phone.

### core models

| Model | Fields |
|---|---|
| PairingCode | host, port, key → statusUrl, uploadUrl, display |
| JobKind | ID_CARD (front, back · card frame 85.6 × 54 mm), DOCUMENT (page, repeats · A4 frame), PASSPORT_PHOTO (photo · 35 × 45 mm frame) |
| CaptureState | kind, taken → current shot, step label, isComplete |
| QueueItem | id, file, side, label, createdAt, state (WAITING / SENDING / SENT / FAILED), error |
| SendOutcome | Sent(count) · Failed(message) · Expired(message) |
| LinkStatus | Online(prompt) · Expired(message) · Unreachable(reason) · Failed(code, message) |

### Owner mode (mirrors the plan's cloud collections; no customer records unless ledger sync is on)

| Model | Fields | Cloud source |
|---|---|---|
| ShopInfo | name, city, plan | shops |
| DayTotals | date, jobs, opening, cashIn, cashOut, digitalIn, newUdhaar, udhaarTotal, closed, counted → expectedCash | daily_totals (+ cash close fields) |
| JobLine | tokenNo, time, services, total, paid, status → due | proposed `daily_jobs` (token level, **no customer names**) |
| UdhaarBalance | displayName, balance, updatedOn | ledger_sync (opt-in on the PC) |
| LicenceInfo | plan, validUntil, graceDays, devices → state(today), daysLeft(today) | licences, devices |
| Alert | title, body, level | derived: licence, backups, updates |

Job statuses and colours are the desktop's: waiting (grey), working (blue), ready (green),
delivered (light grey), cancelled (red). Licence states follow the desktop: valid, grace
(15 days after valid_until), expired.

---

## 3. UI flow

```
Launch ─► System splash (navy, CopyDesk mark, "Mehrzad Technologies" on Android 12+)
             │  held while settings load; fades out
             ▼
First run ─► Onboarding: what it does · privacy promise · Allow camera ─► Home
             ▼
Home ─ brand header · PC link card (Connected / Can't reach / Not paired)
     ├─ Capture mode ─► (not paired) Pair ─► Capture hub
     │                    QR scanner (ML Kit) or type the address under the QR
     │                    ─► ping /s/<key> ─► saved
     │   Capture hub: PC card · ID card (front + back) · Document pages · Passport photo
     │                · Send queue (n waiting / failed)
     │     ─► Camera: guide frame · step pills (Front ▸ Back / Page n / Photo) ·
     │        auto-capture when steady (cards, pages) or shutter · torch
     │        each shot ─► rotate upright ─► queue ─► POST /u/<key> ─► delete file
     │        ID card done ─► "Both sides sent" ─► Next card / Done
     │   Send queue: per photo Sending / Sent / Not sent + Retry / Remove · Delete unsent
     ├─ Owner mode ─► Sample data banner · tabs: Today (jobs, cash in, digital, new udhaar,
     │                cash drawer) · Jobs (token list, status chips) · Udhaar (balances or
     │                "ledger sync is off") · Licence (plan, days left, devices, alerts)
     └─ Settings: paired PC, Test connection, Pair again, Unpair · phone name ·
                  auto-capture · delete unsent photos · About (version, privacy, not
                  affiliated with any government body)
```

### Auto-capture (AutoShutter)

Each analysis frame (≈640 × 480 luma) is averaged into a 16 × 12 grid. The shutter fires when
the grid has barely changed for 0.9 s (mean change < 6), the view is bright enough (mean > 35)
and something is in it (spread > 12). After a shot it waits for a big change (mean > 18), the
card being flipped or swapped, before it can fire again, so front and back come one each.

### Look (from the desktop theme)

| Token | Value | Use |
|---|---|---|
| Primary | #2447A8 | buttons, active step, links |
| Primary light | #E6EEFF | tile press, selected rows |
| Canvas | #F3F5F9 | screen background |
| Line | #DDE2EC | card borders |
| Text / Muted | #1B2230 / #5B6478 | body / secondary |
| OK / Warn / Bad | #1E8A4C / #C77700 / #C8372D | status, success and danger buttons |
| Navy | #0F1B3D | brand header, splash, icon |
| Amber | #F2A541 | banners |

Cards are white with a 1 dp line border and 12 dp corners; buttons have 8 dp corners; chips are
the status colour at 13 % on its own colour text, like the desktop.

### Known gaps (v0.2)

* Owner mode needs the Google OAuth client ids (backend/README.md) before sign-in works; until
  then only the sample-data demo runs. Renewal inside the app and push alerts are not built.
* Bluetooth transfer is not built (the desktop has no Bluetooth side yet).
* The capture link is plain HTTP on the LAN with the QR key as the secret, exactly as the
  desktop serves it; the plan's encrypted link needs a matching desktop change.
* Auto-capture uses frame steadiness, not card-edge detection; the PC does the crop.
* English UI with one Urdu guidance line; full Urdu and Sindhi screens come later.

### Screen previews

`docs/android-screens/` holds a picture of each screen. They were drawn from this app's own
Compose code with the desktop Compose renderer, because the Android build tools couldn't be
downloaded where the code was written. The camera view in them is a mock (a sample school card
or QR pattern), and status bars and fonts can differ slightly on a phone.
