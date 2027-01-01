# CopyDesk desktop rollout

## Phase 1 · Govt jobs and forms

The desktop app reads the public [SPSC advertisements](https://spsc.gov.pk/advertisement.php), [SPSC forms](https://spsc.gov.pk/FormsNotifications.php) and [PPSC jobs](https://www.ppsc.gop.pk/Jobs.aspx) alongside the existing CopyDesk feed. Checks run on startup when due, then every 30 minutes while the app is running. Refresh requests a fresh check. If a site fails, the shop keeps the last list for that source.

Choose **Govt jobs** on Home. Search by department, case number or post. Use **Include closed** for past deadlines still in the feed. SPSC lists whole adverts. PPSC supplies individual posts and cases. **SPSC forms** is a reference library. Verify the exam and version on the official page before use. Online-only applications must be completed on their official portal.

Open a PDF to cache it for offline use. **Fill / edit copy** lets the operator place text on PDF forms or edit a DOCX form. For a PDF, type text, click the baseline, then repeat. Use the page and zoom controls or Undo on page. Save the copy in the customer token and select it to download or print. Adverts are read-only. Print inbox lets the operator check the price and pages before printing. No automatic application submissions, passwords or OTP collection.

### Regression checks

Run the desktop virtual environment's Python with `-m unittest discover -s tests -p test_job_sources.py -v`. Recheck live URLs after a site redesign. Verify that stale lists stay marked, deadlines use the shop PC's date and no former customer's print selection carries over.

## Phase 2 · Current desktop coverage

Job checklists keep document ticks with the customer token and link to the official portal. A closed post cannot open another advert's checklist. School paper and answer key printing, bulk cards and page checks are also available. The remaining application work includes resumable drafts, multiple education and employment records in saved profiles, fee and receipt tracking, and more verified sources.

## Phase 3 · Desktop trial

Open **PDF tools** from Home. Add unlocked, print-ready PDFs, drag pages into order, then rotate, remove or extract selected pages. Preview before saving a new PDF or splitting to a new folder. Signed and interactive forms need a separate print-ready copy. Compression may convert text to images. Check readability and final KB before uploading. Searchable output uses the offline Windows English OCR language pack for image-only pages. Check recognition manually.

**A4 booklet** pads the end with blank pages. Use **Print** directly from PDF tools to pass the booklet to Print inbox. Select only that booklet without a preset. Print a single proof first. Turn manual sheets on the short edge. If printing a saved PDF elsewhere, choose landscape A4, actual size and short-edge duplex. Check the fold and both sides before making a batch.

In **Passport photo**, choose an automatic or custom grid that fits the sheet. **Official photo · crop only** retains the original lighting, clothes and background. Confirm the authority's photo rules and measure a printed proof at actual size.

## Rollout checklist

Work through small releases and review each with urban and rural operators before increasing scope.

| Phase | Desktop work | Check before release |
|---|---|---|
| 2 | Application drafts, multiple qualifications and jobs in consented profiles, document checklists, fee and receipt tracking, additional verified job portals | Resume a draft after sudden shutdown without retaining passwords or OTPs |
| 3 | PDF split, merge, page tools, target KB, OCR and booklet layouts. Passport sheet grids and official-photo mode | Trial on low-memory PCs at 1366 × 768 and verify physical page size |
| 4 | Quick copy billing, copier meters by supported model, wastage, material costs, school pricing and margins | Reconcile a day's billed pages with machine readings |
| 5 | Order tracking for WhatsApp, school batches, binding quotes, stationery POS, purchases and suppliers | Trace one order from quotation through delivery and stock usage |
| 6 | Authorized merchant payment confirmation, refunds, multiple PCs, backups and retention controls | Test provider callbacks, duplicate payments, restore and access controls |
| 7 | Regional service packs, local OCR and assisted form drafting with human review | Pilot in urban and rural shops with Urdu and Sindhi users |

Android work is deferred until requested. Coordinate the phone's offline queue, owner dashboard and operator functions with the desktop workflows in separate releases.
