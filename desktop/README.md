# CopyDesk — photostate shop counter software (Windows desktop)

CopyDesk turns the shop PC into a fast, offline counter: ID card copies at true size and
back-to-back, passport photos with a white background, portal photo/signature resizing to the
exact pixel and KB limit, scan to PDF, PVC copies of school/staff cards (official cards
refused), a print inbox for WhatsApp files, an English/Urdu/Sindhi forms library, tokens and
job tickets, udhaar ledger and daily cash close. Made by Mehrzad Technologies.
CopyDesk is not affiliated with any government body.

This folder is the `copydesk` monorepo with the desktop app built:

```
copydesk/
  desktop/          Windows app (Python + PySide6)       ← this release
  shared/           SQL schemas and the forms library (used by desktop, Android and web)
  admin-tools/      licence and update-pack signing — Mehrzad Technologies only
  docs/             ARCHITECTURE.md: architecture, data model and screen flow
```

## 1. Run it on Windows 10/11 (from source)

Install Python 3.12 (64-bit) from python.org, ticking "Add python.exe to PATH". Then in
PowerShell:

```powershell
cd copydesk\desktop
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

`python main.py --demo` starts with a throwaway data folder, handy for trying things out.
Real shop data lives in `%LOCALAPPDATA%\CopyDesk` (shop.db, catalog.db, workspace, backups,
licence.mzl).

## 2. Licences (one-time setup at Mehrzad Technologies)

CopyDesk only trusts licences signed with your private key. Before the first run:

```powershell
cd copydesk\admin-tools
python licence_tool.py init-keys --key-id mt-2027
```

This keeps the private key in `admin-tools\keys\` (keep it offline, back it up, never ship it)
and adds the public key to `desktop\app\licence\issuer_keys.json`.

For each shop PC:
1. Start CopyDesk. The setup wizard shows the **machine code** (e.g. `ABCD-EFGH-IJKL-MNOP`).
2. Issue the licence:
   `python licence_tool.py issue --key-id mt-2027 --machine ABCD-EFGH-IJKL-MNOP --shop-id JCB-0001 --shop-name "Shop name" --plan counter --months 12`
   (plans: `id_desk`, `counter`, `pro`, `trial` with `--days 14`).
3. Send the printed licence code (starts `CDL1-`) on WhatsApp, or the `.mzl` file by USB/AnyDesk.
   The shop pastes or loads it on the Activate step, or later in Settings › Licence.

Rules built in: 15-day grace after expiry with a banner, then new jobs lock while the ledger,
statements and backups stay open; a clock moved back more than 2 days is refused; an edited
licence or one for another PC is refused.

### Online activation and the cloud (v0.2)

With internet there is a shorter way: issue a licence in the cloud
(`python admin-tools/cloud_admin.py issue --shop JAC-0001`, see `backend/README.md`) and send the shop
the 25-character activation key. The shop types it in Settings › Licence and updates ›
**Activate online**; the cloud binds it to that PC and returns a signed licence that works offline.

When the PC is online, CopyDesk checks the licence once a day (renewals arrive by themselves, and a
licence that was stopped or moved to another PC locks new jobs) and sends the owner's phone the day's
totals and token list every 15 minutes. Customer names and balances are sent only if the owner ticks
ledger sync in the same tab. Scans, photos, ID numbers, form values and phone numbers are never sent
(`app/sync/cloud.py`). With no internet nothing changes: the shop keeps working.

Licences signed offline with `licence_tool.py` keep working and are registered in the cloud at their
first check-in once you add that key's public half to the Worker's `TRUSTED_KEYS`.

## 3. Daily use (the screens)

* **Counter** — token queue, job tiles, today's cash, and the job ticket (add items, take
  cash/JazzCash/Easypaisa/Raast/bank payment, move the rest to udhaar, ready, delivered,
  print ticket with the consent line, delete files now).
* **ID copy** — capture front and back (phone QR, scanner, webcam or file); the card is
  found in a scan or an ordinary phone photo (in a hand, on a busy table), perspective fixed,
  turned upright by its portrait and cropped to its true size: 85.6 × 54 mm (ID-1), 105 × 74,
  125 × 88 mm, or its own proportions. **Set corners by hand** covers the photos it can't read.
  Type any number of copies: both sides on one page (five copies a sheet) or double-sided (ten a
  sheet, with the matching sides exactly behind each other), going on to more sheets when needed. A printer that can't turn the paper prints one side,
  waits for the paper to be turned, then prints the other;
  optional "For … only, date" stamp; Print, PDF or editable .docx. Print the calibration
  sheet once per printer and enter the offsets in Settings.
* **Passport photo** — face guide with checks (no face, tilt, turned head, shadow, small or cut-off
  head, open mouth), sideways photos turned upright, uneven light corrected, plain background in seven
  colours, eight real coats to put on (movable), optional black border, nudge/zoom. 35 × 45 mm by
  default, then the other sizes used in Pakistan, visa sizes or any size typed in; sheets on A4, 4×6
  or 5×7 with a preview. Works offline with the small models in `assets/models`; a portal upload gets
  the photo without the border.
* **Portal presets** — pick the portal, then size each item to its pixel and KB limit;
  files are named and saved in the token folder. Preset limits ship as examples marked
  "check" until confirmed in an update pack; a custom size is always available.
* **Scan to PDF** — pages from any source, cleaned (deskew, shadows, B&W/grey/colour),
  reordered by drag, merged into one PDF with an optional KB limit.
* **Bulk ID cards** — school, staff and club cards from an Excel or CSV list and a folder of photos
  (matched by roll number or name). Ten cards on an A4 sheet with the back behind the front, or one per
  page for a PVC card printer. Official wording, CNIC numbers and CNIC-like colours are refused
  (`app/modules/id_cards/guard.py`), and this can't be switched off.
* **PVC copy** — school, staff, club, business and event cards only. Green CNIC-style
  layouts and machine-readable zones are refused, logged, and offered as a paper copy.
* **Print inbox** — new files from the WhatsApp Desktop download folder, other watched
  folders and USB drives, grouped by arrival, with pages and price; print and add to the ticket.
* **Forms** — 25 starter templates (applications, affidavit text, office/HR, school,
  college/university, jobs, utilities) in English, Urdu and Sindhi, searchable in Roman Urdu;
  fill the blanks, preview, PDF/.docx/print. Phonetic Urdu/Sindhi typing built in.
* **Wedding and visiting cards** (Pro) — 6 wedding and 5 visiting card designs in 8 colours, in Urdu or
  English. Type the names, dates and places and the card changes at once. Prints on A4 with cut marks
  (2, 3 or 10 cards a sheet) or on card-size paper, front and back; also a picture for WhatsApp and a
  PDF. Designing is billed once per token (rate "Wedding / visiting card design"), and each printed side as
  a normal colour or B&W page. The designs are drawn by `app/modules/cards/render.py`.
* **Urdu typing** — phonetic keyboard pad, PDF/.docx.
* **School paper maker** — MCQs, short and long questions in English, Urdu or Sindhi (or two languages in
  one question). Type them, or paste many from Word or WhatsApp. Two papers on one A4 or one, text sized to
  fit, marks added up, "attempt any 5", lines to write on. The answer key is a page of its own. Papers are
  saved by themselves for next term. The bill gets the typing once and every page printed.
* **Ledger** — customers, balances, payments, udhaar, owner adjustments, statement PDF.
* **Cash close** — expected vs counted cash, digital and udhaar totals, summary PDF and a
  backup.
* **Time saved** — about how much counter time CopyDesk saved: the real count of ID copies, photo
  sheets, forms, scans, prints and day closings on this PC, times the minutes each one saves. The
  minutes are estimates (`KINDS` in `app/modules/savings.py`); the owner changes them on the screen.
  In the last days of a free trial, and after it ends, the yellow or red line at the top says the same.
* **Settings (owner PIN)** — shop, prices, staff and PINs, printers and duplex profiles,
  scanner, watched folders, privacy (auto-delete 1–72 h, screen lock), backup/restore with the
  recovery code, licence, update packs, audit log.

**Correction before printing (v0.3).** ID copy and Scan to PDF show the customer's own card or page
with each tone preset already applied: Original, Standard clean, Auto balance, Faded card, Dark photo,
Whiten paper (removes shadows), Clean greyscale, B&W photocopy (pages), Darken light text and Vivid
colour. A suggestion is picked for each new picture; tap another one and it stays for the next
picture. A strength slider softens it. The print and PDF use the full-resolution picture
(`app/modules/tone.py`).

**Files from the phone, Bluetooth and Open file (v0.4).** The phone app's "Send files to PC" sends
PDF, Word, Excel and pictures (for example what customers sent on WhatsApp) over Wi-Fi; they land in
Print inbox (`workspace/_from_phone`, deleted with the rest of the workspace after the privacy
window). Print inbox > **Receive by Bluetooth** opens Windows' own Bluetooth receive window
(`fsquirt -receive`) and lists what arrives; on the phone use "Send by Bluetooth". **Open file**
(top bar, and Open files… in Print inbox) loads any PDF, picture or Office file on the PC.

**Connect phone (v0.3).** The phone link starts with CopyDesk. "Connect phone" (top bar) shows a QR
and a 6-digit code. The CopyDesk Android app scans the QR, or uses "Find PC on this Wi-Fi" and the
code, and gets its own token, so it stays connected after restarts and IP changes until removed in
the same window. Any phone camera can still open the QR's upload page. Ports: TCP 8765 (photos),
UDP 8766 (Wi-Fi search). The installer allows CopyDesk for the local network on private and public
Wi-Fi profiles (local subnet only).

## 4. Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest -q tests
```

65 tests cover layout maths (duplex mirroring, fit on page), card detection, KB targeting,
PDF size targets, licence signing/grace/clock rules, counter/ledger/cash-close totals, purge,
encrypted backup/restore, forms, PVC block, signed update packs, the phone upload server and
a headless open of every screen.

## 5. Build the .exe and installer

```powershell
cd copydesk\desktop
installer\build.bat
```

This runs the tests, builds `dist\CopyDesk\CopyDesk.exe` with PyInstaller
(`installer\copydesk.spec`) and, if Inno Setup 6 is installed, compiles
`installer\copydesk.iss` into `dist\CopyDesk-Setup-0.1.0.exe`. Silent install over AnyDesk:
`CopyDesk-Setup-0.1.0.exe /VERYSILENT /NORESTART`. The plan suggests Nuitka for harder-to-read
builds; PyInstaller is used here because it is simpler to get working first.

## 6. Privacy rules in the code

ID card copies are deleted 24 hours after they are made (owner can choose 1–72 hours, never off),
both the working copy and the one in the dated job folder, even when the job is marked Keep files.
Working copies of other scans and PDFs go on the same timer; their job folder copies stay until
deleted or for the days set in Settings. No OCR of ID numbers; a CNIC number is stored only in the
optional customer forms service, with the customer's consent, and goes after 90 days unused; consent line on every ticket; owner PIN and audit entry for exports; screen locks when
idle; backups never contain ID images.

## 7. Known limits

See the end of `docs/ARCHITECTURE.md`. Real scanners, printers, duplex alignment on actual
paper, webcams and the Windows-only code paths need testing on shop PCs before the pilot.
