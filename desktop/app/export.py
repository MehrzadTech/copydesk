"""Save tables and pages as PDF, Word (DOCX) or Excel (XLSX), chosen by the file name's extension."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

FILTERS = "Excel workbook (*.xlsx);;PDF (*.pdf);;Word document (*.docx)"


def _cell(v):
    if v is None:
        return ""
    return v


def save_table(path: str | Path, title: str, headers: list[str], rows: list[list], subtitle: str = "") -> Path:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".xlsx":
        from openpyxl import Workbook  # noqa: PLC0415
        from openpyxl.styles import Font  # noqa: PLC0415
        wb = Workbook()
        ws = wb.active
        ws.title = (title or "Sheet")[:31].replace("/", "-")
        ws.append([title])
        ws["A1"].font = Font(bold=True, size=14)
        if subtitle:
            ws.append([subtitle])
        ws.append([])
        ws.append(headers)
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append([_cell(v) for v in r])
        for i, h in enumerate(headers, start=1):
            width = max([len(str(h))] + [len(str(_cell(r[i - 1]))) for r in rows[:500] if len(r) >= i]) + 2
            ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = min(60, width)
        wb.save(path)
        return path
    if ext == ".docx":
        from docx import Document  # noqa: PLC0415
        doc = Document()
        doc.add_heading(title, level=1)
        if subtitle:
            doc.add_paragraph(subtitle)
        t = doc.add_table(rows=1, cols=len(headers))
        t.style = "Table Grid"
        for i, h in enumerate(headers):
            t.rows[0].cells[i].text = str(h)
            for p in t.rows[0].cells[i].paragraphs:
                for run in p.runs:
                    run.bold = True
        for r in rows:
            cells = t.add_row().cells
            for i, v in enumerate(r[: len(headers)]):
                cells[i].text = str(_cell(v))
        doc.add_paragraph(f"Made with CopyDesk on {datetime.now():%d %b %Y %H:%M}")
        doc.save(path)
        return path
    if ext == ".pdf":
        from reportlab.lib import colors  # noqa: PLC0415
        from reportlab.lib.pagesizes import A4, landscape  # noqa: PLC0415
        from reportlab.lib.styles import getSampleStyleSheet  # noqa: PLC0415
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle  # noqa: PLC0415
        st = getSampleStyleSheet()
        size = landscape(A4) if len(headers) > 6 else A4
        doc = SimpleDocTemplate(str(path), pagesize=size, leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28, title=title)
        cell = st["BodyText"].clone("c", fontSize=8.5, leading=10.5)
        data = [[Paragraph(f"<b>{h}</b>", cell) for h in headers]]
        for r in rows:
            data.append([Paragraph(str(_cell(v)).replace("&", "&amp;").replace("<", "&lt;"), cell) for v in r[: len(headers)]])
        t = Table(data, repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eefc")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        parts = [Paragraph(title, st["Title"])]
        if subtitle:
            parts.append(Paragraph(subtitle, st["Normal"]))
        parts += [Spacer(1, 8), t, Spacer(1, 8), Paragraph(f"Made with CopyDesk on {datetime.now():%d %b %Y %H:%M}", st["Italic"])]
        doc.build(parts)
        return path
    raise ValueError("Save as .xlsx, .pdf or .docx")


def pdf_to_docx(pdf: str | Path, out: str | Path, dpi: int = 200) -> Path:
    """Word copy of a PDF made by CopyDesk (each page as a true-size picture), for shops that edit in Word."""
    import tempfile  # noqa: PLC0415

    from docx import Document  # noqa: PLC0415
    from docx.shared import Mm  # noqa: PLC0415
    from PySide6.QtCore import QSizeF  # noqa: PLC0415
    from PySide6.QtPdf import QPdfDocument  # noqa: PLC0415
    from PySide6.QtCore import QSize  # noqa: PLC0415

    qd = QPdfDocument()
    qd.load(str(pdf))
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Mm(0)
    tmpdir = Path(tempfile.mkdtemp(prefix="cd-docx-"))
    for i in range(qd.pageCount()):
        pts: QSizeF = qd.pagePointSize(i)
        w_mm, h_mm = pts.width() / 72 * 25.4, pts.height() / 72 * 25.4
        if i == 0:
            sec.page_width, sec.page_height = Mm(w_mm), Mm(h_mm)
        img = qd.render(i, QSize(int(w_mm / 25.4 * dpi), int(h_mm / 25.4 * dpi)))
        f = tmpdir / f"p{i}.png"
        img.save(str(f))
        doc.add_picture(str(f), width=Mm(w_mm - 0.5))
    doc.save(str(out))
    return Path(out)


def ask_and_save_table(parent, title: str, headers: list[str], rows: list[list], subtitle: str = "", default_name: str = "") -> Path | None:
    """File dialog (Excel, PDF or Word), then save. Returns the path or None if cancelled."""
    from PySide6.QtWidgets import QFileDialog  # noqa: PLC0415
    name = default_name or (title.replace("/", "-") + ".xlsx")
    path, chosen = QFileDialog.getSaveFileName(parent, "Save as", str(Path.home() / "Documents" / name), FILTERS)
    if not path:
        return None
    if not Path(path).suffix:
        path += ".pdf" if "PDF" in chosen else ".docx" if "Word" in chosen else ".xlsx"
    return save_table(path, title, headers, rows, subtitle)
