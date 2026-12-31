"""Draws wedding and visiting cards: every design is drawn here from lines and shapes, so no artwork is needed.

The words are fitted to the space each design leaves, so long names and three events still fit. The screen, the
picture for WhatsApp and the PDF use the same drawing."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QImage, QLinearGradient, QPageLayout, QPageSize, QPainter,
                           QPainterPath, QPdfWriter, QPen, QTextLayout, QTextOption, QTransform)

from . import cards as K
from .cards import Line

TIGHT = 0.66   # Nastaliq asks for more space between lines than cards give it
U = 20   # drawing units in a millimetre: fonts need whole numbers, so 1 mm can't be 1 unit

WEDDING = [("frame", "Gold frame"), ("floral", "Flowers"), ("arch", "Arch"), ("royal", "Royal"), ("stars", "Stars"),
           ("plain", "Plain, for black and white")]
VISITING = [("band", "Side band"), ("slant", "Slant"), ("dark", "Dark"), ("top", "Colour top"),
            ("plain", "Plain, for black and white")]


@dataclass(frozen=True)
class Palette:
    name: str
    dark: str
    accent: str
    paper: str


PALETTES = {
    "maroon": Palette("Maroon", "#6E1423", "#B0812A", "#FCF6EB"),
    "green": Palette("Green", "#0E4B39", "#B0812A", "#F8F7EC"),
    "navy": Palette("Navy", "#1A2B57", "#B0812A", "#F6F8FC"),
    "blue": Palette("Blue", "#1D56A8", "#E0861A", "#F5F9FF"),
    "rose": Palette("Rose", "#96355A", "#B97B52", "#FDF3F4"),
    "purple": Palette("Purple", "#4A2462", "#B0812A", "#F9F5FB"),
    "red": Palette("Red", "#A81F1F", "#D08A1E", "#FFF8F4"),
    "black": Palette("Black", "#1C1C1E", "#8C7440", "#FFFFFF"),
}
# Never ask for bold Nastaliq: its bold file calls itself regular, so Qt smears the letters instead.
_ROLES = {   # role: (Latin font, Urdu font)
    "name": ("Great Vibes", "Noto Nastaliq Urdu"),
    "head": ("Crimson Text SemiBold", "Noto Nastaliq Urdu"),
    "body": ("Crimson Text", "Noto Nastaliq Urdu"),
    "small": ("Poppins", "Noto Nastaliq Urdu"),
    "title": ("Poppins SemiBold", "Noto Nastaliq Urdu"),
    "contact": ("Poppins", "Poppins"),
    "arabic": ("Noto Naskh Arabic", "Noto Naskh Arabic"),
}
_fonts_ready = False


def _load_fonts() -> None:
    """The app loads its fonts at the start; tests and tools may come here first."""
    global _fonts_ready
    if not _fonts_ready:
        _fonts_ready = True
        if "Great Vibes" not in QFontDatabase.families():
            from ... import config  # noqa: PLC0415
            for f in (config.assets_dir() / "fonts").glob("*.ttf"):
                QFontDatabase.addApplicationFont(str(f))


def _font(role: str, size: float, urdu: bool) -> QFont:
    latin, nast = _ROLES[role]
    f = QFont()
    f.setFamilies([nast, "Crimson Text"] if urdu else [latin, "Noto Nastaliq Urdu"])
    f.setPixelSize(max(1, round(size * U)))
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


# ---------------------------------------------------------------- words

_NUMBER = re.compile(r"\+?\d[\d\-/:]*\d")


def _shape(line: Line, size: float, width: float, urdu: bool, align) -> tuple[QTextLayout, float, float]:
    """The paragraph broken into lines: (layout, height, widest line), in units."""
    rtl = urdu and not line.ltr
    text = line.text
    if rtl:   # 0300-1234567 must not turn into 1234567-0300 beside Urdu words
        text = _NUMBER.sub(lambda m: f"\u200e{m[0]}\u200e", text)
    lay = QTextLayout(text, _font(line.role, size, urdu))
    opt = QTextOption(align)
    opt.setTextDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    lay.setTextOption(opt)
    lay.beginLayout()
    y = widest = 0.0
    while (row := lay.createLine()).isValid():
        row.setLineWidth(width)
        high = row.height() * (TIGHT if urdu and line.role not in ("contact", "arabic") else 1.0)
        row.setPosition(QPointF(0, y - (row.height() - high) * 0.6))
        y += high
        widest = max(widest, row.naturalTextWidth())
    lay.endLayout()
    return lay, y, widest


def _place(line: Line, k: float, width: float, urdu: bool, align):
    size = line.size * k
    got = _shape(line, size, width, urdu, align)
    if line.one and got[0].lineCount() > 1:
        whole = _shape(line, size, 1e6, urdu, align)[2]
        return _shape(line, max(size * 0.5, size * width / whole * 0.98), width, urdu, align)
    if align == Qt.AlignmentFlag.AlignHCenter and got[0].lineCount() > 1:   # no single word left on the last line
        n = got[0].lineCount()
        for part in (0.55, 0.62, 0.7, 0.78, 0.86, 0.93):
            lay, h, wide = _shape(line, size, width * part, urdu, align)
            if lay.lineCount() == n:
                for i in range(n):
                    row = lay.lineAt(i)
                    row.setPosition(QPointF(width * (1 - part) / 2, row.y()))
                return lay, h, wide
    return got


class _Column:
    """Lines under one another at one scale; a list inside the lines is a row of columns, or a pile when narrow."""

    def __init__(self, lines: list, k: float, width: float, urdu: bool, align, spread: float = 0):
        self.parts, y = [], 0.0
        self.gaps = 0
        for i, x in enumerate(lines):
            if isinstance(x, list):
                y += 3 * U * k + spread
                self.gaps += 1
                gap = 4 * U
                beside = len(x) > 1 and (width - gap * (len(x) - 1)) / len(x) >= 36 * U
                w = (width - gap * (len(x) - 1)) / len(x) if beside else width
                high = 0.0
                for n, sub in enumerate(reversed(x) if urdu and beside else x):   # Urdu reads from the right
                    c = _Column(sub, k, w, urdu, align)
                    if beside:
                        self.parts.append((n * (w + gap), y, c, None))
                        high = max(high, c.height)
                    else:
                        high += 1.6 * U * k if n else 0
                        self.parts.append((0, y + high, c, None))
                        high += c.height
                y += high
                continue
            lay, h, wide = _place(x, k, width, urdu, align)
            if i:
                y += x.gap * U * k + (spread if x.gap >= 1 else 0)
                self.gaps += x.gap >= 1
            self.parts.append((0, y, lay, x))
            y += h
        self.height = y

    def broken_names(self) -> bool:
        return any(x is not None and x.one and lay.lineCount() > 1 for _, _, lay, x in self.parts)

    def draw(self, p: QPainter, x: float, y: float, colours: dict):
        for dx, dy, item, line in self.parts:
            if line is None:
                item.draw(p, x + dx, y + dy, colours)
            else:
                p.setPen(QColor(colours[line.colour]))
                item.draw(p, QPointF(x + dx, y + dy))


def _write(p: QPainter, box: QRectF, lines: list, urdu: bool, colours: dict, align=Qt.AlignmentFlag.AlignHCenter,
           valign: str = "middle", most: float = 1.15) -> float:
    """Fits the lines into the box (mm) and draws them. Returns the scale used."""
    if not lines:
        return 1.0
    w, h = box.width() * U, box.height() * U
    low, high = 0.25, most
    best = _Column(lines, high, w, urdu, align)
    if best.height > h:
        for _ in range(8):
            mid = (low + high) / 2
            if _Column(lines, mid, w, urdu, align).height <= h:
                low = mid
            else:
                high = mid
        best = _Column(lines, low, w, urdu, align)
        k = low
    else:
        k = high
        if valign == "middle" and best.gaps:   # room to spare: open the lines up a little
            best = _Column(lines, k, w, urdu, align, min(3.0 * U, 0.6 * (h - best.height) / best.gaps))
    top = {"top": 0.0, "middle": (h - best.height) / 2, "bottom": h - best.height}[valign]
    p.save()
    p.scale(1 / U, 1 / U)
    best.draw(p, box.x() * U, box.y() * U + top, colours)
    p.restore()
    return k


# ---------------------------------------------------------------- shapes (all in mm)

def _pen(colour, width: float) -> QPen:
    pen = QPen(QColor(colour), width)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    return pen


def _outline(p: QPainter, shape, colour, width: float):
    p.setPen(_pen(colour, width))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(shape) if isinstance(shape, QPainterPath) else p.drawRect(shape)


def _fill(p: QPainter, shape, colour):
    if isinstance(shape, QPainterPath):
        p.fillPath(shape, colour if isinstance(colour, QLinearGradient) else QColor(colour))
    else:
        p.fillRect(shape, colour if isinstance(colour, QLinearGradient) else QColor(colour))


def _leaf(p: QPainter, length: float, wide: float, colour):
    s = QPainterPath(QPointF(0, 0))
    s.quadTo(length / 2, -wide, length, 0)
    s.quadTo(length / 2, wide, 0, 0)
    _fill(p, s, colour)


def _flower(p: QPainter, x: float, y: float, r: float, petal: QColor, middle):
    p.save()
    p.translate(x, y)
    for ring, n, k in ((1.0, 7, 0), (0.62, 6, 0.4)):
        c = QColor(petal).darker(100 if ring == 1 else 118)
        for i in range(n):
            p.save()
            p.rotate(360 / n * (i + k))
            s = QPainterPath(QPointF(0, 0))
            s.cubicTo(r * ring * 0.35, -r * ring * 0.62, r * ring * 1.05, -r * ring * 0.45, r * ring, 0)
            s.cubicTo(r * ring * 1.05, r * ring * 0.45, r * ring * 0.35, r * ring * 0.62, 0, 0)
            _fill(p, s, c)
            _outline(p, s, QColor(petal).darker(130), 0.08)
            p.restore()
    dot = QPainterPath()
    dot.addEllipse(QPointF(0, 0), r * 0.2, r * 0.2)
    _fill(p, dot, middle)
    p.restore()


def _spray(p: QPainter, pal: Palette, s: float):
    """Flowers and leaves growing out of the top left corner, s mm long."""
    green = QColor("#6E8B62") if pal.dark != "#1C1C1E" else QColor("#8A8A8A")
    petal = QColor(pal.dark).lighter(210 if QColor(pal.dark).lightness() < 70 else 150)
    pale = QColor(petal).lighter(125)
    for a, l in ((4, 1.0), (16, 0.78), (30, 0.62), (60, 0.62), (74, 0.78), (86, 1.0), (45, 0.72)):
        p.save()
        p.translate(s * 0.10, s * 0.10)
        p.rotate(a)
        p.setPen(_pen(green, 0.25))
        p.drawLine(QPointF(0, 0), QPointF(s * l * 0.86, 0))
        for i in range(3, 7):
            for side in (-1, 1):
                p.save()
                p.translate(s * l * i / 7.5, 0)
                p.rotate(38 * side)
                _leaf(p, s * 0.13, s * 0.035, green if (i + (side > 0)) % 2 else green.lighter(125))
                p.restore()
        p.restore()
    for x, y, r, c in ((0.62, 0.10, 0.085, pale), (0.10, 0.62, 0.085, pale), (0.43, 0.13, 0.125, petal), (0.13, 0.43, 0.125, petal),
                       (0.36, 0.36, 0.10, pale), (0.20, 0.20, 0.19, petal)):
        _flower(p, x * s, y * s, r * s, c, pal.accent)


def _star(x: float, y: float, r: float, points: int = 8, depth: float = 0.72) -> QPainterPath:
    s = QPainterPath()
    for i in range(points * 2):
        a = math.pi * i / points
        q = QPointF(x + math.sin(a) * r * (1 if i % 2 == 0 else depth), y - math.cos(a) * r * (1 if i % 2 == 0 else depth))
        s.lineTo(q) if i else s.moveTo(q)
    s.closeSubpath()
    return s


def _lattice(p: QPainter, box: QRectF, step: float, colour, width: float = 0.16):
    """Eight-pointed stars joined by crosses, as on old mosque screens. Cut off at the box."""
    p.save()
    p.setClipRect(box, Qt.ClipOperation.IntersectClip)
    nx, ny = math.ceil(box.width() / step / 2) + 1, math.ceil(box.height() / step / 2) + 1
    c = box.center()
    for i in range(-nx, nx + 1):
        for j in range(-ny, ny + 1):
            x, y = c.x() + i * step, c.y() + j * step
            _outline(p, _star(x, y, step / 2, 8, 0.765), colour, width)
            _outline(p, _star(x, y, step * 0.2, 8, 0.765), colour, width * 0.8)
    p.restore()


def _corners(p: QPainter, w: float, h: float, draw):
    """Runs draw() in all four corners, each time as if it were the top left one."""
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        p.save()
        p.translate(0 if sx > 0 else w, 0 if sy > 0 else h)
        p.scale(sx, sy)
        draw()
        p.restore()


def _notched(box: QRectF, r: float) -> QPainterPath:
    """A rectangle with its corners scooped out."""
    x0, y0, x1, y1 = box.left(), box.top(), box.right(), box.bottom()
    s = QPainterPath(QPointF(x0 + r, y0))
    s.lineTo(x1 - r, y0)
    s.arcTo(QRectF(x1 - r, y0 - r, 2 * r, 2 * r), 180, 90)
    s.lineTo(x1, y1 - r)
    s.arcTo(QRectF(x1 - r, y1 - r, 2 * r, 2 * r), 90, 90)
    s.lineTo(x0 + r, y1)
    s.arcTo(QRectF(x0 - r, y1 - r, 2 * r, 2 * r), 0, 90)
    s.lineTo(x0, y0 + r)
    s.arcTo(QRectF(x0 - r, y0 - r, 2 * r, 2 * r), 270, 90)
    s.closeSubpath()
    return s


def _mehrab(box: QRectF) -> QPainterPath:
    """A pointed arch over a straight-sided panel."""
    x0, x1, y0, y1, c = box.left(), box.right(), box.top(), box.bottom(), box.center().x()
    rise = box.width() * 0.42
    s = QPainterPath(QPointF(x0, y1))
    s.lineTo(x0, y0 + rise)
    s.cubicTo(x0, y0 + rise * 0.45, c - box.width() * 0.20, y0 + rise * 0.30, c, y0)
    s.cubicTo(c + box.width() * 0.20, y0 + rise * 0.30, x1, y0 + rise * 0.45, x1, y0 + rise)
    s.lineTo(x1, y1)
    s.closeSubpath()
    return s


def _rule(p: QPainter, c: QPointF, half: float, colour):
    """A thin line with a small star in the middle."""
    p.setPen(_pen(colour, 0.25))
    p.drawLine(QPointF(c.x() - half, c.y()), QPointF(c.x() - 2.2, c.y()))
    p.drawLine(QPointF(c.x() + 2.2, c.y()), QPointF(c.x() + half, c.y()))
    _fill(p, _star(c.x(), c.y(), 1.4), colour)


def _gold(pal: Palette) -> str:
    """The accent as it reads on the dark colour."""
    return QColor(pal.accent).lighter(145).name()


# ---------------------------------------------------------------- wedding cards

def _wedding(p: QPainter, card: dict, w: float, h: float):
    pal, design = PALETTES[card["palette"]], card["design"]
    page = QRectF(0, 0, w, h)
    colours = {"text": QColor(pal.dark).darker(115).name(), "accent": pal.accent}
    _fill(p, page, pal.paper)
    if design == "frame":
        colours = {"text": "#3A3230", "accent": pal.dark}
        _outline(p, _notched(QRectF(6, 6, w - 12, h - 12), 7), pal.accent, 0.7)
        _outline(p, _notched(QRectF(7.6, 7.6, w - 15.2, h - 15.2), 7), pal.accent, 0.2)

        def corner():
            _fill(p, _star(9.2, 9.2, 2.6), pal.accent)
            _fill(p, _star(9.2, 9.2, 1.2), pal.paper)
            for a in (8, 82):
                p.save()
                p.translate(12, 12)
                p.rotate(a)
                _leaf(p, 9, 1.2, pal.accent)
                p.restore()
            p.save()
            p.translate(12, 12)
            p.rotate(45)
            _leaf(p, 5.5, 1.1, pal.accent)
            p.restore()
        _corners(p, w, h, corner)
        box = QRectF(14, 17, w - 28, h - 34)
    elif design == "floral":
        colours = {"text": "#3A3230", "accent": pal.dark}
        _outline(p, QRectF(6, 6, w - 12, h - 12), pal.accent, 0.3)
        s = min(w * 0.46, 60)
        for turn in (0, 1):
            p.save()
            if turn:
                p.translate(w, h)
                p.rotate(180)
            _spray(p, pal, s)
            p.restore()
        side = 13 if w > 100 else 10
        box = QRectF(side, s * 0.4, w - 2 * side, h - s * 0.84)
    elif design == "arch":
        _fill(p, page, pal.dark)
        _lattice(p, page, 9, QColor(pal.dark).lighter(150))
        s = _mehrab(QRectF(8, 9, w - 16, h - 17))
        _fill(p, s, pal.paper)
        _outline(p, s, _gold(pal), 0.9)
        _outline(p, _mehrab(QRectF(10, 12, w - 20, h - 22)), pal.accent, 0.25)
        _outline(p, QRectF(3.5, 3.5, w - 7, h - 7), _gold(pal), 0.4)
        colours = {"text": "#3A3230", "accent": pal.dark}
        top = 12 + (w - 20) * 0.27
        _fill(p, _star(w / 2, top - 5, 3), pal.accent)
        _fill(p, _star(w / 2, top - 5, 1.4), pal.paper)
        box = QRectF(14, top, w - 28, h - top - 15)
    elif design == "royal":
        g = QLinearGradient(0, 0, w, h)
        for at, f in ((0, 100), (0.5, 125), (1, 100)):
            g.setColorAt(at, QColor(pal.dark).lighter(f))
        _fill(p, page, g)
        gold = _gold(pal)
        _outline(p, QRectF(5, 5, w - 10, h - 10), gold, 0.8)
        _outline(p, _notched(QRectF(7.5, 7.5, w - 15, h - 15), 11), gold, 0.3)

        def fan():
            for i in range(7):
                p.save()
                p.translate(7.5, 7.5)
                p.rotate(i * 15)
                _leaf(p, 9.2 if i % 2 == 0 else 7.4, 0.85, gold)
                p.restore()
        _corners(p, w, h, fan)
        colours = {"text": "#FBF5E8", "accent": gold}
        box = QRectF(15, 19, w - 30, h - 38)
    elif design == "stars":
        band = min(24.0, h * 0.13)
        for y in (0, h - band):
            _fill(p, QRectF(0, y, w, band), pal.dark)
            _lattice(p, QRectF(0, y, w, band), band / 2, _gold(pal), 0.22)
        for y in (band + 1.2, h - band - 1.2):
            p.setPen(_pen(pal.accent, 0.5))
            p.drawLine(QPointF(0, y), QPointF(w, y))
        colours = {"text": "#3A3230", "accent": pal.dark}
        box = QRectF(11, band + 6, w - 22, h - 2 * band - 12)
    else:
        colours = {"text": "#000000", "accent": "#000000"}
        _fill(p, page, "#FFFFFF")
        _outline(p, QRectF(6, 6, w - 12, h - 12), "#000000", 0.5)
        _outline(p, QRectF(7.4, 7.4, w - 14.8, h - 14.8), "#000000", 0.18)
        _rule(p, QPointF(w / 2, 13), w * 0.22, "#000000")
        _rule(p, QPointF(w / 2, h - 13), w * 0.22, "#000000")
        box = QRectF(12, 17, w - 24, h - 34)
    _write(p, box, K.wedding_lines(card), card["language"] == "ur", colours, most=1.12 * min(1.0, w / 120) ** 0.5 if w < 120 else 1.2)


# ---------------------------------------------------------------- visiting cards

def _logo(p: QPainter, card: dict, box: QRectF, colour, paper) -> bool:
    """The customer's logo, or a round sign with the first letter of the business."""
    if card.get("logo"):
        img = QImage(card["logo"])
        if not img.isNull():
            s = min(box.width() / img.width(), box.height() / img.height())
            w, h = img.width() * s, img.height() * s
            p.drawImage(QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h), img)
            return True
    first = (card["business"].strip() or card["name"].strip())[:1].upper()
    if not first:
        return False
    r = min(box.width(), box.height()) / 2
    ring = QPainterPath()
    ring.addEllipse(box.center(), r, r)
    _outline(p, ring, colour, 0.5)
    urdu = "\u0600" <= first <= "\u06FF"
    _write(p, QRectF(box.center().x() - r, box.center().y() - r, 2 * r, 2 * r),
           [Line(first, "title", r * (0.75 if urdu else 1.05), "text")], urdu, {"text": colour}, most=1)
    return True


def _visiting(p: QPainter, card: dict, w: float, h: float, back: bool):
    pal, design, ur = PALETTES[card["palette"]], card["design"], card["language"] == "ur"
    g = K.visiting_lines(card)
    left, right = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignAbsolute
    side = right if ur else left           # where reading starts
    page = QRectF(0, 0, w, h)
    ink = {"text": "#2B2F38", "accent": pal.dark}
    light = {"text": "#FFFFFF", "accent": _gold(pal)}
    m = 5.0

    def flip(box: QRectF) -> QRectF:       # an Urdu card is the mirror image, but not its letters
        return QRectF(w - box.right(), box.y(), box.width(), box.height()) if ur else box

    def poly(colour, *pts):
        s = QPainterPath()
        for i, (x, y) in enumerate(pts):
            q = QPointF(w - x if ur else x, y)
            s.lineTo(q) if i else s.moveTo(q)
        s.closeSubpath()
        _fill(p, s, colour)

    plain = design == "plain"
    _fill(p, page, "#FFFFFF" if plain or design != "dark" else pal.dark)
    if back:
        if design in ("dark", "band", "top"):
            _fill(p, page, pal.dark)
            _outline(p, QRectF(3, 3, w - 6, h - 6), _gold(pal), 0.3)
            ink = light
        elif plain:
            ink = {"text": "#000000", "accent": "#000000"}
            _outline(p, QRectF(3, 3, w - 6, h - 6), "#000000", 0.3)
        else:
            _fill(p, QRectF(0, 0, w, 2.2), pal.dark)
            _fill(p, QRectF(0, h - 2.2, w, 2.2), pal.accent)
        _write(p, QRectF(7, 5.5, w - 14, h - 11), g["back"], ur, ink, most=1.1)
        return
    if design == "band":
        b = w * 0.27
        _fill(p, flip(QRectF(0, 0, b, h)), pal.dark)
        _fill(p, flip(QRectF(b, 0, 1, h)), pal.accent)
        _logo(p, card, flip(QRectF(b / 2 - 8, h / 2 - 8, 16, 16)), _gold(pal), pal.dark)
        x, ww = b + 1 + m, w - b - 1 - 2 * m
        _write(p, flip(QRectF(x, m, ww, h * 0.33)), g["business"], ur, ink, side, "top", 1)
        _write(p, flip(QRectF(x, m + h * 0.34, ww, h * 0.22)), g["person"], ur, ink, side, "middle", 1)
        _write(p, flip(QRectF(x, m + h * 0.57, ww, h * 0.43 - 2 * m)), g["contact"], ur, ink, side, "bottom", 1)
    elif design == "slant":
        poly(pal.accent, (w * 0.60, 0), (w, 0), (w, h), (w * 0.80, h))
        poly(pal.dark, (w * 0.62, 0), (w, 0), (w, h), (w * 0.82, h))
        _logo(p, card, flip(QRectF(w - 19, 5, 14, 14)), "#FFFFFF", pal.dark)
        _write(p, flip(QRectF(m, m, w * 0.56, h * 0.33)), g["business"], ur, ink, side, "top", 1)
        _write(p, flip(QRectF(m, m + h * 0.34, w * 0.60, h * 0.22)), g["person"], ur, ink, side, "middle", 1)
        _write(p, flip(QRectF(m, m + h * 0.57, w * 0.64, h * 0.43 - 2 * m)), g["contact"], ur, ink, side, "bottom", 1)
    elif design == "dark":
        gold = _gold(pal)
        _outline(p, QRectF(2.6, 2.6, w - 5.2, h - 5.2), gold, 0.35)
        _write(p, QRectF(7, 5, w - 14, h * 0.32), g["business"], ur, light)
        _rule(p, QPointF(w / 2, 5 + h * 0.36), w * 0.3, gold)
        _write(p, QRectF(7, 5 + h * 0.40, w - 14, h * 0.20), g["person"], ur, light, most=1)
        _write(p, QRectF(7, 5 + h * 0.61, w - 14, h * 0.39 - 10), g["contact"], ur, light, most=1)
    elif design == "top":
        t = h * 0.42
        _fill(p, QRectF(0, 0, w, t), pal.dark)
        _fill(p, QRectF(0, t, w, 1), pal.accent)
        _logo(p, card, flip(QRectF(m, t / 2 - 7, 14, 14)), _gold(pal), pal.dark)
        _write(p, flip(QRectF(m + 18, 3, w - 2 * m - 18, t - 6)), g["business"], ur, {"text": "#FFFFFF", "accent": "#FFFFFF"}, side, "middle", 1)
        half = (w - 2 * m) * 0.44
        _write(p, flip(QRectF(m, t + 3, half, h - t - 3 - m)), g["person"], ur, ink, side, "middle", 1)
        _write(p, flip(QRectF(m + half + 3, t + 3, w - 2 * m - half - 3, h - t - 3 - m)), g["contact"], ur, ink, side, "middle", 1)
    else:
        black = {"text": "#000000", "accent": "#000000"}
        _outline(p, QRectF(3, 3, w - 6, h - 6), "#000000", 0.3)
        _write(p, QRectF(7, 5, w - 14, h * 0.32), g["business"], ur, black, most=1.1)
        _rule(p, QPointF(w / 2, 5 + h * 0.36), w * 0.3, "#000000")
        _write(p, QRectF(7, 5 + h * 0.40, w - 14, h * 0.20), g["person"], ur, black, most=1)
        _write(p, QRectF(7, 5 + h * 0.61, w - 14, h * 0.39 - 10), g["contact"], ur, black, most=1)


# ---------------------------------------------------------------- pictures, sheets and PDF

def sides(card: dict) -> int:
    return 2 if card["kind"] == "visiting" and card["back"].strip() else 1


def _card(p: QPainter, card: dict, side: int):
    """One side of the card at 0, 0, one unit a millimetre."""
    w, h = K.SIZES[card["size"]][1]
    p.save()
    p.setClipRect(QRectF(0, 0, w, h), Qt.ClipOperation.IntersectClip)
    (_visiting(p, card, w, h, side == 1) if card["kind"] == "visiting" else _wedding(p, card, w, h))
    p.restore()


def _sheet(p: QPainter, card: dict, side: int):
    """An A4 page full of cards with cut marks. The cards sit in the middle, so front and back meet."""
    w, h = K.SIZES[card["size"]][1]
    cw, ch, cols, rows, turned = K.SIZES[card["size"]][2]
    x0, y0 = (K.A4[0] - cw * cols) / 2, (K.A4[1] - ch * rows) / 2
    for r in range(rows):
        for c in range(cols):
            p.save()
            p.translate(x0 + c * cw, y0 + r * ch)
            if turned:
                p.translate(cw, 0)
                p.rotate(90)
            _card(p, card, side)
            p.restore()
    x1, y1 = x0 + cw * cols, y0 + ch * rows
    p.setPen(_pen("#000000", 0.15))
    long = max(0.0, min(x0, y0, 9) - 1)
    for c in range(cols + 1):
        for a, b in ((y0 - 1, y0 - long), (y1 + 1, y1 + long)):
            p.drawLine(QPointF(x0 + c * cw, a), QPointF(x0 + c * cw, b))
    for r in range(rows + 1):
        for a, b in ((x0 - 1, x0 - long), (x1 + 1, x1 + long)):
            p.drawLine(QPointF(a, y0 + r * ch), QPointF(b, y0 + r * ch))


def _page_mm(card: dict, on_a4: bool) -> tuple[float, float]:
    return K.A4 if on_a4 else K.SIZES[card["size"]][1]


def _hints(p: QPainter):
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)


def picture(card: dict, side: int = 0, dpi: float = 300, on_a4: bool = False) -> QImage:
    _load_fonts()
    w, h = _page_mm(card, on_a4)
    k = dpi / 25.4
    img = QImage(max(1, round(w * k)), max(1, round(h * k)), QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.white)
    p = QPainter(img)
    _hints(p)
    p.setTransform(QTransform.fromScale(k, k))
    (_sheet if on_a4 else _card)(p, card, side)
    p.end()
    img.setDotsPerMeterX(round(dpi / 0.0254))
    img.setDotsPerMeterY(round(dpi / 0.0254))
    return img


def pdf(card: dict, out: Path, on_a4: bool = True) -> int:
    """One page a side. Returns the pages."""
    _load_fonts()
    wr = QPdfWriter(str(out))
    wr.setResolution(600)
    wr.setTitle(K.title(card))
    wr.setCreator("CopyDesk")
    w, h = _page_mm(card, on_a4)
    wr.setPageLayout(QPageLayout(QPageSize(QSizeF(w, h), QPageSize.Unit.Millimeter, "Card"), QPageLayout.Orientation.Portrait,
                                 QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter))
    p = QPainter(wr)
    _hints(p)
    for side in range(sides(card)):
        if side:
            wr.newPage()
        p.setTransform(QTransform.fromScale(600 / 25.4, 600 / 25.4))
        (_sheet if on_a4 else _card)(p, card, side)
    p.end()
    return sides(card)
