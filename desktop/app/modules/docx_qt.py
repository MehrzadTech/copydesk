"""Word file <-> Qt text document, for CopyDesk's built-in editor.

Keeps what counter documents use: paragraphs, bold / italic / underline, font size, text colour,
alignment and simple tables. Pictures stay in Word: open the file in Word to change them.
"""
from __future__ import annotations

import html
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

_ALIGN = {WD_ALIGN_PARAGRAPH.CENTER: "center", WD_ALIGN_PARAGRAPH.RIGHT: "right", WD_ALIGN_PARAGRAPH.JUSTIFY: "justify"}


def _run_html(r) -> str:
    t = html.escape(r.text).replace("\n", "<br>")
    if not t:
        return ""
    style = []
    if r.font.size:
        style.append(f"font-size:{r.font.size.pt:g}pt")
    try:
        if r.font.color is not None and r.font.color.rgb is not None:
            style.append(f"color:#{r.font.color.rgb}")
    except (ValueError, AttributeError):
        pass
    if r.bold:
        t = f"<b>{t}</b>"
    if r.italic:
        t = f"<i>{t}</i>"
    if r.underline:
        t = f"<u>{t}</u>"
    return f'<span style="{";".join(style)}">{t}</span>' if style else t


def _para_html(p) -> str:
    a = _ALIGN.get(p.alignment, "left")
    inner = "".join(_run_html(r) for r in p.runs) or "&nbsp;"
    if p.style is not None and p.style.name.startswith("List"):
        inner = "• " + inner
    return f'<p align="{a}" style="margin-top:0;margin-bottom:4px">{inner}</p>'


def to_html(path: Path) -> str:
    doc = Document(str(path))
    body = doc.element.body
    parts = []
    paras = {p._p: p for p in doc.paragraphs}
    tables = {t._tbl: t for t in doc.tables}
    for el in body.iterchildren():
        if el in paras:
            parts.append(_para_html(paras[el]))
        elif el in tables:
            t = tables[el]
            rows = []
            for row in t.rows:
                cells = "".join("<td>" + "".join(_para_html(p) for p in c.paragraphs) + "</td>" for c in row.cells)
                rows.append(f"<tr>{cells}</tr>")
            parts.append('<table border="1" cellspacing="0" cellpadding="4" width="100%">' + "".join(rows) + "</table>")
    font = doc.styles["Normal"].font
    fam = font.name or "Calibri"
    size = font.size.pt if font.size else 11
    return f'<html><body style="font-family:\'{fam}\'; font-size:{size:g}pt">' + "".join(parts) + "</body></html>"


def _add_fragments(par, block) -> None:
    from PySide6.QtGui import QFont  # noqa: PLC0415
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        if frag.isValid():
            f = frag.charFormat()
            r = par.add_run(frag.text().replace("\u2028", "\n"))
            r.bold = f.fontWeight() >= QFont.Weight.Bold
            r.italic = f.fontItalic()
            r.underline = f.fontUnderline()
            if f.fontPointSize() > 0:
                r.font.size = Pt(f.fontPointSize())
            col = f.foreground().color()
            if f.foreground().style() != 0 and (col.red() or col.green() or col.blue()):
                r.font.color.rgb = RGBColor(col.red(), col.green(), col.blue())
        it += 1


def _align(par, block) -> None:
    from PySide6.QtCore import Qt  # noqa: PLC0415
    a = block.blockFormat().alignment()
    if a & Qt.AlignmentFlag.AlignHCenter:
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif a & Qt.AlignmentFlag.AlignRight:
        par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    elif a & Qt.AlignmentFlag.AlignJustify:
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def from_qt(qdoc, page_from: Path, out: Path) -> Path:
    """Writes the edited text to a Word file with the page size and margins of page_from."""
    from PySide6.QtGui import QTextTable  # noqa: PLC0415
    doc = Document(str(page_from))
    body = doc.element.body
    for el in list(body.iterchildren()):
        if el.tag.endswith("}sectPr"):
            continue
        body.remove(el)
    root = qdoc.rootFrame()
    it = root.begin()
    while not it.atEnd():
        frame = it.currentFrame()
        block = it.currentBlock()
        if frame is not None and isinstance(frame, QTextTable):
            t = frame
            table = doc.add_table(rows=t.rows(), cols=t.columns())
            table.style = doc.styles["Table Grid"] if "Table Grid" in [s.name for s in doc.styles] else None
            for r in range(t.rows()):
                for c in range(t.columns()):
                    cell = t.cellAt(r, c)
                    target = table.cell(r, c)
                    first = True
                    b = cell.firstCursorPosition().block()
                    end = cell.lastCursorPosition().block()
                    while b.isValid():
                        par = target.paragraphs[0] if first else target.add_paragraph()
                        first = False
                        _add_fragments(par, b)
                        _align(par, b)
                        if b == end:
                            break
                        b = b.next()
        elif block.isValid():
            par = doc.add_paragraph()
            _add_fragments(par, block)
            _align(par, block)
        it += 1
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
    return out
