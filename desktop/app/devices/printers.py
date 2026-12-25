"""Printing at exact size (100 %, no fit-to-page) with duplex profiles. Uses Qt, so it works
with any Windows printer driver; on other systems it prints to whatever CUPS offers."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, QSizeF
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo


class PrintError(Exception):
    pass


def printer_names() -> list[str]:
    return [p.printerName() for p in QPrinterInfo.availablePrinters()]


def default_printer() -> str:
    return QPrinterInfo.defaultPrinter().printerName()


def _printer(name: str | None, colour: bool, duplex: str, copies: int) -> QPrinter:
    pr = QPrinter(QPrinterInfo.printerInfo(name) if name else QPrinterInfo.defaultPrinter(),
                  QPrinter.PrinterMode.HighResolution)
    if not pr.isValid():
        raise PrintError("No printer is set up on this PC. Add one in Windows settings, or save the PDF.")
    pr.setFullPage(True)  # no driver margins: we place everything ourselves
    pr.setColorMode(QPrinter.ColorMode.Color if colour else QPrinter.ColorMode.GrayScale)
    pr.setCopyCount(max(1, copies))
    pr.setDuplex({"auto_long": QPrinter.DuplexMode.DuplexLongSide,
                  "auto_short": QPrinter.DuplexMode.DuplexShortSide}.get(duplex, QPrinter.DuplexMode.DuplexNone))
    return pr


def print_pdf(path: Path, printer: str | None = None, colour: bool = True, duplex: str = "none",
              copies: int = 1, pages: list[int] | None = None, dpi: int = 300) -> int:
    """Render each PDF page at `dpi` and paint it over the whole sheet at 100 %. Returns pages sent."""
    from PySide6.QtPdf import QPdfDocument  # noqa: PLC0415
    doc = QPdfDocument()
    err = doc.load(str(path))
    if doc.status() != QPdfDocument.Status.Ready:
        raise PrintError(f"Cannot open the PDF ({err}).")
    n = doc.pageCount()
    idx = [i for i in (pages if pages is not None else range(n)) if 0 <= i < n]
    if not idx:
        return 0
    pr = _printer(printer, colour, duplex, copies)
    first = doc.pagePointSize(idx[0])
    pr.setPageSize(QPageSize(QSizeF(first.width(), first.height()), QPageSize.Unit.Point, "Doc"))
    pr.setPageOrientation(QPageLayout.Orientation.Portrait)
    painter = QPainter()
    if not painter.begin(pr):
        raise PrintError("The printer did not start. Check it is on and not paused.")
    try:
        for k, i in enumerate(idx):
            pt = doc.pagePointSize(i)
            if k:
                pr.setPageSize(QPageSize(QSizeF(pt.width(), pt.height()), QPageSize.Unit.Point, "Doc"))
                pr.newPage()
            img = doc.render(i, QSize(int(pt.width() / 72 * dpi), int(pt.height() / 72 * dpi)))
            if not colour:
                img = img.convertToFormat(QImage.Format.Format_Grayscale8)
            # Paper rect in device pixels = exact physical size at 100 %.
            target = pr.paperRect(QPrinter.Unit.DevicePixel)
            painter.drawImage(QRectF(0, 0, target.width(), target.height()), img)
    finally:
        painter.end()
    return len(idx)


def print_image(path: Path, printer: str | None = None, colour: bool = True, copies: int = 1,
                fit_a4: bool = True) -> int:
    """Phone photos and scans: fit inside A4 with a 5 mm margin, keeping proportions."""
    img = QImage(str(path))
    if img.isNull():
        raise PrintError(f"Cannot open {path.name}")
    pr = _printer(printer, colour, "none", copies)
    pr.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    painter = QPainter()
    if not painter.begin(pr):
        raise PrintError("The printer did not start.")
    try:
        page = pr.paperRect(QPrinter.Unit.DevicePixel)
        res = pr.resolution()
        m = 5 / 25.4 * res
        box = QRectF(m, m, page.width() - 2 * m, page.height() - 2 * m)
        if img.width() > img.height() and fit_a4:
            from PySide6.QtGui import QTransform  # noqa: PLC0415
            img = img.transformed(QTransform().rotate(90))
        s = min(box.width() / img.width(), box.height() / img.height())
        w, h = img.width() * s, img.height() * s
        painter.drawImage(QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h), img)
    finally:
        painter.end()
    return 1


def print_with_windows(path: Path) -> None:
    """Office files: hand over to the program Windows uses to print them (Word, Excel...)."""
    if sys.platform.startswith("win"):
        os.startfile(str(path), "print")  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["lp", str(path)], check=False)
    else:
        subprocess.run(["lp", str(path)], check=False)


def print_any(path: Path, printer: str | None = None, colour: bool = True, copies: int = 1) -> int:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return print_pdf(path, printer, colour, "none", copies)
    if ext in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
        return print_image(path, printer, colour, copies)
    print_with_windows(path)
    return 1
