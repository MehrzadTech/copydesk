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

from . import page_meter


class PrintError(Exception):
    pass


def printer_names() -> list[str]:
    return [p.printerName() for p in QPrinterInfo.availablePrinters()]


def default_printer() -> str:
    return QPrinterInfo.defaultPrinter().printerName()


def can_duplex(name: str | None) -> bool:
    """Whether the printer turns the paper over by itself, as its driver reports."""
    info = QPrinterInfo.printerInfo(name) if name else QPrinterInfo.defaultPrinter()
    return not info.isNull() and any(m != QPrinter.DuplexMode.DuplexNone for m in info.supportedDuplexModes())


def _printer(name: str | None, colour: bool, duplex: str, copies: int, count: int | None = None) -> QPrinter:
    pr = QPrinter(QPrinterInfo.printerInfo(name) if name else QPrinterInfo.defaultPrinter(),
                  QPrinter.PrinterMode.HighResolution)
    if not pr.isValid():
        raise PrintError("No printer is set up on this PC. Add one in Windows settings, or save the PDF.")
    if count is not None:
        pr.setDocName(page_meter.tag(count))   # the page count check reads this back
    pr.setFullPage(True)  # no driver margins: we place everything ourselves
    pr.setColorMode(QPrinter.ColorMode.Color if colour else QPrinter.ColorMode.GrayScale)
    pr.setCopyCount(max(1, copies))
    pr.setCollateCopies(True)  # 1-2, 1-2: otherwise page 1 of the next copy lands on the back of page 1
    pr.setDuplex({"auto_long": QPrinter.DuplexMode.DuplexLongSide,
                  "auto_short": QPrinter.DuplexMode.DuplexShortSide}.get(duplex, QPrinter.DuplexMode.DuplexNone))
    return pr


def print_pdf(path: Path, printer: str | None = None, colour: bool = True, duplex: str = "none",
              copies: int = 1, pages: list[int] | None = None, dpi: int = 300, count: int | None = None) -> int:
    """Render each PDF page at `dpi` and paint it over the whole sheet at 100 %. Returns pages sent.
    count: how many of them need a bill, when that isn't all of them (see modules/print_check.py)."""
    from PySide6.QtPdf import QPdfDocument  # noqa: PLC0415
    doc = QPdfDocument()
    err = doc.load(str(path))
    if doc.status() != QPdfDocument.Status.Ready:
        raise PrintError(f"Cannot open the PDF ({err}).")
    n = doc.pageCount()
    idx = [i for i in (pages if pages is not None else range(n)) if 0 <= i < n]
    if not idx:
        return 0
    pr = _printer(printer, colour, duplex, copies, len(idx) * max(1, copies) if count is None else count)
    def set_sheet(pt):
        # Let the driver see landscape A4 rather than an unsupported wide custom paper.
        wide = pt.width() > pt.height()
        pr.setPageSize(QPageSize(pt.transposed() if wide else pt, QPageSize.Unit.Point, "Doc"))
        pr.setPageOrientation(QPageLayout.Orientation.Landscape if wide else QPageLayout.Orientation.Portrait)

    set_sheet(doc.pagePointSize(idx[0]))
    painter = QPainter()
    if not painter.begin(pr):
        raise PrintError("The printer did not start. Check it is on and not paused.")
    try:
        for k, i in enumerate(idx):
            pt = doc.pagePointSize(i)
            if k:
                # Setting the size again makes Windows drivers start a new sheet, which breaks double-sided.
                if pt != doc.pagePointSize(idx[k - 1]):
                    set_sheet(pt)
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


def _place_photo(painter: QPainter, page_w: float, page_h: float, res: float, img: QImage, fit_a4: bool = True) -> None:
    """A photo on its sheet: turned to fill the page, 5 mm margin, proportions kept."""
    m = 5 / 25.4 * res
    box = QRectF(m, m, page_w - 2 * m, page_h - 2 * m)
    if img.width() > img.height() and fit_a4:
        from PySide6.QtGui import QTransform  # noqa: PLC0415
        img = img.transformed(QTransform().rotate(90))
    s = min(box.width() / img.width(), box.height() / img.height())
    w, h = img.width() * s, img.height() * s
    painter.drawImage(QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h), img)


def _blank_page(w_mm: float, h_mm: float, dpi: float) -> QImage:
    from PySide6.QtCore import Qt  # noqa: PLC0415
    page = QImage(max(1, round(_mm(w_mm, dpi))), max(1, round(_mm(h_mm, dpi))), QImage.Format.Format_RGB32)
    page.fill(Qt.GlobalColor.white)
    return page


def photo_page(img: QImage, dpi: float = 100) -> QImage:
    """The A4 sheet print_image would print, as a picture for the screen."""
    page = _blank_page(210, 297, dpi)
    painter = QPainter(page)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    _place_photo(painter, page.width(), page.height(), dpi, img)
    painter.end()
    return page


def print_image(path: Path, printer: str | None = None, colour: bool = True, copies: int = 1,
                fit_a4: bool = True) -> int:
    """Phone photos and scans: fit inside A4 with a 5 mm margin, keeping proportions."""
    img = QImage(str(path))
    if img.isNull():
        raise PrintError(f"Cannot open {path.name}")
    pr = _printer(printer, colour, "none", copies, max(1, copies))
    pr.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    painter = QPainter()
    if not painter.begin(pr):
        raise PrintError("The printer did not start.")
    try:
        page = pr.paperRect(QPrinter.Unit.DevicePixel)
        _place_photo(painter, page.width(), page.height(), pr.resolution(), img, fit_a4)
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


# ---------------------------------------------------------------- document presets (Word, Excel, PDF, pictures)

OFFICE = {".doc", ".docx", ".rtf", ".odt", ".xls", ".xlsx", ".csv", ".ods", ".ppt", ".pptx"}
IMAGES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _office_script(src: str, dst: str, ext: str, quiet: bool) -> str:
    """PowerShell that saves an Office file as PDF. quiet is for previews, which open by themselves: macros
    are off, and a file with a password fails at once instead of waiting for someone to type it."""
    safe = "{0}.AutomationSecurity=3;" if quiet else ""
    if ext in (".xls", ".xlsx", ".csv", ".ods"):
        more = ",[Type]::Missing,'-'" if quiet else ""
        return (f"$x=New-Object -ComObject Excel.Application;$x.DisplayAlerts=$false;{safe.format('$x')}"
                f"$b=$x.Workbooks.Open('{src}',0,$true{more});$b.ExportAsFixedFormat(0,'{dst}');$b.Close($false);$x.Quit()")
    if ext in (".ppt", ".pptx"):
        return (f"$p=New-Object -ComObject PowerPoint.Application;{safe.format('$p')}"
                f"$d=$p.Presentations.Open('{src}',$true,$false,$false);$d.SaveAs('{dst}',32);$d.Close();$p.Quit()")
    alerts, more = ("$w.DisplayAlerts=0;", ",$false,'-'") if quiet else ("", "")
    return (f"$w=New-Object -ComObject Word.Application;$w.Visible=$false;{alerts}{safe.format('$w')}"
            f"$d=$w.Documents.Open('{src}',$false,$true{more});$d.ExportAsFixedFormat('{dst}',17);$d.Close($false);$w.Quit()")


def office_to_pdf(path: Path, out_dir: Path, quiet: bool = False) -> Path:
    """Word/Excel/PowerPoint to PDF, so a preset's page size and header can be applied.
    Uses Microsoft Office on Windows (through PowerShell), or LibreOffice when it is installed."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / (path.stem + ".pdf")
    out.unlink(missing_ok=True)
    ext = path.suffix.lower()
    flags = 0x08000000 if sys.platform.startswith("win") else 0
    if sys.platform.startswith("win"):
        src, dst = str(path).replace("'", "''"), str(out).replace("'", "''")
        ps = _office_script(src, dst, ext, quiet)
        try:
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           timeout=120, creationflags=flags)
        except (OSError, subprocess.SubprocessError):
            pass
        if out.exists():
            return out
    for soffice in ("soffice", "libreoffice", r"C:\Program Files\LibreOffice\program\soffice.exe"):
        try:
            subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(path)],
                           capture_output=True, timeout=120, creationflags=flags)
        except (OSError, subprocess.SubprocessError):
            continue
        if out.exists():
            return out
    raise PrintError(f"{path.name}: Microsoft Office or LibreOffice is needed to use a page size or header on this file.")


def _mm(mm: float, res: float) -> float:
    return mm / 25.4 * res


def paint_header(painter: QPainter, box: QRectF, header: dict, dpi: float) -> None:
    """Certificate header: optional left logo, centred title and subtitle, optional right logo, optional line."""
    from PySide6.QtCore import Qt  # noqa: PLC0415
    from PySide6.QtGui import QFont, QPen  # noqa: PLC0415
    pad = _mm(2, dpi)
    logo_w = box.height()
    for side, x in (("left_logo", box.left()), ("right_logo", box.right() - logo_w)):
        p = header.get(side)
        if p:
            img = QImage(p)
            if not img.isNull():
                s = min((logo_w - pad) / img.width(), (box.height() - pad) / img.height())
                w, h = img.width() * s, img.height() * s
                painter.drawImage(QRectF(x + (logo_w - w) / 2, box.top() + (box.height() - h) / 2, w, h), img)
    text_box = QRectF(box.left() + logo_w + pad, box.top(), box.width() - 2 * (logo_w + pad), box.height())
    title, sub = header.get("title", ""), header.get("subtitle", "")
    painter.setPen(QPen(Qt.GlobalColor.black))
    if title:
        f = QFont("Arial")
        f.setPixelSize(max(6, int(header.get("title_pt", 20) / 72 * dpi)))
        f.setBold(True)
        painter.setFont(f)
        tb = QRectF(text_box.left(), text_box.top(), text_box.width(), text_box.height() * (0.62 if sub else 1))
        painter.drawText(tb, int(Qt.AlignmentFlag.AlignHCenter | (Qt.AlignmentFlag.AlignBottom if sub else Qt.AlignmentFlag.AlignVCenter))
                         | int(Qt.TextFlag.TextWordWrap), title)
    if sub:
        f = QFont("Arial")
        f.setPixelSize(max(5, int(header.get("subtitle_pt", 11) / 72 * dpi)))
        painter.setFont(f)
        top = text_box.top() + (text_box.height() * 0.64 if title else 0)
        painter.drawText(QRectF(text_box.left(), top, text_box.width(), text_box.bottom() - top),
                         int(Qt.AlignmentFlag.AlignHCenter | (Qt.AlignmentFlag.AlignTop if title else Qt.AlignmentFlag.AlignVCenter))
                         | int(Qt.TextFlag.TextWordWrap), sub)
    if header.get("line", True):
        pen = QPen(Qt.GlobalColor.black)
        pen.setWidthF(max(1.0, _mm(0.4, dpi)))
        painter.setPen(pen)
        painter.drawLine(int(box.left()), int(box.bottom()), int(box.right()), int(box.bottom()))


def _source_pages(path: Path, dpi: int, tmp: Path):
    """Yields (QImage, width_pt, height_pt) for each page of a PDF, picture or Office file."""
    ext = path.suffix.lower()
    if ext in OFFICE:
        path = office_to_pdf(path, tmp)
        ext = ".pdf"
    if ext == ".pdf":
        from PySide6.QtPdf import QPdfDocument  # noqa: PLC0415
        doc = QPdfDocument()
        doc.load(str(path))
        if doc.status() != QPdfDocument.Status.Ready:
            raise PrintError(f"Cannot open {path.name}.")
        for i in range(doc.pageCount()):
            pt = doc.pagePointSize(i)
            yield doc.render(i, QSize(int(pt.width() / 72 * dpi), int(pt.height() / 72 * dpi))), pt.width(), pt.height()
        return
    if ext in IMAGES:
        img = QImage(str(path))
        if img.isNull():
            raise PrintError(f"Cannot open {path.name}.")
        yield img, img.width() * 72 / max(1, img.dotsPerMeterX() * 0.0254 or 150), \
            img.height() * 72 / max(1, img.dotsPerMeterY() * 0.0254 or 150)
        return
    raise PrintError(f"{path.name}: this file type can't be printed with a preset.")


def _place_with_preset(painter: QPainter, page: QRectF, res: float, preset: dict, header: dict | None, img: QImage,
                       wpt: float, hpt: float, k: int) -> None:
    """Paints page k of a file on its sheet with the preset's margins, fit, colour and header."""
    from ..modules import doc_presets as DP  # noqa: PLC0415
    m = _mm(preset["margin_mm"], res)
    use_header = bool(header) and preset.get("header", "none") != "none" and DP.has_header(header)
    if not preset["colour"]:
        img = img.convertToFormat(QImage.Format.Format_Grayscale8)
    area = QRectF(page.left() + m, page.top() + m, page.width() - 2 * m, page.height() - 2 * m)
    head_here = use_header and (preset["header"] == "all" or k == 0)
    if head_here:
        hb = QRectF(area.left(), area.top(), area.width(), _mm(header.get("height_mm", 28), res))
        if preset.get("header_mode") == "shrink":
            gap = _mm(3, res)
            area = QRectF(area.left(), hb.bottom() + gap, area.width(), area.height() - hb.height() - gap)
    if preset["fit"] == "actual":
        w, h = _mm(wpt / 72 * 25.4, res), _mm(hpt / 72 * 25.4, res)
        s = min(1.0, area.width() / w, area.height() / h)
    else:
        w, h = img.width(), img.height()
        s = min(area.width() / w, area.height() / h)
    dw, dh = w * s, h * s
    painter.drawImage(QRectF(area.left() + (area.width() - dw) / 2, area.top(), dw, dh), img)
    if head_here:
        if preset.get("header_mode") == "overlay":
            from PySide6.QtCore import Qt  # noqa: PLC0415
            painter.fillRect(hb, Qt.GlobalColor.white)
        paint_header(painter, hb, header, res)


def preset_page(img: QImage, wpt: float, hpt: float, k: int, preset: dict, header: dict | None, dpi: float = 100) -> QImage:
    """One sheet as the preset would print it, as a picture for the screen."""
    from ..modules import doc_presets as DP  # noqa: PLC0415
    page = _blank_page(*DP.page_mm(preset), dpi)
    painter = QPainter(page)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    _place_with_preset(painter, QRectF(page.rect()), dpi, preset, header, img, wpt, hpt, k)
    painter.end()
    return page


def paint_with_preset(device, path: Path, preset: dict, header: dict | None, tmp: Path, dpi: int = 200) -> int:
    """Paints the file onto a QPrinter or QPdfWriter with the preset's page, margins, fit and header."""
    from ..modules import doc_presets as DP  # noqa: PLC0415
    w_mm, h_mm = DP.page_mm(preset)
    device.setPageSize(QPageSize(QSizeF(w_mm, h_mm), QPageSize.Unit.Millimeter, preset["page"]))
    device.setPageOrientation(QPageLayout.Orientation.Portrait)  # size is already turned for landscape
    if hasattr(device, "setPageMargins"):
        from PySide6.QtCore import QMarginsF  # noqa: PLC0415
        device.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
    res = float(device.resolution())
    page = QRectF(0, 0, _mm(w_mm, res), _mm(h_mm, res))
    painter = QPainter()
    n = 0
    try:
        for k, (img, wpt, hpt) in enumerate(_source_pages(path, dpi, tmp)):
            if k == 0:
                if not painter.begin(device):
                    raise PrintError("The printer did not start. Check it is on and not paused.")
            else:
                device.newPage()
            _place_with_preset(painter, page, res, preset, header, img, wpt, hpt, k)
            n += 1
    finally:
        if painter.isActive():
            painter.end()
    return n


def print_with_preset(path: Path, preset: dict, header: dict | None, printer: str | None, tmp: Path,
                      colour: bool | None = None, copies: int | None = None) -> int:
    pr = _printer(printer, preset["colour"] if colour is None else colour, preset["duplex"],
                  preset["copies"] if copies is None else copies)
    if colour is not None:
        preset = {**preset, "colour": colour}
    return paint_with_preset(pr, path, preset, header, tmp, dpi=300)


def preview_pdf(path: Path, preset: dict, header: dict | None, out: Path, tmp: Path) -> int:
    """Saves what the preset would print as a PDF, to check before printing."""
    from PySide6.QtGui import QPdfWriter  # noqa: PLC0415
    w = QPdfWriter(str(out))
    w.setResolution(150)
    w.setCreator("CopyDesk")
    return paint_with_preset(w, path, preset, header, tmp, dpi=150)
