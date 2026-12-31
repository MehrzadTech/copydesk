# CopyDesk desktop rollout

## Phase 1 · Govt jobs and forms

The desktop app reads the public [SPSC advertisements](https://spsc.gov.pk/advertisement.php), [SPSC forms](https://spsc.gov.pk/FormsNotifications.php) and [PPSC jobs](https://www.ppsc.gop.pk/Jobs.aspx) alongside the existing CopyDesk feed. Checks run on startup when due, then every 30 minutes while the app is running. Refresh requests a fresh check. If a site fails, the shop keeps the last list for that source.

Choose **Govt jobs** on Home. Search by department, case number or post. Use **Include closed** for past deadlines still in the feed. SPSC lists whole adverts. PPSC supplies individual posts and cases. **SPSC forms** is a reference library. Verify the exam and version on the official page before use. Online-only applications must be completed on their official portal.

Open a PDF to cache it for offline use. **Fill / edit copy** lets the operator place text on PDF forms or edit a DOCX form. For a PDF, type text, click the baseline, then repeat. Use the page and zoom controls or Undo on page. Save the copy in the customer token and select it to download or print. Adverts are read-only. Print inbox lets the operator check the price and pages before printing. No automatic application submissions, passwords or OTP collection.

### Regression checks

Run the desktop virtual environment's Python with `-m unittest discover -s tests -p test_job_sources.py -v`. Recheck live URLs after a site redesign. Verify that stale lists stay marked, deadlines use the shop PC's date and no former customer's print selection carries over.

## Proposed next phases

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
