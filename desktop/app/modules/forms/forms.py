"""Forms library: search, fill and render plain templates in English, Urdu and Sindhi.

Templates are Mehrzad-written text with blanks, never copies of official forms, crests or
letterheads. Typed values are not stored: the filled document lives only in the token
folder and is purged with the job.

Body syntax: plain lines; a line starting with "# " is a centred bold heading;
{key} is replaced by the field value.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

RTL = {"ur", "sd"}
LANG_NAMES = {"en": "English", "ur": "اردو", "sd": "سنڌي"}
PAPER_MM = {"A4": (210.0, 297.0), "Legal": (215.9, 355.6)}
FONT_PREF = {
    "ur": ["Noto Nastaliq Urdu", "Jameel Noori Nastaleeq", "Urdu Typesetting", "Noto Naskh Arabic", "Arial"],
    "sd": ["Noto Naskh Arabic", "Noto Sans Arabic", "MB Lateefi", "Arial"],
    "en": ["Calibri", "Arial", "Liberation Sans", "DejaVu Sans", "Poppins"],
}
PLACEHOLDER = re.compile(r"\{(\w+)\}")


@dataclass
class Template:
    id: str
    category_id: str
    language: str
    title: str
    keywords: str
    fields: list[dict]
    body: str
    paper: str = "A4"

    @property
    def rtl(self) -> bool:
        return self.language in RTL


def from_row(r) -> Template:
    return Template(r["id"], r["category_id"], r["language"], r["title"], r["keywords"],
                    json.loads(r["fields_json"]), r["body"], r["paper"])


def search(catalog, text: str = "", category: str | None = None, language: str | None = None) -> list[Template]:
    sql = "SELECT * FROM template WHERE 1=1"
    params: list = []
    if category:
        sql += " AND category_id=?"
        params.append(category)
    if language:
        sql += " AND language=?"
        params.append(language)
    rows = [from_row(r) for r in catalog.q(sql + " ORDER BY category_id, title", params)]
    words = [w.lower() for w in text.split() if w.strip()]
    if not words:
        return rows
    def hit(t: Template) -> bool:
        hay = f"{t.title} {t.keywords}".lower()
        return all(w in hay for w in words)
    return [t for t in rows if hit(t)]


def default_values(t: Template, today: date | None = None) -> dict[str, str]:
    today = today or date.today()
    out = {}
    for f in t.fields:
        if f.get("type") == "date" and not f.get("default"):
            out[f["key"]] = today.strftime("%d-%m-%Y")
        else:
            out[f["key"]] = f.get("default", "")
    return out


def fill(t: Template, values: dict[str, str], blank: str = "____________") -> str:
    return PLACEHOLDER.sub(lambda m: (values.get(m.group(1)) or "").strip() or blank, t.body)


def blocks(text: str) -> list[tuple[str, str]]:
    """Split filled text into ('h', heading) and ('p', paragraph) blocks. Single newlines stay."""
    out: list[tuple[str, str]] = []
    for para in re.split(r"\n\s*\n", text.strip()):
        lines = para.split("\n")
        if lines[0].startswith("# "):
            out.append(("h", lines[0][2:].strip()))
            rest = "\n".join(lines[1:]).strip()
            if rest:
                out.append(("p", rest))
        else:
            out.append(("p", para))
    return out


def render_docx(t: Template, text: str, out: Path, shop_header: str = "") -> Path:
    from docx import Document  # noqa: PLC0415
    from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: PLC0415
    from docx.oxml import OxmlElement  # noqa: PLC0415
    from docx.oxml.ns import qn  # noqa: PLC0415
    from docx.shared import Mm, Pt  # noqa: PLC0415

    doc = Document()
    sec = doc.sections[0]
    w, h = PAPER_MM.get(t.paper, PAPER_MM["A4"])
    sec.page_width, sec.page_height = Mm(w), Mm(h)
    sec.left_margin = sec.right_margin = Mm(22)
    sec.top_margin = Mm(55 if t.paper == "Legal" else 22)  # stamp paper has a printed top
    font = FONT_PREF[t.language][0]
    size = 15 if t.language == "ur" else 13 if t.language == "sd" else 12

    def set_rtl(p):
        if not t.rtl:
            return
        pPr = p._p.get_or_add_pPr()
        bidi = OxmlElement("w:bidi")
        pPr.insert(0, bidi)
        for run in p.runs:
            rPr = run._r.get_or_add_rPr()
            rtl = OxmlElement("w:rtl")
            rPr.append(rtl)
            rFonts = rPr.find(qn("w:rFonts"))
            if rFonts is None:
                rFonts = OxmlElement("w:rFonts")
                rPr.insert(0, rFonts)
            rFonts.set(qn("w:cs"), font)
            szcs = OxmlElement("w:szCs")
            szcs.set(qn("w:val"), str(size * 2))
            rPr.append(szcs)

    if shop_header:
        p = doc.add_paragraph()
        r = p.add_run(shop_header)
        r.font.size = Pt(9)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for kind, txt in blocks(text):
        p = doc.add_paragraph()
        lines = txt.split("\n")
        for i, line in enumerate(lines):
            r = p.add_run(line)
            r.font.name = font
            r.font.size = Pt(size + (2 if kind == "h" else 0))
            r.bold = kind == "h"
            if i < len(lines) - 1:
                r.add_break()
        if kind == "h":
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif t.rtl:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.space_after = Pt(10)
        p.paragraph_format.line_spacing = 1.6 if t.language == "ur" else 1.15
        set_rtl(p)
    doc.save(str(out))
    return out
