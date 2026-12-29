"""Time saved: real jobs, counted once, times minutes the owner can change; and what a trial shop reads."""
from datetime import date, timedelta

import pytest


def line(db, code, label, source, qty=1, day=None, job=None):
    from app.modules.bills import counter as C
    job = job or C.new_job(db, 1, day=day)
    C.add_item(db, job, code, qty, label, source=source)
    return job


def jobs(db, *a):
    from app.modules import savings as S
    return {x.key: x.jobs for x in S.report(db, *a).lines if x.jobs}


def test_counts_jobs_not_copies_and_leaves_out_counter_work(db):
    j = line(db, "id_copy", "ID copy (85.6 mm card)", "scanner", 5)
    line(db, "id_copy", "ID copy (85.6 mm card)", "more", 5, job=j)            # more copies of the same card
    line(db, "id_copy", "ID copy (85.6 mm card)", "scanner", 1, job=j)         # the next card on the same token
    line(db, "id_copy", None, "counter", 3)                                    # copied on the photocopier
    line(db, "id_copy", "ID card copy × 2 (Ali)", "batch", 2)
    line(db, "id_copy", "ID card copy × 2 (Omar)", "counter", 2)               # ID batch before this version
    line(db, "bw_copy", None, "copier", 500)
    line(db, "lamination", None, "counter", 4)
    assert jobs(db) == {"id_copy": 4}


def test_same_file_saved_twice_on_a_token_is_one_job(db):
    j = line(db, "form_typing", "Form: Leave application", "counter")
    line(db, "form_typing", "Form: Leave application", "counter", job=j)
    line(db, "form_typing", None, "counter")                 # typed by hand, billed on the Counter
    line(db, "form_typing", "Form: Leave application", "repeat")
    k = line(db, "scan_pdf", "Scan to PDF (3 pages)", "scanner", 3)
    line(db, "scan_pdf", "Scan to PDF (3 pages)", "scanner", 3, job=k)
    line(db, "passport_set.premium" if db.one("SELECT 1 FROM price_item WHERE service_code='passport_set.premium'")
         else "passport_set", "Photo sheet 8 × 35×45 mm", "webcam")
    assert jobs(db) == {"forms": 1, "scan_pdf": 1, "passport": 1}


def test_cancelled_tokens_dates_and_shop_work(db):
    from app.modules import savings as S
    from app.modules.bills import counter as C
    C.cancel_job(db, line(db, "bw_print", "Print: a.pdf", "inbox"))
    old = (date.today() - timedelta(days=40)).isoformat()
    line(db, "bw_print", "Print: b.pdf", "inbox", day=old)
    line(db, "bw_print", "Print: c.pdf", "inbox")
    C.close_day(db, 0, 1)
    db.audit("export", 1, "statement School")
    db.audit("export", 1, "statement School")
    assert jobs(db) == {"inbox": 2, "cash": 1, "statement": 1}
    today = date.today().isoformat()
    assert jobs(db, today, today) == {"inbox": 1, "cash": 1, "statement": 1}
    r = S.report(db)
    assert r.days == 2 and r.minutes == 2 * 1 + 10 + 9


def test_owner_minutes_are_used_and_never_go_below_zero(db):
    from app.modules import savings as S
    line(db, "bw_print", "Print: a.pdf", "inbox")
    S.set_minutes(db, {**S.minutes(db), "inbox": (6, 1.5)})
    assert db.get(S.K_MINUTES) == {"inbox": [6, 1.5]} and S.report(db).minutes == 4.5
    S.set_minutes(db, {**S.minutes(db), "inbox": (1, 5)})
    assert S.report(db).minutes == 0


@pytest.mark.parametrize("mins,text", [(0, "0 min"), (9.9, "9 min"), (59, "55 min"), (60, "1 h"), (100, "1 h 40 min"), (120, "2 h"), (564, "9 h 20 min")])
def test_time_is_rounded_down(mins, text):
    from app.modules import savings as S
    assert S.time_text(mins) == text


def test_periods():
    from app.ui.screens.savings import period
    assert period("last", date(2027, 1, 5)) == ("2026-12-01", "2026-12-31")
    assert period("month", date(2027, 1, 5)) == ("2027-01-01", "2027-01-05")
    assert period("week", date(2027, 1, 5)) == ("2026-12-30", "2027-01-05")


def trial(win, issuer, left, plan="trial"):
    lic = win.ctx.licence
    issued = date.today() - timedelta(days=14)
    lic.path.write_text(__import__("json").dumps(issuer.licence(
        lic.machine, plan=plan, issued=issued, until=date.today() + timedelta(days=left), grace=0)), encoding="utf-8")
    win.ctx.refresh_licence()
    return win


@pytest.mark.parametrize("left,words", [(10, None), (5, "ends in 5 days"), (1, "ends tomorrow"), (0, "ends today"), (-2, "has ended")])
def test_trial_shop_reads_what_it_saved_before_the_end(window, issuer, left, words):
    for i in range(5):
        line(window.ctx.db, "passport_set", f"Photo sheet {i}", "webcam")
    trial(window, issuer, left)
    text = window.banner_lbl.text()
    if words is None:
        assert not window.banner.isVisible()
        return
    assert window.banner.isVisible() and words in text and "about 35 min in 5 jobs" in text
    window.saved_btn.click()      # also after the trial has ended
    scr = window.screens["savings"]
    assert window._current() == "savings" and "35 min" in scr.big.text() and scr.buy.isVisible()


def test_no_boast_without_work_and_none_for_paid_plans(window, issuer):
    trial(window, issuer, 3)
    assert "ends in 3 days" in window.banner_lbl.text() and "saved" not in window.banner_lbl.text()
    trial(window, issuer, 3, plan="counter")
    assert "Licence expiring in 3" in window.banner_lbl.text() and not window.saved_btn.isVisible()


def test_minutes_dialog_saves_and_resets(window):
    from app.modules import savings as S
    from app.ui.screens.savings import MinutesDialog
    d = MinutesDialog(window.ctx, window)
    d.boxes["passport"][0].setValue(20)
    d._save()
    assert S.minutes(window.ctx.db)["passport"] == (20, 3)
    d = MinutesDialog(window.ctx, window)
    d._standard()
    d._save()
    assert window.ctx.db.get(S.K_MINUTES) == {}


def test_every_text_is_translated():
    import json
    from pathlib import Path
    from app.modules import savings as S
    for lang in ("ru", "ur", "sd"):
        t = json.loads((Path(S.__file__).parents[1] / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        assert not [k.name for k in S.KINDS if k.name not in t]
        for key, text in t.items():
            for part in ("{t}", "{n}", "{d}", "{h}", "{m}"):
                assert (part in key) == (part in text), key
