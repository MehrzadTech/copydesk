"""The real Windows print queue. Needs a test printer called "CopyDesk test" (see .github/workflows/desktop.yml)."""
import sys
import time
from datetime import date

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("win"), reason="Windows only")
PRINTER = "CopyDesk test"


def _wait(fn, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.2)
    return False


# quick jobs are a race, so once proves little; in the last two rounds every write to the database is slow
@pytest.mark.parametrize("again", range(8))
def test_prints_from_copydesk_and_other_programs_are_counted(again, db, tmp_path, monkeypatch):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QGuiApplication, QPainter, QPdfWriter
    from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])  # noqa: F841
    assert isinstance(QGuiApplication.instance(), QGuiApplication)
    if PRINTER not in QPrinterInfo.availablePrinterNames():
        pytest.skip("no test printer")
    from app.devices import printers
    from app.devices.page_meter import PageMeter, Spooler, Tracker
    from app.modules import print_check as PC
    assert PRINTER in [n for n, _ in Spooler().printers()]
    assert not any("PDF" in n for n, _ in Spooler().printers())
    pdf = tmp_path / "three.pdf"
    w = QPdfWriter(str(pdf))
    p = QPainter(w)
    for i in range(3):
        if i:
            w.newPage()
        p.drawText(QRectF(100, 100, 3000, 500), 0, f"page {i + 1}")
    p.end()
    looks, real = {}, Spooler.jobs

    def jobs(self):   # kept for the failure message
        got = real(self)
        for j in got:
            seen = looks.setdefault(j.job_no, [])
            if not seen or seen[-1] != (hex(j.status), j.left, j.printed, j.copies):
                seen.append((hex(j.status), j.left, j.printed, j.copies))
        return got
    heard, real_hear = [], Spooler._hear

    def hear(self, name, at):
        real_hear(self, name, at)
        with self.lock:
            heard.append({k[1]: dict(v) for k, v in self.heard.items()})
    if again >= 6:
        save = Tracker._save

        def slow(self, j, pages):
            if self.saved.get(j.key) != pages:
                time.sleep(0.7)
            save(self, j, pages)
        monkeypatch.setattr(Tracker, "_save", slow)
    monkeypatch.setattr(Spooler, "jobs", jobs)
    monkeypatch.setattr(Spooler, "_hear", hear)
    meter = PageMeter(db)
    assert meter.start()
    today = date.today().isoformat()
    try:
        assert _wait(lambda: PC.for_day(db) is not None)
        printers.print_pdf(pdf, PRINTER, False, "none", 2)          # CopyDesk's own print: 6 to bill
        printers.print_pdf(pdf, PRINTER, False, "none", 1, count=0)  # a ticket: none
        assert _wait(lambda: db.val("SELECT COUNT(*) FROM print_log", (), 0) >= 2)
        assert _wait(lambda: PC.queue(db, today).get(PRINTER) == 6), PC.queue(db, today)
        # another program: 4 pages, twelve single pages that each take a few hundredths of a second, then 2 pages x 3
        for n, copies in ((4, 1), *[(1, 1)] * 12, (2, 3)):
            pr = QPrinter(QPrinterInfo.printerInfo(PRINTER))
            pr.setDocName("Ali Raza.docx")
            pr.setCopyCount(copies)
            p = QPainter(pr)
            for i in range(n):
                if i:
                    pr.newPage()
                p.drawText(200, 200, "hello")
            p.end()
            time.sleep(0.25)
        _wait(lambda: PC.queue(db, today).get(PRINTER) == 28, 30)
        time.sleep(3)
        kept = {r[0]: r[1] for r in db.q("SELECT job_no, pages FROM print_log")}
        assert PC.queue(db, today) == {PRINTER: 28}, f"{kept}\nlooks {looks}\nheard {heard[-3:]}"
        assert "Ali" not in str([tuple(r) for r in db.q("SELECT * FROM print_log")])
    finally:
        meter.stop()
