"""0.6: paper rates, Main PC rule, counter phone payments, job folders, templates, languages."""
from pathlib import Path

from app.modules import rates as R
from app.modules import templates as TP
from app.modules.bills import counter as C
from app.storage import archive, shopfiles
from app.sync import commands as CM


def test_paper_rates_and_main_pc(db):
    assert R.code_for(db, "bw_copy", "premium") == "bw_copy.premium"
    assert R.code_for(db, "bw_copy", "glossy") == "bw_copy"          # no glossy rate for copies: normal rate
    assert [p["code"] for p in R.papers_for(db, "colour_print")] == ["", "premium", "glossy"]
    assert R.is_main_pc(db)
    db.set(R.K_PC_NO, 2)
    assert not R.is_main_pc(db) and "Main PC" in R.main_pc_note(db)


def test_counter_phone_collects_and_puts_on_udhaar(db):
    j = C.new_job(db, 1)
    C.add_item(db, j, "bw_copy", 10)
    no, day = C.job(db, j)["token_no"], C.job(db, j)["day"]
    ok, msg = CM.apply(db, {"kind": "collect", "day": day, "token_no": no, "method": "easypaisa", "amount": 100})
    assert ok and C.due(db, j) == 0
    j2 = C.new_job(db, 1)
    C.add_item(db, j2, "bw_copy", 5)
    ok, msg = CM.apply(db, {"kind": "collect", "day": day, "token_no": C.job(db, j2)["token_no"], "method": "udhaar", "amount": 50, "customer": "Rafiq"})
    assert ok and "Rafiq" in msg and C.due(db, j2) == 0
    assert not CM.apply(db, {"kind": "collect", "day": day, "token_no": 999, "method": "cash", "amount": 5})[0]


def test_job_folder_keep_and_delete(db, tmp_path):
    db.set(shopfiles.K_ROOT, str(tmp_path / "shop"))
    from app.storage import workspace as ws
    j = C.new_job(db, 1)
    C.add_item(db, j, "id_copy", 1)
    f = tmp_path / "id-front.jpg"
    f.write_bytes(b"jpeg")
    ws.register_file(db, j, f, "id_scan", 1)
    rows = archive.files(db, j)
    assert len(rows) == 1 and rows[0]["delete_after"] and "Jobs" in rows[0]["path"]
    from datetime import datetime, timedelta
    now = datetime.now()
    archive.keep(db, j, True)                                                 # Keep files never covers ID copies
    assert archive.purge_due(db, now + timedelta(hours=23)) == 0
    assert archive.purge_due(db, now + timedelta(hours=25)) == 1 and archive.files(db, j) == []
    j2 = C.new_job(db, 1)
    g = tmp_path / "letter.pdf"
    g.write_bytes(b"%PDF")
    ws.register_file(db, j2, g, "pdf", 1)
    assert archive.files(db, j2)[0]["delete_after"] is None                   # other files: kept until deleted
    assert archive.purge_due(db, now + timedelta(days=400)) == 0
    assert archive.delete_now(db, j2) == 1 and archive.files(db, j2) == []


def _registered(db, tmp_path, job, name, kind):
    from app.storage import workspace as ws
    f = tmp_path / name
    f.write_bytes(b"x")
    ws.register_file(db, job, f, kind, 1)
    return next(Path(r["path"]) for r in archive.files(db, job) if Path(r["path"]).stem.startswith(f.stem))


def test_id_copies_saved_before_the_token_line_and_from_id_batch(db, tmp_path):
    from datetime import datetime, timedelta
    db.set(shopfiles.K_ROOT, str(tmp_path / "shop"))
    later = datetime.now() + timedelta(hours=25)
    j = C.new_job(db, 1)
    scan = _registered(db, tmp_path, j, "scan-1.pdf", "pdf")                  # saved first, ID copy line added after
    C.add_item(db, j, "id_copy", 1)
    batch = _registered(db, tmp_path, C.new_job(db, 1), "customer 1.pdf", "id_scan")
    kept = C.new_job(db, 1)
    C.add_item(db, kept, "id_copy", 1)
    letter = _registered(db, tmp_path, kept, "letter.pdf", "pdf")
    card = _registered(db, tmp_path, kept, "id-copy-101010.pdf", "pdf")
    archive.keep(db, kept, True)
    archive.purge_due(db)
    assert scan.exists() and batch.exists() and card.exists()
    archive.purge_due(db, later)
    assert not scan.exists() and not batch.exists() and not card.exists()
    assert letter.exists()                                                    # kept by the shop, not from the ID copy screen


def test_older_id_copies_go_within_the_window_after_the_update(db, tmp_path):
    from datetime import datetime, timedelta
    db.set(shopfiles.K_ROOT, str(tmp_path / "shop"))
    now = datetime.now()
    j = C.new_job(db, 1)
    card = _registered(db, tmp_path, j, "id-front.jpg", "id_scan")
    photo = _registered(db, tmp_path, j, "photo.jpg", "photo")
    db.exec("UPDATE job SET keep=1 WHERE id=?", (j,))
    db.exec("UPDATE archive_file SET delete_after=NULL, created_at='2026-01-01 10:00:00'")   # as 0.6 left them
    assert archive.purge_due(db, now) == 0 and card.exists()                  # the shop is told first
    assert db.get(archive.K_ID_NOTICE) == 1
    archive.keep(db, j, True)
    assert archive.purge_due(db, now + timedelta(hours=23)) == 0
    assert archive.purge_due(db, now + timedelta(hours=25)) == 1
    assert not card.exists() and photo.exists()


def test_templates_fill_and_my_copy(db, tmp_path):
    db.set(shopfiles.K_ROOT, str(tmp_path / "shop"))
    items = TP.catalog(db)
    assert len(items) >= 59 and sum(1 for t in items if t.folder == "CVs") == 12
    aff = next(t for t in items if t.id == "aff-lost-document")
    assert "Document lost" in TP.fields(aff) and aff.layout == "stamp"
    out = TP.fill(aff, {"Full name": "Ali", "Document lost": "Matric certificate"}, tmp_path / "a.docx", TP.FillOptions(stamp_top_mm=110))
    from docx import Document
    text = "\n".join(p.text for p in Document(str(out)).paragraphs)
    assert "Ali" in text and "Matric certificate" in text and "{{" not in text and TP.EMPTY_LINE in text
    inv = next(t for t in items if t.id == "xl-invoice")
    TP.fill(inv, {"Organisation or shop name": "Ali Copy"}, tmp_path / "i.xlsx")
    mine = TP.make_mine(db, aff, "My affidavit")
    assert mine.path.exists() and any(t.source == "mine" for t in TP.catalog(db))
    TP.delete_mine(db, mine)
    assert not any(t.source == "mine" for t in TP.catalog(db))


def test_languages():
    from app import i18n
    i18n.set_language("ur")
    assert i18n.tr("🪪  ID copy") == "🪪  شناختی کارڈ کاپی" and i18n.is_rtl()
    i18n.set_language("sd")
    assert i18n.tr("Shop name") == "دڪان جو نالو"
    i18n.set_language("ru")
    assert i18n.tr("Pick a token first.") == "Pehle token chunein." and not i18n.is_rtl()
    assert i18n.tr("Something never translated") == "Something never translated"
    i18n.set_language("en")
