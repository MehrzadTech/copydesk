# CopyDesk Desktop — Architecture, data model and UI flow

CopyDesk is the Windows counter software of the Mehrzad Technologies photostate-shop product.
It runs on one shop PC, fully offline. This document is written before the code and is the
map for it. Everything here follows the product plan of 25 December 2026.

---

## 1. System architecture

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Desktop shell (PySide6)                                                      │
│  Setup wizard → PIN sign-in → Main window (home grid + stacked screens)      │
│  Counter · ID copy · Passport photo · Portal presets · Scan to PDF ·         │
│  PVC copy · Print inbox · Forms · Urdu pad · Ledger · Cash close · Settings  │
├──────────────────────────────────────────────────────────────────────────────┤
│ Job engine (app/modules/*) — pure Python, no Qt, unit-tested                 │
│  cnic_copy   card edge detection, perspective fix, true-size duplex layout   │
│  passport_photo  face guide, white background, sheet layouts                │
│  portal_resize   px + KB targeting                                           │
│  scan_pdf    page clean-up (deskew, B&W, greyscale), multi-page PDF          │
│  pvc_copy    allowed card list + official-marker check (blocks CNIC-like)   │
│  forms       template catalogue, fill, render to PDF/.docx (EN/UR/SD)        │
│  bills       price list, tokens, job ticket, ledger, cash close              │
│  urdu_typing phonetic Roman→Urdu key map                                     │
├──────────────────────────────────────────────────────────────────────────────┤
│ Device layer (app/devices/*) — every Windows-only call degrades gracefully   │
│  scanner     WIA via pywin32 (Windows) → file import fallback                │
│  webcam      OpenCV VideoCapture                                             │
│  phone_server  aiohttp on the LAN + QR pairing + upload page                 │
│  printers    Qt printing at 100 % scale, duplex profiles, calibration sheet  │
│  folder_watch  watchdog (or polling) on WhatsApp/USB/hot folders             │
├──────────────────────────────────────────────────────────────────────────────┤
│ Local storage (app/storage/*)                                                │
│  shop.db (SQLite)   counter, ledger, settings, audit log                     │
│  catalog.db (SQLite) presets, layouts, photo specs, forms, blocked patterns  │
│  workspace/         job files only, purged 24 h after each job (max 72 h)    │
│  backups/           Fernet-encrypted copies of shop.db, last 14 kept         │
├──────────────────────────────────────────────────────────────────────────────┤
│ Licence and update service (app/licence/*, app/sync/*)                       │
│  machine code → signed licence.mzl (Ed25519) → state: valid/grace/locked     │
│  signed .mzpack update packs replace catalog.db                              │
└──────────────────────────────────────────────────────────────────────────────┘
```

Rules that shape the code:

* **Offline by design.** No module makes a network call. The only socket is the local
  phone-capture server, bound to the shop LAN and protected by a one-time pairing key.
* **Job engine has no Qt imports.** Every pipeline is a function from inputs (images, numbers)
  to outputs (images, PDF/.docx files). That is what the tests cover. One exception:
  `modules/forms/render_qt.py` uses Qt's text engine to make form PDFs, because it shapes
  Urdu Nastaliq and Sindhi right-to-left correctly (ReportLab cannot).
* **Device code is optional.** `pywin32`, a scanner, a webcam or a printer may be missing; each
  device class reports `available=False` and the UI offers file import instead.
* **ID images never enter a database, backup or pack.** Only paths and hashes are stored, and
  the files are purged on schedule. The audit log records actions on files, never content.

### Folder layout (inside the agreed monorepo)

```
copydesk/
  desktop/
    main.py                 entry point
    requirements.txt
    app/
      config.py             paths, constants, app data folder
      ui/                   screens, widgets, theme
      modules/              job engine (cnic_copy, passport_photo, portal_resize,
                            scan_pdf, pvc_copy, forms, bills, urdu_typing)
      devices/              scanner, webcam, phone_server, printers, folder_watch
      storage/              db.py, schema, repositories, workspace/purge, backup
      licence/              machine code, licence verify, trusted issuer keys
      sync/                 signed update packs
    assets/                 icons, fonts (drop-in), phone upload page
    installer/              Inno Setup script, PyInstaller spec
    tests/                  pytest suite for the job engine and storage
  shared/
    models/                 schema.sql shared with Android and web
    print-templates/forms/  form templates (JSON), English/Urdu/Sindhi
  admin-tools/
    licence_tool.py         Mehrzad Technologies only: keys, licences, packs
  docs/ARCHITECTURE.md      this file
```

---

## 2. Data model

### shop.db (per shop, backed up)

| Table | Fields | Notes |
|---|---|---|
| shop | id, name, city, area_type, language, currency_rounding | one row |
| staff | id, name, role (owner/operator), pin_hash, pin_salt, active | PBKDF2-SHA256 PIN hash |
| price_item | id, service_code, label_en, label_ur, unit, unit_price, bulk_price, bulk_from_qty, active | seeded by area type |
| customer | id, display_name, phone, kind (walk-in/regular/school/office), credit_limit | **no CNIC field by design** |
| job | id, token_no, day, customer_id, staff_id, status, purpose_stamp, created_at, delivered_at, total, paid, consent_shown, note | one per customer visit; token resets daily |
| job_item | id, job_id, service_code, label, qty, unit_price, line_total, source | what was done and charged |
| job_file | id, job_id, kind, path, sha256, created_at, purge_at, purged_at | row kept after purge for the audit trail |
| ledger_entry | id, customer_id, job_id, type (credit/payment/adjustment), amount, method, created_at, staff_id, note | udhaar register |
| payment | id, job_id, amount, method, created_at, staff_id | money taken at the counter |
| cash_day | day, opening, cash_in, cash_out, digital_in, new_udhaar, expected, counted, closing, closed_by, closed_at | daily close |
| cash_out | id, day, amount, note, staff_id, created_at | petty expenses |
| audit_log | id, at, staff_id, action, job_file_id, detail | scan/print/export/purge/settings_change/pvc_block/login |
| setting | key, value | purge hours, stamp text, folders, printer, backup drive, last_seen_date |
| capture_device | id, name, transport, paired_at, last_seen, key_hash | phones paired by QR |
| printer_profile | printer_name, duplex_mode, offset_x_mm, offset_y_mm | set by calibration print |

### catalog.db (shipped by Mehrzad Technologies, replaced by signed packs)

| Table | Fields |
|---|---|
| portal_preset | id, portal, doc_type, width_px, height_px, dpi, min_kb, max_kb, format, background, source_url, verified_on |
| id_layout | id, doc_kind, width_mm, height_mm, per_page, margin_mm |
| photo_spec | id, name, width_mm, height_mm, face_ratio_min, face_ratio_max, background, sheet_layouts |
| form_category | id, name_en, name_ur |
| template | id, category_id, language, title, keywords, fields_json, body, paper |
| official_link | id, label, url, free_service_note, verified_on |
| blocked_pattern | id, kind (keyword/colour/layout), value |

Portal presets ship marked **unverified**: the plan notes that exact limits are not published
on every portal help page, so each preset shows "check on the portal" until Mehrzad
Technologies fills `verified_on` in a pack.

### Licence file (licence.mzl)

JSON body `{shop_id, shop_name, machine_fingerprint, plan, modules, issued_on, valid_until,
grace_days, issuer_key_id}` plus an Ed25519 `signature` over the canonical JSON. The app holds
only public keys (`app/licence/issuer_keys.json`). The same licence can be pasted as a
"licence code" (base32 text) when sent on WhatsApp.

States:

| State | When | Effect |
|---|---|---|
| none | no licence loaded | activation screen |
| invalid | bad signature, other PC, unknown key | activation screen with reason |
| clock | clock went back > 2 days from the latest date seen | new jobs locked |
| valid | today ≤ valid_until | normal |
| grace | valid_until < today ≤ valid_until + grace_days (15) | banner, normal work |
| expired | after grace | new jobs locked; ledger, statement, backup stay open |

Plans unlock modules: **ID Desk** (id_copy, pvc_copy, passport, portal, scan_pdf),
**Counter** (+ print_inbox, ledger, forms, urdu), **Pro** (all, including later phases).
The counter and ticket are always available so any plan can take payment.

The 25-character activation key of the plan needs the online licence server to expand it
into a signed licence, so v1 uses the file or the pasted code, which both verify offline.

---

## 3. UI flow

```
First run ─► Setup wizard
             1 Pre-check (Windows, RAM, disk, scanner/WIA, printers, WhatsApp folder)
             2 Machine code (copy / show for WhatsApp)
             3 Activate (load licence.mzl or paste code)
             4 Shop (name, city, area type → default prices, language)
             5 Owner PIN + operators, backup recovery code
                  │
Every start ─► Licence check ─► PIN sign-in (staff picker + PIN pad)
                                     │
                                     ▼
 ┌──────────── Main window: home grid ────────────────────────────────────────┐
 │ Counter (home): token queue | module tiles + today's cash | job ticket   │
 │   New token → module → result adds a ticket line → Take payment          │
 │   → paid / udhaar → Mark ready → Delivered → print ticket with consent    │
 │ ID copy: capture front/back (phone QR, scanner, webcam, file)            │
 │   → auto-crop → duplex A4 preview → copies, stamp → Print duplex / PDF /  │
 │   .docx → ticket line                                                    │
 │ Passport photo: webcam/file → face guide + warnings → white background → │
 │   sheet 4/6/8/12 or digital preset → Print / Save                         │
 │ Portal presets: pick portal → checklist → drop files → px/KB → token dir │
 │ Scan to PDF: pages from scanner/phone/webcam/file → clean → merge → KB    │
 │ PVC copy: allowed type → scan front/back → marker check → (blocked dialog │
 │   + audit) or PVC layout                                                 │
 │ Print inbox: watched folders → file, pages, price → attach to token →     │
 │   Print all (B&W / colour)                                               │
 │ Forms: folders + search (EN/UR/Roman Urdu) → fill blanks → A4/legal       │
 │   preview → Print / PDF / .docx into token folder                         │
 │ Urdu pad: phonetic typing → PDF/.docx                                    │
 │ Ledger: customers + balances → add udhaar/payment → statement PDF        │
 │ Cash close (owner PIN): totals → counted cash → close → summary + backup │
 │ Settings (owner PIN): shop, prices, staff, devices & printers + calibration│
 │   folders, privacy (purge 1–72 h, stamp), backup/restore, licence, audit  │
 └───────────────────────────────────────────────────────────────────────────┘
```

Operator vs owner: operators run every job, take payments and add udhaar. Settings, price
edits, ledger adjustments, cash close and exports outside the token folder ask for an owner PIN.

### Duplex alignment

A4 is 210 × 297 mm. A card front placed at `x` mm from the left needs its back at
`210 − x − w` mm (w = 85.6 for ID-1) at the same `y` for a long-edge flip. For short-edge flip
the back goes to `x` and `297 − y − h`. Each printer profile adds `offset_x_mm`,
`offset_y_mm` to back pages only, measured once from the crosshair calibration sheet.

### Privacy controls in code

* Workspace files get `purge_at = created_at + purge_hours` (1–72, default 24; no "off").
* Purge runs at start-up and every 5 minutes; files are overwritten, then deleted; the
  `job_file` row keeps `purged_at`.
* Optional purpose stamp "For {purpose} only, {date}" printed across ID copies.
* The job ticket prints the consent line: what was copied and that ID card copies are deleted
  within the purge window (24 hours by default). Copies in the dated job folders follow the same
  window (`storage/archive.py`).
* Exports outside the token folder ask for the owner PIN and are written to the audit log.
* PVC output refuses CNIC-like scans; the attempt is logged.
* No customer CNIC field, no OCR of ID numbers, no search by ID.
* About screen: "Not affiliated with any government body."

### Known gaps in v0.1 (see README)

* shop.db is plain SQLite in a per-user folder; backups are encrypted (Fernet/AES). SQLCipher
  needs a compiled driver with no well-known Windows wheel, so it is left for a later build.
* Scanner: WIA only; the TWAIN fallback (pytwain) is not in this build.
* Passport photo: OpenCV Haar face detection + GrabCut background; MediaPipe can replace both.
* PVC check: colour layout and machine-readable-zone detection always run; the keyword check
  runs only when Tesseract OCR is installed; crest matching is not built (no crest images may
  ship).
* Phone link: Wi-Fi/hotspot and USB tethering through the local page; Bluetooth and the
  companion Android app are separate.
* Activation: licence file or pasted licence code, offline. The 25-character key and online
  activation need the licence server.
* Screens are in English; Urdu and Sindhi are used in forms, typing and the phone page.
