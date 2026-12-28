"""Word file <-> Qt text document, for CopyDesk's built-in editor.

Keeps what counter documents use: paragraphs, bold / italic / underline, font size, text colour,
alignment and simple tables. Pictures stay in Word: open the file in Word to change them.
"""
from __future__ import annotations

import base64
import html
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

_ALIGN = {WD_ALIGN_PARAGRAPH.CENTER: "center", WD_ALIGN_PARAGRAPH.RIGHT: "right", WD_ALIGN_PARAGRAPH.JUSTIFY: "justify"}


_EMPTY = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"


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


def _pictures_html(p) -> str:
    """The pictures of a paragraph, at their size on paper."""
    out = []
    for inline in p._p.iter(qn("wp:inline"), qn("wp:anchor")):
        ext, blip = inline.find(qn("wp:extent")), next(inline.iter(qn("a:blip")), None)
        rid = blip.get(qn("r:embed")) if blip is not None else None
        if ext is None or rid not in p.part.related_parts:
            continue
        part = p.part.related_parts[rid]
        w, h = (int(ext.get(k)) / 914400 * 96 for k in ("cx", "cy"))
        data = base64.b64encode(part.blob).decode()
        out.append(f'<img src="data:{part.content_type};base64,{data}" width="{w:.0f}" height="{h:.0f}">')
    return "".join(out)


def _para_html(p, view: bool = False) -> str:
    a = _ALIGN.get(p.alignment, "left")
    inner = "".join(_run_html(r) for r in p.runs)
    top = 0
    if view:
        inner = _pictures_html(p) + inner
        top = p.paragraph_format.space_before.pt if p.paragraph_format.space_before else 0
    inner = inner or "&nbsp;"
    if p.style is not None and p.style.name.startswith("List"):
        inner = "• " + inner
    gap = ""
    if top > 20:   # Qt drops a margin at the top of a page, so stamp paper space is drawn as an empty picture
        gap, top = f'<p style="margin:0"><img src="{_EMPTY}" width="1" height="{top * 96 / 72:.0f}"></p>', 0
    return f'{gap}<p align="{a}" style="margin-top:{top * 96 / 72:.0f}px;margin-bottom:4px">{inner}</p>'


def _has_lines(t) -> bool:
    if t.style is not None and "Grid" in (t.style.name or ""):
        return True
    return any(b.get(qn("w:val")) not in (None, "nil", "none") for tag in ("w:tblBorders", "w:tcBorders")
               for box in t._tbl.iter(qn(tag)) for b in box)


def to_html(path: Path, view: bool = False) -> str:
    """view: for the on-screen preview, with pictures, paragraph spacing and only the lines Word prints."""
    doc = Document(str(path))
    body = doc.element.body
    parts = []
    paras = {p._p: p for p in doc.paragraphs}
    tables = {t._tbl: t for t in doc.tables}
    for el in body.iterchildren():
        if el in paras:
            parts.append(_para_html(paras[el], view))
        elif el in tables:
            t = tables[el]
            rows = []
            for row in t.rows:
                cells = "".join("<td>" + "".join(_para_html(p, view) for p in c.paragraphs) + "</td>" for c in row.cells)
                rows.append(f"<tr>{cells}</tr>")
            line = 1 if not view or _has_lines(t) else 0
            parts.append(f'<table border="{line}" cellspacing="0" cellpadding="4" width="100%">' + "".join(rows) + "</table>")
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
