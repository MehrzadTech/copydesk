"""Urdu in Noto Nastaliq, with the letters where the font puts them.

Qt (checked with 6.8 to 6.12) misplaces letters of this font: in words like عبد the first letters drop below the
line. So the letters are placed by HarfBuzz itself and drawn as shapes, which also looks the same on every PC.
"""
from __future__ import annotations

import re
from functools import lru_cache

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPainterPath, QTransform

from ... import config

try:
    import uharfbuzz as hb
except ImportError:   # an old installation: Qt draws the text
    hb = None

ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")
DIGITS = re.compile(r"[0-9\u0660-\u0669\u06f0-\u06f9]")


def usable() -> bool:
    return hb is not None and _path(False).exists()


def _path(bold: bool):
    return config.assets_dir() / "fonts" / f"NotoNastaliqUrdu-{'Bold' if bold else 'Regular'}.ttf"


@lru_cache(maxsize=2)
def _font(bold: bool):
    face = hb.Face(hb.Blob(_path(bold).read_bytes()))   # read here: non-English Windows paths
    font = hb.Font(face)
    ext = font.get_font_extents("ltr")
    return font, face.upem, ext.ascender, ext.descender


@lru_cache(maxsize=2000)
def _glyph(bold: bool, gid: int) -> QPainterPath:
    path = QPainterPath()

    class Pen:
        def moveTo(self, p):  # noqa: N802
            path.moveTo(p[0], -p[1])

        def lineTo(self, p):  # noqa: N802
            path.lineTo(p[0], -p[1])

        def qCurveTo(self, a, p):  # noqa: N802
            path.quadTo(a[0], -a[1], p[0], -p[1])

        def curveTo(self, a, b, p):  # noqa: N802
            path.cubicTo(a[0], -a[1], b[0], -b[1], p[0], -p[1])

        def closePath(self):  # noqa: N802
            path.closeSubpath()

        def endPath(self):  # noqa: N802
            pass
    _font(bold)[0].draw_glyph_with_pen(gid, Pen())
    return path


@lru_cache(maxsize=8000)
def _word(bold: bool, word: str) -> tuple[QPainterPath, float]:
    """The word's shape and width in font units, from its left end on the line."""
    buf = hb.Buffer()
    buf.add_str(word)
    buf.direction, buf.script, buf.language = "rtl", "Arab", "ur"
    hb.shape(_font(bold)[0], buf)
    path, x = QPainterPath(), 0.0
    path.setFillRule(Qt.FillRule.WindingFill)
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        path.addPath(_glyph(bold, info.codepoint).translated(x + pos.x_offset, -pos.y_offset))
        x += pos.x_advance
    return path, x


class Text:
    """A text broken into lines no wider than width. px: size of the letters; plain: font for numbers and English."""

    GAP = 0.3   # between words, in letter sizes

    def __init__(self, text: str, px: float, bold: bool, width: float, plain: QFont):
        self.px, self.bold, self.plain, self.width = px, bold, plain, width
        _, upem, up, down = _font(bold)
        self.k = px / upem
        self.up, self.high = up * self.k * 0.85, (up - down) * self.k * 0.85   # the font's own line is very tall
        self.fm = QFontMetricsF(plain)
        self.lines: list[list[str]] = [[]]
        for w in text.split():
            if self.lines[-1] and self.wide([*self.lines[-1], w]) > width:
                self.lines.append([])
            self.lines[-1].append(w)

    def _w(self, word: str) -> float:
        return _word(self.bold, word)[1] * self.k if ARABIC.search(word) and not DIGITS.search(word) else self.fm.horizontalAdvance(word)

    def wide(self, words: list[str]) -> float:
        return sum(self._w(w) for w in words) + self.GAP * self.px * max(0, len(words) - 1)

    @property
    def height(self) -> float:
        return self.high * len(self.lines)

    @property
    def fits(self) -> bool:
        return all(self.wide(ln) <= self.width + 1 for ln in self.lines)

    @staticmethod
    def _order(words: list[str]) -> list[str]:
        """Words from right to left; English words and numbers standing together keep their own order."""
        out: list[str] = []
        group: list[str] = []
        for w in [*words, None]:
            if w is not None and (not ARABIC.search(w) or DIGITS.search(w)):
                group.append(w)
                continue
            out += group[::-1]
            group = []
            if w is not None:
                out.append(w)
        return out

    def draw(self, p: QPainter, x: float, y: float, align: str, colour) -> None:
        for ln in self.lines:
            gap = self.width - self.wide(ln)
            right = x + self.width - {"right": 0, "center": gap / 2, "left": gap}[align]
            for w in self._order(ln):
                right -= self._w(w)
                if ARABIC.search(w) and not DIGITS.search(w):
                    t = QTransform.fromTranslate(right, y + self.up)
                    t.scale(self.k, self.k)
                    p.fillPath(t.map(_word(self.bold, w)[0]), colour)
                else:
                    p.setFont(self.plain)
                    p.setPen(colour)
                    p.drawText(QPointF(right, y + self.up), w)
                right -= self.GAP * self.px
            y += self.high
