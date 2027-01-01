"""Missed billing: what the print queue says against what was billed."""
from datetime import date, datetime, timezone

from app import whatsapp as WA
from app.devices.page_meter import (DEVMODE, DOCUMENT, PRINTED, STATUS_DELETING, STATUS_PRINTING, SUBMITTED, TOTAL,
                                     QueueJob, Spooler, Tracker, _Seen, is_paper, tag)
from app.modules import print_check as PC
from app.modules.bills import counter as C
from app.sync import cloud as CL

TODAY = date.today().isoformat()


def job(no=1, total=0, doc="Letter - Word", copies=1, status=0, printed=0, printer="HP"):
    at = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="milliseconds")
    if no not in job.at:
        job.at[no] = at
    return QueueJob(printer, no, job.at[no], doc, total, printed, copies, status)


job.at = {}


def test_a_job_counts_once_however_often_it_is_seen(db):
    t = Tracker(db)
    t.look([job(1, 1)])
    t.look([job(1, 4, copies=3)])
    t.look([job(1, 4, copies=3, status=STATUS_PRINTING)])
    t.look([])
    assert PC.queue(db, TODAY) == {"HP": 12}
    Tracker(db).look([job(1, 4, copies=3)])   # still in the queue after CopyDesk was opened again
    assert PC.queue(db, TODAY) == {"HP": 12}


def _run(db, seconds, *looks, copies=1):
    """Shows one job to the tracker, `seconds` apart, then lets it leave the queue. Returns the pages kept."""
    now = [0.0]
    t = Tracker(db, clock=lambda: now[0])
    _run.no += 1
    for left, printed, status in looks:
        t.look([job(_run.no, left, status=status, printed=printed, copies=copies)])
        now[0] += seconds
    t.look([])
    return db.val("SELECT pages FROM print_log WHERE job_no=?", (_run.no,), None)


_run.no = 100


def test_finished_and_cancelled_as_windows_reports_them(db):
    """Sequences logged on a real Windows print queue: pages left go down as pages printed go up."""
    P, D = 0x2000 | STATUS_PRINTING, STATUS_DELETING
    assert _run(db, 0.05, (1, 0, 0)) == 1                              # over before it was seen printing
    assert _run(db, 0.05, (1, 0, 0), (1, 0, D)) == 1                   # Windows clearing up a finished page
    assert _run(db, 0.05, (5, 0, 0), (5, 0, P), (2, 3, P)) == 5
    assert _run(db, 4, (82, 0, P), (149, 84, P), (0, 400, P)) == 400   # still spooling while it prints
    assert _run(db, 4, (4, 0, 0), (4, 0, 0)) == 0                      # cancelled while it waited
    assert _run(db, 4, (50, 0, P), (40, 10, P), (38, 12, P | D)) == 12  # cancelled halfway
    assert _run(db, 4, (3, 0, P | 0x2), (3, 0, P | 0x2)) == 0          # printer in error, then cancelled
    assert _run(db, 4, (3, 0, P), (3, 0, P)) == 3                      # driver that never counts up
    assert _run(db, 0.05, (2, 0, 0), (2, 0, P), (0, 6, P), copies=3) == 6
    assert _run(db, 0.05, (3, 0, P), (2, 1, P), (0, 3, P), (0, 5, P), copies=2) == 6
    assert _run(db, 4, (2, 0, P), (0, 2, P), copies=3) == 6            # the printer makes the copies itself
    assert _run(db, 0.05, (0, 0, 0)) == 1                              # driver that never reports pages


def test_copydesk_says_how_many_of_its_own_pages_need_a_bill(db):
    t = Tracker(db)
    t.look([job(21, 2, tag(1), copies=5), job(22, 1, tag(0))])
    t.look([])
    assert PC.queue(db, TODAY) == {"HP": 1}


def test_document_names_are_never_kept(db):
    Tracker(db).look([job(31, 1, "Ali Raza CNIC 41302-1234567-1.docx")])
    assert "41302" not in str([tuple(r) for r in db.q("SELECT * FROM print_log")])


def test_only_paper_printers():
    assert is_paper("HP LaserJet 1020", "HP LaserJet 1020", "USB001")
    assert not is_paper("Microsoft Print to PDF", "Microsoft Print To PDF", "PORTPROMPT:")
    assert not is_paper("Fax", "Microsoft Shared Fax Driver", "SHRFAX:")


def test_missed_pages_and_photocopier(db):
    assert PC.for_day(db) is None
    assert "printed" not in CL.day_payload(db, TODAY)["totals"]
    PC.mark_running(db)
    assert PC.for_day(db) == PC.Check(0, 0, 0)
    t = Tracker(db)
    t.look([job(41, 30)])
    t.look([])
    j = C.new_job(db, None)
    C.add_item(db, j, "bw_print", 12)
    C.add_item(db, j, "id_copy", 2)
    C.add_item(db, j, "passport_set", 1)
    C.add_item(db, j, "lamination", 9)
    C.add_item(db, j, "scan_pdf", 9)
    C.add_item(db, j, "bw_copy", 100)
    C.add_item(db, j, "colour_print", 7, source="copier")
    x = C.new_job(db, None)
    C.add_item(db, x, "bw_print", 500)
    C.cancel_job(db, x)
    assert PC.for_day(db) == PC.Check(30, 15, 107)
    assert PC.for_day(db).missed == 15 and PC.for_day(db).warn
    totals = CL.day_payload(db, TODAY)["totals"]
    assert (totals["printed"], totals["printed_billed"]) == (30, 15)
    assert "without a bill 15" in WA.day_report_text("S", TODAY, C.day_summary(db), 1, [], PC.for_day(db))
    # the copier's own counter brings the photocopies in
    db.exec("INSERT INTO printer_count(day,printer,start_count,end_count,updated_at) VALUES(?,?,?,?,?)", (TODAY, "Copier", 1000, 1110, ""))
    assert PC.for_day(db) == PC.Check(140, 122, 0)
    # a counter for a printer the PC also counts replaces the PC's number
    db.exec("INSERT INTO printer_count(day,printer,start_count,end_count,updated_at) VALUES(?,?,?,?,?)", (TODAY, "HP", 10, 45, ""))
    assert PC.for_day(db).printed == 145


def test_half_typed_counter_is_not_used(db):
    db.exec("INSERT INTO printer_count(day,printer,start_count,end_count,updated_at) VALUES(?,?,NULL,?,?)", (TODAY, "Copier", 99000, ""))
    db.exec("INSERT INTO printer_count(day,printer,start_count,end_count,updated_at) VALUES(?,?,?,NULL,?)", (TODAY, "HP", 5, ""))
    assert PC.for_day(db) is None


def test_two_sided_card_is_one_page_to_bill(monkeypatch):
    from app.devices import printers
    from app.ui import dialogs
    got = []
    monkeypatch.setattr(printers, "print_pdf", lambda *a, count=None, **k: got.append(count))
    monkeypatch.setattr(dialogs.T, "ask", lambda *a: True)
    dialogs.print_two_sided(None, "x", "p", False, "manual_flip", 3, [0, 1], 3)
    dialogs.print_two_sided(None, "x", "p", False, "auto_long", 3, [0, 1], 3)
    dialogs.print_two_sided(None, "x", "p", False, "manual_flip", 3, [0, 1])
    assert got == [3, 0, 3, None, None]


def test_a_job_over_before_it_was_looked_at_keeps_its_pages():
    sp = Spooler.__new__(Spooler)       # only the sums: the Windows calls are in test_page_meter_windows.py
    job_info = {"heard": 10.0, DEVMODE: 3, DOCUMENT: "x", SUBMITTED: "2026-12-29T04:24:44.120"}
    sp.listed = {}
    sp.heard = {("HP", 1): {**job_info, TOTAL: 2, PRINTED: 4},
                ("HP", 2): {**job_info, TOTAL: 0, PRINTED: 6},     # heard late: pages left are already 0
                ("HP", 3): {**job_info, TOTAL: 0}}
    got = sp._over(list(sp.heard), 10.1)
    assert [(j.job_no, _Seen(j, 0).to_bill(1, gone=True)) for j in got] == [(1, 6), (2, 6)]
    assert list(sp.heard) == [("HP", 3)]            # its count may still come
    sp.heard[("HP", 3)][PRINTED] = 5                # the last page was not reported
    assert [(j.job_no, _Seen(j, 0).to_bill(1, gone=True)) for j in sp._over(list(sp.heard), 10.2)] == [(3, 6)]
    sp.heard[("HP", 2)] = dict(job_info)            # a last word about a counted job is not a new job
    assert sp._over(list(sp.heard), 20.0) == [] and not sp.heard
