from io import BytesIO
from pathlib import Path

import numpy as np
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas
import pytest

from app.modules import pdf_tools as P
from app.modules.passport_photo import photo as photos


def document(tmp_path, name="sample", pages=5):
    path = tmp_path / (name + ".pdf")
    c = Canvas(str(path), pagesize=A4)
    for n in range(1, pages + 1):
        c.setFont("Helvetica", 28)
        c.drawString(70, 720, f"{name} {n}")
        c.showPage()
    c.save()
    return path


def test_merge_rotate_extract_and_split(tmp_path):
    first, second = document(tmp_path), document(tmp_path, "other", 1)
    original = first.read_bytes()
    data = P.assemble([P.Page(first, 2, 90), P.Page(second, 0), P.Page(first, 0)])
    folder = tmp_path / "out"
    P.split(data, folder)
    pages = [PdfReader(f).pages[0] for f in sorted(folder.glob("*.pdf"))]
    assert [p.extract_text().strip() for p in pages] == ["sample 3", "other 1", "sample 1"]
    assert [p.rotation for p in pages] == [90, 0, 0]
    assert first.read_bytes() == original


def test_booklet(tmp_path):
    assert list(P.booklet_order(5)) == [(None, 0), (1, None), (None, 2), (3, 4)]
    path = document(tmp_path)
    data, _ = P.build([P.Page(path, i, 90 if i == 2 else 0) for i in range(5)], "booklet")
    pages = PdfReader(BytesIO(data)).pages
    assert len(pages) == 4
    assert all((float(p.mediabox.width), float(p.mediabox.height)) == pytest.approx(landscape(A4)) for p in pages)
    assert [p.extract_text().split() for p in pages][-1] == ["sample", "4", "sample", "5"]


def test_compress_preserves_size(tmp_path, qapp):
    from PIL import Image
    path = tmp_path / "scan.pdf"
    Image.fromarray(np.random.default_rng(4).integers(0, 255, (800, 500, 3), dtype=np.uint8)).save(path)
    data = P.compress(path.read_bytes(), 95)
    assert len(data) <= 95 * 1024
    assert PdfReader(BytesIO(data)).pages[0].mediabox == PdfReader(path).pages[0].mediabox


def test_grid():
    for n, cols in [(4, 2), (6, 2), (12, 3)]:
        points = photos.sheet_positions(n, photos.PASSPORT, photos.PAPERS["A4"])
        assert len({x for x, _ in points}) == cols
    with pytest.raises(ValueError):
        photos.sheet_positions(4, photos.PASSPORT, columns=4)


def test_pdf_screen(window, tmp_path):
    window.go("pdf_tools")
    screen = window.screens["pdf_tools"]
    path = document(tmp_path)
    screen.add_files([path])
    screen.list.setCurrentRow(1)
    screen._rotate()
    screen._remove()
    assert screen.list.count() == 4
    window.ctx.set_job(0)
    assert screen.list.count() == 0


def test_crop_only(window):
    import cv2
    w = window.screens["passport"]
    w.dress.setCurrentIndex(2)
    w.border.setChecked(True)
    w.official.setChecked(True)
    w._captured(cv2.imread(str(Path(__file__).parent / "fixtures" / "face-nasa.jpg")), "photo", "file")
    assert not w.dress.isEnabled() and not w.light.isChecked()
    assert np.array_equal(w.photo, photos.crop_to_spec(w._work, w.info, w._spec))
    w.official.setChecked(False)
    assert w.dress.currentIndex() == 2 and w.border.isChecked()


def test_missing_and_signed_inputs(tmp_path):
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, DictionaryObject, ArrayObject, TextStringObject
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    field = DictionaryObject({
        NameObject("/FT"): NameObject("/Sig"),
        NameObject("/T"): TextStringObject("Signed"),
        NameObject("/V"): DictionaryObject({NameObject("/Type"): NameObject("/Sig")}),
    })
    writer.root_object[NameObject("/AcroForm")] = DictionaryObject({
        NameObject("/Fields"): ArrayObject([writer._add_object(field)])})
    path = tmp_path / "signed.pdf"
    writer.write(path)
    with pytest.raises(ValueError, match="signed"):
        P.pages(path)
    with pytest.raises(ValueError):
        P.assemble([])


def test_closed_post_not_redirected(monkeypatch):
    from types import SimpleNamespace
    from app.ui.screens.extra import JobsScreen
    from app.ui import theme
    said = []
    monkeypatch.setattr(theme, "info", lambda _, text: said.append(text))
    job = {"id": "old", "kind": "job", "last_date": "2001-01-01"}
    JobsScreen._checklist(SimpleNamespace(_job=lambda: job, go=lambda *a, **k: pytest.fail("wrong checklist")))
    assert "closed" in said[0]


def test_ocr_offline_on_worker(qapp):
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image, ImageDraw, ImageFont
    pytest.importorskip("winrt.windows.media.ocr")
    page = Image.new("RGB", (800, 400), "white")
    ImageDraw.Draw(page).text((25, 100), "COPYDESK TEST 2027", fill="black", font=ImageFont.truetype("arial.ttf", 54))
    out = BytesIO()
    page.save(out, "PDF")
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            data, count = pool.submit(P.searchable, out.getvalue()).result(timeout=35)
    except ValueError as exc:
        if "English OCR" in str(exc):
            pytest.skip(str(exc))
        raise
    assert count >= 2
    assert "COPYDESK" in PdfReader(BytesIO(data)).pages[0].extract_text().upper()


def test_booklet_to_inbox_and_bill(window, tmp_path, monkeypatch):
    from app.ui.screens import print_inbox as inbox
    from app.ui import theme
    from app.devices import printers
    window.go("pdf_tools")
    w = window.screens["pdf_tools"]
    w.mode.setCurrentIndex(w.mode.findData("booklet"))
    w.data, _ = P.build(P.pages(document(tmp_path, pages=8)), "booklet")
    w._output("print")
    screen = window.screens["print_inbox"]
    selected = list(screen._rows())
    assert len(selected) == 1 and selected[0][1] in screen.booklets and selected[0][2] == 4
    assert screen._current_preset() is None
    calls = []
    monkeypatch.setattr(inbox.PrintOptions, "exec", lambda self: True)
    monkeypatch.setattr(inbox.PrintOptions, "opts", property(lambda self: dict(
        printer="Test", copies=2, duplex="auto_long", colour=False, paper="")))
    monkeypatch.setattr(printers, "can_duplex", lambda name: False)
    monkeypatch.setattr(printers, "print_pdf", lambda p, pr, c, mode, copies, **kw: calls.append((mode, copies, kw["pages"])))
    prompts = []
    monkeypatch.setattr(theme, "ask", lambda _, msg: prompts.append(msg) or False)
    screen._go(True)
    assert "SHORT" in prompts[0] and calls == [("none", 2, [0])]
    assert not w.ctx.db.val("SELECT COUNT(*) FROM job_item")
    monkeypatch.setattr(printers, "can_duplex", lambda name: True)
    screen._go(True)
    assert calls[-1] == ("auto_short", 2, None)
    assert w.ctx.db.val("SELECT SUM(qty) FROM job_item") == 8
