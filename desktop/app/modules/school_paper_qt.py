"""Pages of a school paper and its answer key, drawn with Qt so Urdu and Sindhi are shaped correctly.

Two papers per sheet: each half of an A4 sheet is one A5 paper, with a line to cut along. On screen and in the
saved PDF the sheet lies on its side; for the printer it is turned upright, because not every driver turns a
page by itself. With double-sided printing the back is turned the other way, so it reads right after cutting.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QLineF, QMarginsF, QPointF, Qt
from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen, QTextCharFormat, QTextLayout, QTextOption

from .forms.render_qt import pick_font
from .school_paper import WORDS, Paper, Question, Section, right_option

DPI = 300
MM = DPI / 25.4
SIZES = {"small": 9.5, "normal": 11.0, "big": 13.0}
AUTO = (13.0, 12.5, 12.0, 11.5, 11.0, 10.5, 10.0, 9.5, 9.0)
URDU_LINE = 0.80      # Nastaliq fonts ask for more space between lines than print needs


@dataclass
class Row:
    """One strip of a page. A page never breaks inside it."""
    h: float
    draw: Callable[[QPainter, float], None]
    gap: bool = False     # empty space, left out at the top of a page


def _arabic(ch: str) -> bool:
    o = ord(ch)
    return 0x600 <= o <= 0x6FF or 0x750 <= o <= 0x77F or 0x8A0 <= o <= 0x8FF or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF


def _is_rtl(text: str, default: bool) -> bool:
    for ch in text:
        if ch.isalpha():
            return _arabic(ch)
    return default


def number(x: float) -> str:
    return f"{x:g}"


class Text:
    """A paragraph set to a width: Latin and Urdu letters each in their own font."""

    def __init__(self, st: "Style", text: str, width: float, scale: float = 1.0, bold: bool = False,
                 rtl: bool | None = None, align: str = "start"):
        rtl = _is_rtl(text, st.rtl) if rtl is None else rtl
        runs: list[list] = []                    # [is Arabic script, start, length]
        kind = _is_rtl(text, st.rtl)
        for i, ch in enumerate(text):
            if ch.isalpha():
                kind = _arabic(ch)
            if runs and runs[-1][0] == kind:
                runs[-1][2] += 1
            else:
                runs.append([kind, i, 1])
        self.lay = QTextLayout(text, st.font(rtl, scale, bold), st.device)
        marks = []
        for ar, start, length in runs:
            f = QTextCharFormat()
            f.setFont(st.font(ar, scale, bold))
            r = QTextLayout.FormatRange()
            r.start, r.length, r.format = start, length, f
            marks.append(r)
        self.lay.setFormats(marks)
        side = {"start": Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft,
                "left": Qt.AlignmentFlag.AlignLeft, "right": Qt.AlignmentFlag.AlignRight,
                "center": Qt.AlignmentFlag.AlignHCenter}[align]
        opt = QTextOption(side | Qt.AlignmentFlag.AlignAbsolute)
        opt.setTextDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.lay.setTextOption(opt)
        self.heights: list[float] = []
        self.wide = 0.0
        self.lay.beginLayout()
        while True:
            line = self.lay.createLine()
            if not line.isValid():
                break
            line.setLineWidth(max(1.0, width))
            line.setPosition(QPointF(0, 0))
            tall = any(ar for ar, s, n in runs if s < line.textStart() + line.textLength() and s + n > line.textStart())
            self.heights.append(line.height() * (URDU_LINE if tall and st.arabic != "sd" else 1.0))
            self.wide = max(self.wide, line.naturalTextWidth())
        self.lay.endLayout()

    @property
    def h(self) -> float:
        return sum(self.heights)

    def draw_line(self, p: QPainter, i: int, x: float, y: float) -> None:
        line = self.lay.lineAt(i)
        line.draw(p, QPointF(x, y - (line.height() - self.heights[i]) / 2))

    def draw(self, p: QPainter, x: float, y: float) -> None:
        for i, h in enumerate(self.heights):
            self.draw_line(p, i, x, y)
            y += h


class Style:
    def __init__(self, paper: Paper, device, size: float, width: float):
        self.rtl, self.device, self.size, self.w = paper.rtl, device, size, width
        self.arabic = "sd" if paper.lang == "sd" else "ur"
        self.words = WORDS[paper.lang]
        self._fam = {False: pick_font("en"), True: pick_font(self.arabic)}
        self._fonts: dict[tuple, QFont] = {}

    def font(self, arabic: bool, scale: float = 1.0, bold: bool = False) -> QFont:
        key = (arabic, scale, bold)
        if key not in self._fonts:
            f = QFont(self._fam[arabic])
            f.setPointSizeF(self.size * scale * (1.08 if arabic else 1.0))
            # Avoid synthetic bold (duplicate PDF text) with the bundled semibold face.
            if bold and f.family() == "Poppins":
                f.setWeight(QFont.Weight.DemiBold)
            else:
                f.setBold(bold)
            self._fonts[key] = f
        return self._fonts[key]

    @property
    def em(self) -> float:
        return self.size * DPI / 72

    def x(self, start: float, width: float) -> float:
        """Left edge of a box that begins `start` from the side where reading begins."""
        return self.w - start - width if self.rtl else start


def space(h: float) -> Row:
    return Row(h, lambda p, y: None, True)


def _rule(st: Style, h: float, start: float = 0, width: float | None = None, thick: float = 1.6, grey: bool = False) -> Row:
    w = st.w - start if width is None else width

    def draw(p: QPainter, y: float):
        p.setPen(QPen(Qt.GlobalColor.gray if grey else Qt.GlobalColor.black, thick))
        x = st.x(start, w)
        p.drawLine(QLineF(x, y + h, x + w, y + h))
        p.setPen(QPen(Qt.GlobalColor.black, 1))
    return Row(h, draw)


def _para(st: Style, text: str, start: float = 0.0, lead: str = "", scale: float = 1.0, bold: bool = False) -> list[Row]:
    """Text with a number in the margin. Every typed line has its own direction, so one question can be asked in
    English and Urdu. A single line in the other language stays on the side where the number is."""
    width = st.w - start
    parts = [x for x in text.split("\n") if x.strip()] or [""]
    both = len({_is_rtl(x, st.rtl) for x in parts}) > 1
    num = Text(st, lead, start, scale, bold, rtl=st.rtl) if lead else None
    rows: list[Row] = []
    for part in parts:
        t = Text(st, part, width, scale, bold)
        if not both and len(t.heights) == 1 and _is_rtl(part, st.rtl) != st.rtl:
            t = Text(st, part, width, scale, bold, align="right" if st.rtl else "left")
        for i, h in enumerate(t.heights):
            first = num if not rows else None
            tall = max(h, first.heights[0] if first else 0)

            def draw(p, y, t=t, i=i, h=h, first=first, tall=tall):
                if first:
                    first.draw_line(p, 0, st.x(0, start), y + (tall - first.heights[0]) / 2)
                t.draw_line(p, i, st.x(start, width), y + (tall - h) / 2)
            rows.append(Row(tall, draw))
    return rows


def _centre(st: Style, text: str, scale: float, bold: bool = True) -> list[Row]:
    t = Text(st, text, st.w, scale, bold, align="center")
    return [Row(h, lambda p, y, i=i: t.draw_line(p, i, 0, y)) for i, h in enumerate(t.heights)]


def _cells(st: Style, texts: list[Text], cols: int, start: float, gap: float) -> list[Row]:
    """Texts side by side in equal columns, beginning on the reading side."""
    w = (st.w - start - gap * (cols - 1)) / cols
    rows = []
    for i in range(0, len(texts), cols):
        part = texts[i:i + cols]
        rows.append(Row(max(t.h for t in part), lambda p, y, part=part: [
            t.draw(p, st.x(start + k * (w + gap), w), y) for k, t in enumerate(part)]))
    return rows


def _options(st: Style, q: Question, start: float) -> list[Row]:
    have = [(st.words["options"][i], o.strip()) for i, o in enumerate(q.options[:4]) if o.strip()]
    if not have:
        return []
    gap = 0.8 * st.em
    room = st.w - start
    label = max(Text(st, f"({k})", room, rtl=st.rtl).wide for k, _ in have) + 0.35 * st.em
    wide = max(Text(st, o, 1e6).wide for _, o in have) + label + 2
    cols = next((c for c in (4, 2) if wide <= (room - gap * (c - 1)) / c), 1)
    cols = min(cols, len(have)) if len(have) != 3 or cols != 2 else 2
    w = (room - gap * (cols - 1)) / cols
    side = "right" if st.rtl else "left"
    made = [(Text(st, f"({k})", label, rtl=st.rtl), Text(st, o, w - label, align=side)) for k, o in have]
    rows = []
    for i in range(0, len(made), cols):
        part = made[i:i + cols]

        def draw(p, y, part=part):
            for c, (k, t) in enumerate(part):
                at = start + c * (w + gap)
                k.draw(p, st.x(at, label), y + (t.heights[0] - k.heights[0]) / 2)
                t.draw(p, st.x(at + label, w - label), y)
        rows.append(Row(max(max(k.h, t.h) for k, t in part), draw))
    return rows


def _heading(st: Style, sec: Section, letter: str) -> list[Row]:
    all_, some, one = st.words[sec.kind]
    n = sec.to_answer
    text = all_ if n == len(sec.asked) else one if n == 1 else some.format(n=n)
    if letter:
        text = f"{st.words['section'].format(x=letter)}: {text}"
    m = Text(st, f"{n} × {number(sec.marks)} = {number(sec.total)}", st.w, 1.0, True, rtl=False)
    mw = m.wide + 0.4 * st.em
    room = st.w - mw - st.em
    t = Text(st, text, room, 1.05, True, rtl=st.rtl)
    h = max(t.h, m.h)

    def draw(p, y):
        t.draw(p, st.x(0, room), y)
        m.draw(p, 0 if st.rtl else st.w - m.wide, y + (t.heights[0] - m.heights[0]) / 2)
    return [Row(h, draw), space(0.15 * st.em)]


def _head(st: Style, p: Paper, key: bool = False) -> list[Row]:
    w = st.words
    rows = _centre(st, p.school.strip(), 1.5) if p.school.strip() else []
    if p.exam.strip():
        rows += _centre(st, p.exam.strip(), 1.15)
    if key:
        rows += _centre(st, w["key"], 1.3)
    facts = [(w["class"], p.klass), (w["subject"], p.subject)]
    if not key:
        facts += [(w["time"], p.time), (w["total"], number(p.total) if p.total else "")]
    facts.append((w["date"], p.date))
    cells = [Text(st, f"{k}: {v.strip()}", (st.w - st.em) / 2, 1.0, True, rtl=st.rtl) for k, v in facts if v.strip()]
    if rows and cells:
        rows.append(space(0.25 * st.em))
    rows += _cells(st, cells, 2, 0, st.em)
    if p.name_line and not key:
        name, roll = (Text(st, f"{w[k]}:", st.w, 1.0, True, rtl=st.rtl) for k in ("name", "roll"))
        h = max(name.h, 1.7 * st.em)
        split = st.w * 0.64

        def draw(pt, y):
            pt.setPen(QPen(Qt.GlobalColor.black, 1.6))
            for t, a, b in ((name, 0, split - st.em), (roll, split, st.w)):
                t.draw(pt, -a if st.rtl else a, y + h - t.h)   # set across the full width, from the reading side
                x1 = a + t.wide + 0.3 * st.em
                x = st.x(x1, b - x1)
                pt.drawLine(QLineF(x, y + h - 0.2 * st.em, x + b - x1, y + h - 0.2 * st.em))
        rows.append(Row(h, draw))
    rows.append(_rule(st, 0.35 * st.em, thick=3))
    if p.note.strip() and not key:
        rows.append(space(0.2 * st.em))
        rows += _para(st, f"{w['note']}: {p.note.strip()}", scale=0.95)
    return rows


def _letters(st: Style, p: Paper) -> list[str]:
    n = len(p.used)
    return list(st.words["letters"][:n]) if n > 1 else [""] * n


def _paper_blocks(st: Style, p: Paper) -> list[list[Row]]:
    """Blocks that stay together on a page: the heading with its first question, and each question."""
    blocks = [_head(st, p)]
    for sec, letter in zip(p.used, _letters(st, p)):
        head = [space(0.6 * st.em), *_heading(st, sec, letter)]
        start = max(Text(st, f"{len(sec.asked)}.", st.w, rtl=st.rtl).wide + 0.6 * st.em, 1.7 * st.em)
        for i, q in enumerate(sec.asked, 1):
            rows = _para(st, q.text.strip(), start, f"{i}.")
            if sec.kind == "mcq":
                rows += _options(st, q, start)
            rows += [_rule(st, 8 * MM, start, grey=True) for _ in range(sec.lines)]
            blocks.append(head + rows + [space((0.3 if sec.kind == "mcq" else 0.45) * st.em)])
            head = []
    return blocks


def _key_blocks(st: Style, p: Paper) -> list[list[Row]]:
    blocks = [_head(st, p, key=True)]
    for sec, letter in zip(p.used, _letters(st, p)):
        if sec.kind != "mcq" and not any(q.answer.strip() for q in sec.asked):
            continue
        head = [space(0.6 * st.em), *_heading(st, sec, letter)]
        if sec.kind == "mcq":
            gap = st.em
            cells = []
            for i, q in enumerate(sec.asked, 1):
                right = right_option(q)
                label = f"({st.words['options'][q.right]}) {right}" if right else "________"
                cells.append(Text(st, f"{i}. {label}", (st.w - gap) / 2, rtl=st.rtl))
            for r in _cells(st, cells, 2, 0, gap):
                blocks.append([*head, r, space(0.15 * st.em)])
                head = []
            continue
        start = 2 * st.em
        for i, q in enumerate(sec.asked, 1):
            blocks.append([*head, *_para(st, q.answer.strip() or "________", start, f"{i}."), space(0.3 * st.em)])
            head = []
    return blocks


def _flow(blocks: list[list[Row]], height: float) -> list[list[tuple[Row, float]]]:
    pages: list[list[tuple[Row, float]]] = [[]]
    y = 0.0
    for b in blocks:
        whole = sum(r.h for r in b)
        if y and y + whole > height and whole <= height:
            pages.append([])
            y = 0.0
        for r in b:
            if y and y + r.h > height:
                pages.append([])
                y = 0.0
            if r.gap and not pages[-1]:
                continue
            pages[-1].append((r, y))
            y += r.h
    return pages


@dataclass
class Pages:
    pages: list
    style: Style
    width: float       # of one paper
    height: float
    margin: float
    halves: int


def lay_out(p: Paper, device, key: bool = False) -> Pages:
    halves = 1 if key else p.per_sheet
    w, h, m = (148.5 * MM, 210 * MM, 9 * MM) if halves == 2 else (210 * MM, 297 * MM, 15 * MM)
    foot = 5 * MM
    best = None
    for size in AUTO if p.size == "auto" else (SIZES[p.size],):
        st = Style(p, device, size, w - 2 * m)
        blocks = (_key_blocks if key else _paper_blocks)(st, p)
        got = _flow(blocks, h - 2 * m)
        if len(got) > 1:
            got = _flow(blocks, h - 2 * m - foot)    # room for the page number
        if best is None or len(got) < len(best.pages):
            best = Pages(got, st, w, h, m, halves)
        if len(got) == 1:
            break
    return best


def _draw_page(p: QPainter, lay: Pages, i: int) -> None:
    for half in range(lay.halves):
        p.save()
        p.translate(half * lay.width + lay.margin, lay.margin)
        for row, y in lay.pages[i]:
            row.draw(p, y)
        if len(lay.pages) > 1:
            t = Text(lay.style, lay.style.words["page"].format(i=i + 1, n=len(lay.pages)), lay.style.w, 0.8,
                     rtl=lay.style.rtl, align="center")
            t.draw(p, 0, lay.height - 2 * lay.margin - t.h + 2 * MM)
        p.restore()
    if lay.halves == 2:
        p.save()
        p.setPen(QPen(Qt.GlobalColor.gray, 1.5, Qt.PenStyle.DashLine))
        p.drawLine(QLineF(lay.width, 4 * MM, lay.width, lay.height - 4 * MM))
        p.restore()


def render(p: Paper, out, key: bool = False, upright: bool = False, duplex: str = "none") -> int:
    """Writes the PDF and returns its pages. out: a path or an open QIODevice.
    upright: for the printer, a sheet of two papers is turned to stand on its short side.
    duplex: "auto_long", "manual_flip" (long edge), "auto_short" or "none"."""
    w = QPdfWriter(str(out) if isinstance(out, Path) else out)
    w.setResolution(DPI)
    w.setTitle(p.title)
    halves = 1 if key else p.per_sheet
    side = halves == 2 and not upright
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4),
                                QPageLayout.Orientation.Landscape if side else QPageLayout.Orientation.Portrait,
                                QMarginsF(0, 0, 0, 0)))
    lay = lay_out(p, w, key)
    painter = QPainter(w)
    painter.setPen(QPen(Qt.GlobalColor.black, 1))
    try:
        for i in range(len(lay.pages)):
            if i:
                w.newPage()
            painter.save()
            if halves == 2 and upright:
                if i % 2 and duplex in ("auto_long", "manual_flip"):
                    painter.translate(0, 297 * MM)
                    painter.rotate(-90)
                else:
                    painter.translate(210 * MM, 0)
                    painter.rotate(90)
            _draw_page(painter, lay, i)
            painter.restore()
    finally:
        painter.end()
    return len(lay.pages)
