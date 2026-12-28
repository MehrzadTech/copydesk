"""Every screen that handles a document or picture shows a preview of it."""
import time

import cv2
import numpy as np
import pytest


def _until(qapp, ok, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        qapp.processEvents()
        if ok():
            return True
        time.sleep(0.02)
    return False


def _pdf(path, pages=3, size=(595, 842)):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=size)
    for i in range(pages):
        c.setFillColorRGB(0.8, 0.1, 0.1)
        c.rect(60, 500, 300, 200, fill=1)
        c.drawString(72, 760, f"Page {i + 1}")
        c.showPage()
    c.save()
    return path


def _photo(path, w=800, h=500):
    img = np.full((h, w, 3), 90, np.uint8)
    img[:, : w // 2] = (30, 30, 200)
    cv2.imwrite(str(path), img)
    return path


@pytest.fixture
def no_office(monkeypatch):
    """This PC has neither Microsoft Office nor LibreOffice."""
    from app.devices import printers

    def fail(path, out_dir, quiet=False):
        raise printers.PrintError("no office")
    monkeypatch.setattr(printers, "office_to_pdf", fail)


@pytest.fixture
def preview(home, qapp):
    from app.ui.preview import DocPreview
    p = DocPreview()
    p.resize(320, 460)
    p.show()
    yield p
    p.hide()


def _grey(img):
    return all(img.pixelColor(x, y).saturation() == 0 for x in range(0, img.width(), 7) for y in range(0, img.height(), 7))


def test_pdf_pages_can_be_turned_and_the_file_is_free(preview, qapp, tmp_path):
    f = _pdf(tmp_path / "a.pdf")
    preview.show_file(f)
    assert _until(qapp, lambda: preview.src is not None)
    assert preview.src.count == 3 and preview.where.text() == "1 / 3" and not preview.b_prev.isEnabled()
    preview.go(2)
    assert preview.where.text() == "3 / 3" and not preview.b_next.isEnabled()
    f.unlink()   # on Windows this fails if the preview still holds the file
    preview.go(0)
    assert not preview.view._img.isNull()


def test_black_and_white_and_preset_show_as_they_print(preview, qapp, tmp_path):
    from app.modules import doc_presets as DP
    f = _pdf(tmp_path / "a.pdf", 1)
    preview.show_file(f)
    assert _until(qapp, lambda: preview.src is not None) and not _grey(preview.view._img)
    preview.show_file(f, colour=False)
    assert _until(qapp, lambda: _grey(preview.view._img))
    wide = DP.clean({"id": "x", "name": "x", "page": "A4", "orientation": "landscape", "colour": True})
    preview.show_file(f, wide, {}, True)
    assert _until(qapp, lambda: preview.view._img.width() > preview.view._img.height())


def test_photo_is_shown_on_its_sheet(preview, qapp, tmp_path):
    f = _photo(tmp_path / "p.jpg")
    preview.show_file(f)
    assert _until(qapp, lambda: preview.src is not None)
    assert preview.view._img.width() > preview.view._img.height()
    preview.show_file(f, on_paper=True)
    assert _until(qapp, lambda: preview.view._img is not None and preview.view._img.height() > preview.view._img.width())


def test_word_excel_and_text_show_without_office(preview, qapp, tmp_path, no_office):
    from docx import Document
    from openpyxl import Workbook
    d = Document()
    d.add_paragraph("Application for leave")
    d.save(str(tmp_path / "a.docx"))
    wb = Workbook()
    wb.active["A1"] = "Name"
    wb.active["B2"] = 12
    wb.save(str(tmp_path / "a.xlsx"))
    (tmp_path / "a.txt").write_text("سلام\nhello", encoding="utf-8")
    for name in ("a.docx", "a.xlsx", "a.txt"):
        preview.clear()
        preview.show_file(tmp_path / name)
        assert _until(qapp, lambda: preview.src is not None), name
        assert preview.src.count == 1
    preview.show_file(tmp_path / "a.docx")
    assert _until(qapp, lambda: "a little differently" in preview.note.text())


def test_problem_files_say_why(preview, qapp, tmp_path, no_office):
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(str(_pdf(tmp_path / "a.pdf", 1))))
    w.encrypt("secret")
    w.write(str(tmp_path / "locked.pdf"))
    (tmp_path / "bad.pdf").write_bytes(b"not a pdf")
    (tmp_path / "bad.jpg").write_bytes(b"not a picture")
    (tmp_path / "old.doc").write_bytes(b"old word")
    for name, words in (("locked.pdf", "password"), ("bad.pdf", "could not be read"), ("bad.jpg", "could not be read"),
                        ("old.doc", "is needed"), ("gone.pdf", "no longer there")):
        preview.show_file(tmp_path / name)
        assert _until(qapp, lambda: words in preview.view.text), (name, preview.view.text)
        assert preview.src is None and not preview.b_big.isEnabled()


def test_the_last_file_asked_for_wins(preview, qapp, tmp_path):
    for n in (1, 2, 3, 4):
        _pdf(tmp_path / f"{n}.pdf", n)
    for n in (1, 2, 3, 4):
        preview.show_file(tmp_path / f"{n}.pdf")
    assert _until(qapp, lambda: preview.src is not None)
    for _ in range(20):
        qapp.processEvents()
        time.sleep(0.01)
    assert preview.src.count == 4


def test_previews_open_office_files_safely():
    from app.devices import printers
    for ext in (".docx", ".xlsx", ".pptx"):
        assert "AutomationSecurity=3" in printers._office_script("a", "b", ext, True)
        assert "AutomationSecurity" not in printers._office_script("a", "b", ext, False)
    assert "Open('a',$false,$true)" in printers._office_script("a", "b", ".docx", False)
    assert "Open('a',0,$true)" in printers._office_script("a", "b", ".xlsx", False)


# ---------------------------------------------------------------- the screens

def test_print_inbox_shows_the_selected_file(window, qapp, tmp_path):
    scr = window.screens["print_inbox"]
    scr.usb.setChecked(False)
    a, b = _pdf(tmp_path / "a.pdf", 2), _photo(tmp_path / "b.jpg")
    scr.opened = {str(a): 1.0, str(b): 2.0}      # oldest first
    window.go("print_inbox")
    assert _until(qapp, lambda: scr.preview.src is not None and scr.preview.src.count == 2)
    assert _grey(scr.preview.view._img)          # black and white until Colour is ticked
    scr.table.cellWidget(0, 5).setChecked(True)
    assert _until(qapp, lambda: not _grey(scr.preview.view._img))
    scr.table.setCurrentCell(1, 2)
    assert _until(qapp, lambda: scr.preview.src is not None and scr.preview.src.count == 1)
    scr.files = []
    scr.rescan()
    assert scr._current_path() == str(b)         # a rescan keeps the file on show


def test_portal_shows_the_finished_file_and_never_the_last_customers(window, qapp):
    scr = window.screens["portal"]
    window.go("portal")
    scr._captured(np.full((900, 700, 3), 120, np.uint8), "item", "file")
    assert _until(qapp, lambda: scr.preview.src is not None)
    window._new_token()
    assert scr.preview.src is None and not scr.files
    assert scr.table.item(0, 3).text() == "Waiting"


def test_scan_shows_the_page_and_follows_the_list(window, qapp):
    scr = window.screens["scan_pdf"]
    window.go("scan_pdf")
    for v in (60, 200):
        scr._add(np.full((700, 500, 3), v, np.uint8), "page", "file")
    assert scr.preview.src.count == 2 and scr.preview.index == 1
    scr.preview.go(0)
    assert scr.list.currentRow() == 0
    scr._remove()
    assert scr.preview.src.count == 1
    scr._clear()
    assert scr.preview.src is None


def test_id_batch_shows_every_sheet_of_the_customer(window, qapp):
    from app.modules.cnic_copy.batch import BatchCustomer
    scr = window.screens["id_batch"]
    window.go("id_batch")
    card = np.full((540, 856, 3), 150, np.uint8)
    one, two = BatchCustomer("b", 1, front_img=card), BatchCustomer("b", 2, copies=12, front_img=card, back_img=card)
    scr.batch.customers = {("b", 1): one, ("b", 2): two}
    scr._fill()
    assert scr.shown is one and scr.preview.src.count == 1
    scr.table.selectRow(1)
    assert scr.shown is two and scr.preview.src.count == 3   # five a sheet, front and back side by side
    assert scr.copies.value() == 12
    scr.copies.setValue(4)
    assert scr.shown is two and scr.preview.src.count == 1


def test_template_and_urdu_previews_follow_the_typing_without_billing(window, qapp):
    from app import config
    scr = window.screens["templates"]
    window.go("templates")
    top = scr.tree.topLevelItem(0)
    scr.tree.setCurrentItem(top.child(0))
    assert _until(qapp, lambda: scr.preview.src is not None)
    before = scr.preview.src
    next(iter(scr.boxes.values())).setText("Rashid Ali Khan")
    assert _until(qapp, lambda: scr.preview.src is not before)
    pad = window.screens["urdu"]
    window.go("urdu")
    pad.edit.setPlainText("سلام دنیا")
    assert _until(qapp, lambda: pad.preview.src is not None)
    assert not window.ctx.job_id                 # looking opens no token
    assert not list((config.workspace_dir() / "_convert").iterdir())


def test_every_template_has_a_preview(home, db, tmp_path):
    from app.modules import templates as TP
    from app.ui.preview import quick_office
    bad = []
    for t in TP.catalog(db):
        out = tmp_path / f"x.{t.kind}"
        TP.fill(t, {}, out)
        if quick_office(out) is None:
            bad.append(t.title)
    assert not bad


def test_job_files_show_on_counter_and_customers(window, qapp):
    from app.modules.bills import counter as C
    ctx = window.ctx
    window.go("counter")
    scr = window.screens["counter"]
    assert not scr.fcard.isVisible()
    cid = ctx.db.exec("INSERT INTO customer(display_name, phone, created_at) VALUES('School','','2026-01-01')")
    out = _pdf(ctx.token_folder() / "scan.pdf", 2)
    ctx.register(out, "pdf")
    C.set_customer(ctx.db, ctx.job_id, cid)
    ctx.jobs_updated.emit()
    assert _until(qapp, lambda: scr.fcard.isVisible() and scr.preview.src is not None)
    window.go("customers_book")
    book = window.screens["customers_book"]
    book.cust.selectRow(0)
    book.jobs.selectRow(0)
    assert _until(qapp, lambda: book.preview.src is not None and book.preview.src.count == 2)
    window._new_token()
    assert scr.preview.src is None               # the last customer's files are not on show


def test_job_form_downloads_and_shows(window, qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QListWidgetItem
    from PySide6.QtCore import Qt
    from app.sync import content as CT
    here = tmp_path / "form.pdf"
    monkeypatch.setattr(CT, "local_file", lambda f: here)
    monkeypatch.setattr(CT, "download", lambda client, f: _pdf(here, 1))
    scr = window.screens["jobs"]
    window.go("jobs")
    it = QListWidgetItem("Form")
    it.setData(Qt.ItemDataRole.UserRole, {"name": "form.pdf", "size": 5000})
    scr.files.addItem(it)
    scr.files.setCurrentRow(0)
    assert _until(qapp, lambda: scr.preview.src is not None)
    assert "on this PC" in it.text()


def test_the_large_view_zooms_and_closes_when_the_app_is_locked(window, qapp):
    from app.ui.preview import BigPreview
    scr = window.screens["scan_pdf"]
    window.go("scan_pdf")
    scr._add(np.full((700, 500, 3), 90, np.uint8), "page", "file")
    scr.preview.bigger()
    big = window.findChildren(BigPreview)[0]
    qapp.processEvents()
    before = big.view.width()
    big._zoom(2.0)
    qapp.processEvents()
    assert big.isVisible() and big.view.width() > before
    window.lock()
    assert not big.isVisible()
