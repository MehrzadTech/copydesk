"""Double-sided printing: page order, turning the paper by hand, printers without duplex."""
import cv2
import pytest

from app.modules.cnic_copy import layout as L
from card_photos import made_up_card


@pytest.fixture
def sheet(tmp_path):
    card = made_up_card()
    return L.render_pdf(L.duplex_layout(8, (85.6, 54)), card, cv2.rotate(card, cv2.ROTATE_180), tmp_path / "s.pdf")


def test_by_hand_waits_between_the_sides(sheet, qapp, monkeypatch):
    from app.devices import printers
    from app.ui import dialogs, theme as T
    log = []
    monkeypatch.setattr(printers, "print_pdf", lambda p, pr, col, mode, n, pages=None: log.append((mode, n, pages)))
    monkeypatch.setattr(T, "ask", lambda *a, **k: log.append("ask") or True)
    assert dialogs.print_two_sided(None, sheet, "P", True, "manual_flip", 2)
    assert log == [("none", 2, [0]), "ask", ("none", 2, [1])]
    log.clear()
    monkeypatch.setattr(T, "ask", lambda *a, **k: False)
    assert not dialogs.print_two_sided(None, sheet, "P", True, "manual_flip")
    assert log == [("none", 1, [0])]
    log.clear()
    assert dialogs.print_two_sided(None, sheet, "P", True, "auto_long", 3) and log == [("auto_long", 3, None)]


def test_printer_without_duplex_is_done_by_hand(db, qapp, monkeypatch):
    from types import SimpleNamespace

    from app.devices import printers
    from app.ui.dialogs import PrintOptions
    monkeypatch.setattr(printers, "printer_names", lambda: ["Simple", "Copier"])
    monkeypatch.setattr(printers, "default_printer", lambda: "Simple")
    monkeypatch.setattr(printers, "can_duplex", lambda n: n == "Copier")
    d = PrintOptions(SimpleNamespace(db=db), duplex=True, service="id_copy")
    assert d.opts["duplex"] == "manual_flip" and d.duplex_note.text()
    d.printer.setCurrentText("Copier")
    assert d.opts["duplex"] == "auto_long" and not d.duplex_note.text()
    db.save_printer_profile("Copier", "auto_short", 1.0, 0.0)
    d.printer.setCurrentText("Simple")
    d.printer.setCurrentText("Copier")
    assert d.opts["duplex"] == "auto_short" and d.opts["offset_x"] == 1.0


def test_duplex_job_keeps_the_page_size_between_pages(sheet, tmp_path, qapp, monkeypatch):
    from pypdf import PdfReader
    from PySide6.QtPrintSupport import QPrinter

    from app.devices import printers
    out, sizes = tmp_path / "out.pdf", []

    class Rec(QPrinter):
        def setPageSize(self, s):
            sizes.append(s)
            return super().setPageSize(s)

    def fake(name, colour, duplex, copies):
        pr = Rec()
        pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        pr.setOutputFileName(str(out))
        pr.setFullPage(True)
        return pr
    monkeypatch.setattr(printers, "_printer", fake)
    assert printers.print_pdf(sheet, "x", True, "auto_long") == 2
    assert len(PdfReader(str(out)).pages) == 2 and len(sizes) == 1
