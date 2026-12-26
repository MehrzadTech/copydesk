"""Document presets and the certificate header: saving, editing and what a preset prints."""
import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QPainter

from app.modules import doc_presets as DP


def _pdf(path, w_pt=595, h_pt=842):
    from PySide6.QtGui import QPageSize, QPdfWriter
    from PySide6.QtCore import QSizeF
    w = QPdfWriter(str(path))
    w.setPageSize(QPageSize(QSizeF(w_pt, h_pt), QPageSize.Unit.Point, "x"))
    p = QPainter(w)
    p.fillRect(0, 0, w.width(), w.height(), QColor("blue"))
    p.end()


def test_defaults_add_edit_delete(db):
    items = DP.presets(db)
    assert any(p["header"] == "first" for p in items)
    p = DP.save(db, {"name": "Matric certificate", "page": "Legal", "orientation": "landscape", "header": "all", "copies": 3})
    assert DP.get(db, p["id"])["page"] == "Legal"
    assert DP.page_mm(p) == (355.6, 215.9)
    with pytest.raises(DP.PresetError):
        DP.save(db, {"name": "matric certificate"})
    DP.save(db, {**p, "copies": 5})
    assert DP.get(db, p["id"])["copies"] == 5
    DP.delete(db, p["id"])
    assert DP.get(db, p["id"]) is None
    with pytest.raises(DP.PresetError):
        DP.save(db, {"name": ""})


def test_header_saved_once_with_logos(db, tmp_path):
    logo = tmp_path / "school.png"
    img = QImage(80, 80, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(logo))
    h = DP.save_header(db, {"title": "Govt High School", "subtitle": "Jacobabad", "left_logo": str(logo), "right_logo": ""})
    assert h["left_logo"].endswith("left_logo.png") and "branding" in h["left_logo"]
    logo.unlink()                       # the shop's copy stays after the original moves
    assert DP.header(db)["left_logo"] == h["left_logo"]
    assert DP.has_header(DP.header(db))
    DP.save_header(db, {**DP.header(db), "left_logo": ""})
    assert DP.header(db)["left_logo"] == ""


def test_preset_preview_has_page_size_and_header(db, tmp_path, qapp):
    from PySide6.QtPdf import QPdfDocument
    from app.devices import printers
    src = tmp_path / "cert.pdf"
    _pdf(src)
    logo = tmp_path / "l.png"
    img = QImage(60, 60, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(str(logo))
    DP.save_header(db, {"title": "HEADER", "left_logo": str(logo), "right_logo": str(logo)})
    preset = DP.save(db, {"name": "Cert legal landscape", "page": "Legal", "orientation": "landscape", "margin_mm": 8,
                          "fit": "fit", "colour": True, "header": "first", "header_mode": "shrink"})
    out = tmp_path / "out.pdf"
    n = printers.preview_pdf(src, preset, DP.header(db), out, tmp_path / "conv")
    assert n == 1
    doc = QPdfDocument()
    doc.load(str(out))
    pt = doc.pagePointSize(0)
    assert abs(pt.width() - 355.6 / 25.4 * 72) < 2 and abs(pt.height() - 215.9 / 25.4 * 72) < 2
    page = doc.render(0, QSize(int(pt.width()), int(pt.height())))
    top_left = page.pixelColor(int(14 / 25.4 * 72), int(14 / 25.4 * 72))   # inside the left logo
    assert top_left.red() > 200 and top_left.blue() < 80
    middle = page.pixelColor(page.width() // 2, page.height() * 2 // 3)    # the document under the header
    assert middle.blue() > 200 and middle.red() < 80
    # Without a header the document starts at the top margin.
    plain = DP.save(db, {**preset, "id": None, "name": "No header", "header": "none"})
    printers.preview_pdf(src, plain, DP.header(db), out, tmp_path / "conv")
    doc2 = QPdfDocument()
    doc2.load(str(out))
    p2 = doc2.render(0, QSize(int(pt.width()), int(pt.height())))
    assert p2.pixelColor(p2.width() // 2, int(12 / 25.4 * 72)).blue() > 200


def test_presets_dialogs_open(db, qapp):
    from types import SimpleNamespace
    from app.ui.presets import HeaderEditor, PresetEditor, PresetsDialog
    ctx = SimpleNamespace(db=db, staff_id=None)
    d = PresetsDialog(ctx)
    assert d.list.count() == len(DP.presets(db))
    e = PresetEditor(d, DP.presets(db)[0])
    assert e.value()["name"] == DP.presets(db)[0]["name"]
    h = HeaderEditor(ctx)
    h.title.setText("Test header")
    assert not h.preview.pixmap().isNull()
