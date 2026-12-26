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
    archive.keep(db, j, True)
    assert archive.files(db, j)[0]["delete_after"] is None
    from datetime import date, timedelta
    assert archive.purge_due(db, date.today() + timedelta(days=400)) == 0      # kept
    archive.keep(db, j, False)
    assert archive.purge_due(db, date.today() + timedelta(days=31)) == 1      # ID copy after 30 days
    j2 = C.new_job(db, 1)
    g = tmp_path / "letter.pdf"
    g.write_bytes(b"%PDF")
    ws.register_file(db, j2, g, "pdf", 1)
    assert archive.files(db, j2)[0]["delete_after"] is None                   # other files: kept until deleted
    assert archive.delete_now(db, j2) == 1 and archive.files(db, j2) == []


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
