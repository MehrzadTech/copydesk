"""PDF output for forms through Qt's text engine (HarfBuzz), which shapes Urdu Nastaliq and
Sindhi correctly and lays out right-to-left. Needs a QGuiApplication (the app has one; tests
use the offscreen platform)."""
from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QFont, QFontDatabase, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument, QTextOption

from .forms import FONT_PREF, PAPER_MM, Template, blocks


def pick_font(lang: str) -> str:
    fams = set(QFontDatabase.families())
    for f in FONT_PREF[lang]:
        if f in fams:
            return f
    return QFont().defaultFamily()


def to_html(t: Template, text: str, shop_header: str = "") -> str:
    fam = pick_font(t.language)
    size = 13 if t.language == "ur" else 12 if t.language == "sd" else 11.5
    lh = 150 if t.language == "ur" else 125
    d = "rtl" if t.rtl else "ltr"
    align = "right" if t.rtl else "left"
    parts = [f'<html><body dir="{d}" style="font-family:\'{fam}\'; font-size:{size}pt;">']
    if shop_header:
        parts.append(f'<p align="center" style="font-size:9pt; color:#555;">{html.escape(shop_header)}</p>')
    for kind, txt in blocks(text):
        body = "<br/>".join(html.escape(x) for x in txt.split("\n"))
        if kind == "h":
            parts.append(f'<p align="center" style="font-weight:bold; font-size:{size + 2}pt; '
                         f'margin-top:10px; margin-bottom:10px;">{body}</p>')
        else:
            parts.append(f'<p dir="{d}" align="{align}" style="line-height:{lh}%; margin-bottom:10px;">{body}</p>')
    parts.append("</body></html>")
    return "".join(parts)


def render_pdf(t: Template, text: str, out, shop_header: str = ""):
    """out: a file path, or an open QIODevice for the on-screen preview."""
    w, h = PAPER_MM.get(t.paper, PAPER_MM["A4"])
    writer = QPdfWriter(str(out) if isinstance(out, Path) else out)
    writer.setResolution(300)
    top = 55 if t.paper == "Legal" else 22
    writer.setPageLayout(QPageLayout(QPageSize(QSizeF(w, h), QPageSize.Unit.Millimeter, "Form"),
                                     QPageLayout.Orientation.Portrait, QMarginsF(22, top, 22, 18),
                                     QPageLayout.Unit.Millimeter))
    writer.setTitle(t.title)
    doc = QTextDocument()
    opt = QTextOption()
    opt.setTextDirection(Qt.LayoutDirection.RightToLeft if t.rtl else Qt.LayoutDirection.LeftToRight)
    doc.setDefaultTextOption(opt)
    doc.setHtml(to_html(t, text, shop_header))
    doc.documentLayout().setPaintDevice(writer)
    rect = writer.pageLayout().paintRectPixels(writer.resolution())
    doc.setPageSize(QSizeF(rect.width(), rect.height()))
    painter = QPainter(writer)
    page_h = doc.pageSize().height()
    for i in range(doc.pageCount()):
        if i:
            writer.newPage()
        painter.save()
        painter.translate(0, -i * page_h)
        doc.drawContents(painter, QRectF(0, i * page_h, rect.width(), page_h))
        painter.restore()
    painter.end()
    return out
