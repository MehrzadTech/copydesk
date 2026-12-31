"""Draws the cards, and puts them on paper.

Everything is drawn by Qt at real size, so Urdu is shaped correctly and text stays sharp in the PDF.
The designs are fixed and always say what they are (Student card, Staff card...): see guard.py.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPageLayout, QPageSize, QPainter, QPainterPath,
                           QPdfWriter, QPen, QTextLayout, QTextOption)

from ..cnic_copy.detect import load_image
from ..cnic_copy.layout import Placement, mirror_for_back
from ..passport_photo import photo as P
from ..pvc_copy import pvc
from . import guard, nastaliq
from .roster import Person

U = 20                      # drawing units in a millimetre
LONG, SHORT = pvc.CR80
A4 = (210.0, 297.0)
PHOTO = P.PhotoSpec("Card photo", 22, 27, 0.60, 0.70)
PHOTO_DPI = 400

STYLES = {"band": "Colour band on top", "side": "Colour strip at the side", "upright": "Upright, for a neck strap"}
COLOURS = {"Blue": "#1F4AA8", "Dark blue": "#152B5C", "Maroon": "#7B1E3A", "Red": "#B3261E", "Green": "#17693C",
           "Teal": "#0F6E74", "Purple": "#5B2E91", "Black": "#26282C"}
# kind -> (English, Urdu, Sindhi) title printed on every card
KINDS = {"student": ("STUDENT CARD", "طالب علم کارڈ", "شاگرد ڪارڊ"), "teacher": ("TEACHER CARD", "ٹیچر کارڈ", "ٽيچر ڪارڊ"),
         "staff": ("STAFF CARD", "اسٹاف کارڈ", "اسٽاف ڪارڊ"), "member": ("MEMBER CARD", "ممبر کارڈ", "ميمبر ڪارڊ"),
         "event": ("EVENT PASS", "تقریب پاس", "تقريب پاس")}
KIND_NAMES = {"student": "Student card", "teacher": "Teacher card", "staff": "Staff card", "member": "Club / member card", "event": "Event pass"}
LANGS = {"en": 0, "ur": 1, "sd": 2}
LABELS = {
    "father": ("Father", "ولدیت", "پيءُ"), "number": ("ID No", "نمبر", "نمبر"), "roll": ("Roll No", "رول نمبر", "رول نمبر"),
    "role": ("Post", "عہدہ", "عهدو"), "class": ("Class", "جماعت", "ڪلاس"), "section": ("Section", "سیکشن", "سيڪشن"),
    "dept": ("Dept", "شعبہ", "شعبو"), "phone": ("Phone", "فون", "فون"), "blood": ("Blood", "بلڈ گروپ", "بلڊ گروپ"),
    "dob": ("Born", "پیدائش", "ڄمڻ"), "address": ("Address", "پتہ", "پتو"), "valid": ("Valid till", "میعاد", "مدت"),
    "sign": ("Signature", "دستخط", "صحيح"),
}
ON_CARD = ["father", "role", "section", "number", "phone", "blood", "dob", "address"]   # order on the card
MOST_ROWS = 6
LAYOUTS = {"duplex": "A4, back printed behind the front", "beside": "A4, front and back side by side (fold or paste)",
           "single": "One card per page (PVC card printer)"}


@dataclass
class Design:
    org: str = ""
    line: str = ""              # campus or motto, under the name
    kind: str = "student"
    style: str = "band"
    colour: str = "Blue"
    lang: str = "en"
    show: list[str] = field(default_factory=lambda: ["father", "role", "section", "number", "phone"])
    valid: str = ""
    back: bool = True
    address: str = ""
    phone: str = ""
    note: str = ""
    sign: str = "Principal"
    logo: np.ndarray | None = None    # BGR or BGRA
    white_photo: bool = False

    @property
    def size(self) -> tuple[float, float]:
        return (SHORT, LONG) if self.style == "upright" else (LONG, SHORT)

    @property
    def rtl(self) -> bool:
        return self.lang != "en"

    def label(self, key: str) -> str:
        if self.kind == "student":
            key = {"number": "roll", "role": "class"}.get(key, key)
        else:
            key = {"section": "dept"}.get(key, key)
        return LABELS[key][LANGS[self.lang]]

    @property
    def title(self) -> str:
        return KINDS[self.kind][LANGS[self.lang]]

    def rows(self, who: Person) -> list[tuple[str, str]]:
        out = [(self.label(k), who.get(k)) for k in ON_CARD if k in self.show and who.get(k)]
        if self.valid:
            out = out[:MOST_ROWS - 1] + [(self.label("valid"), self.valid)]
        return out[:MOST_ROWS]


# ---------------------------------------------------------------- the block

def check(d: Design, crowd: list[Person], patterns: list[tuple[str, str]] = ()) -> list[str]:
    """Reasons this batch may not be made; empty when it is fine."""
    words = [d.address, d.phone, d.note, d.sign, d.valid]
    for who in crowd:
        words += [who.get("name"), *(v for _, v in d.rows(who))]
    reasons = guard.check_words([d.org, d.line], words, [v for k, v in patterns if k == "keyword"])
    looks = [(k, v) for k, v in patterns if k != "keyword"] or [("colour", "green_card:0.35"), ("layout", "mrz_band")]
    sample = Person({"name": "Name", **{k: "Text" for k in ON_CARD}})
    faces = [to_bgr(card_image(d, sample, "front", None, 8))]
    if d.back:
        faces.append(to_bgr(card_image(d, sample, "back", None, 8)))
    limit = next((float(v.split(":", 1)[1]) for k, v in looks if k == "colour" and v.startswith("green_card:")), 0.35)
    if any(pvc.green_fraction(f) >= limit for f in faces):
        reasons.append("The card has the green look of an official ID card. Choose another colour or logo.")
    if ("layout", "mrz_band") in looks and any(pvc.has_mrz_band(f) for f in faces):
        reasons.append("The card has a machine-readable zone like a passport or national ID.")
    return reasons


# ---------------------------------------------------------------- photos

class Photos:
    """Finished card photos, made once and kept as small JPEGs, so a long list doesn't fill the memory."""

    def __init__(self, most: int = 4000):
        self._made: OrderedDict[tuple, tuple[bytes | None, str]] = OrderedDict()
        self.most = most

    def get(self, who: Person, white: bool) -> tuple[QImage | None, str]:
        """(picture, problem). problem: '' | 'no photo' | 'no face' | 'unreadable'"""
        if who.photo is None:
            return None, "no photo"
        try:
            key = (str(who.photo), who.photo.stat().st_mtime_ns, white)
        except OSError:
            return None, "unreadable"
        if key not in self._made:
            self._made[key] = self._make(who.photo, white)
            while len(self._made) > self.most:
                self._made.popitem(last=False)
        data, problem = self._made[key]
        return (QImage.fromData(data) if data else None), problem

    @staticmethod
    def _make(path: Path, white: bool) -> tuple[bytes | None, str]:
        try:
            img = load_image(str(path))
        except (OSError, ValueError, cv2.error):
            return None, "unreadable"
        big = max(img.shape[:2])
        if big > 1600:
            img = cv2.resize(img, None, fx=1600 / big, fy=1600 / big, interpolation=cv2.INTER_AREA)
        info = P.detect_face(img)
        mask = None
        if info.box:
            img, info = P.straighten(img, info)
            if white:
                mask = P.person_mask(img, info)
        pic = P.crop_to_spec(img, info, PHOTO, PHOTO_DPI, mask=mask, colour=(255, 255, 255) if mask is not None else None)
        ok, buf = cv2.imencode(".jpg", pic, [cv2.IMWRITE_JPEG_QUALITY, 93])
        return (buf.tobytes(), "" if info.box else "no face") if ok else (None, "unreadable")


def load_logo(path: Path) -> np.ndarray:
    """Keeps a PNG's transparent background."""
    img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError("unreadable")
    if img.dtype != np.uint8:
        img = (img / 257).astype(np.uint8)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    f = 600 / max(img.shape[:2])
    return cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else img


def _qimage(img: np.ndarray) -> QImage:
    h, w = img.shape[:2]
    if img.shape[2] == 4:
        return QImage(cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA).data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()
    return QImage(cv2.cvtColor(img, cv2.COLOR_BGR2RGB).data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


def to_bgr(img: QImage) -> np.ndarray:
    q = img.convertToFormat(QImage.Format.Format_RGB888)
    a = np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.bytesPerLine())[:, :q.width() * 3]
    return cv2.cvtColor(a.reshape(q.height(), q.width(), 3), cv2.COLOR_RGB2BGR)


# ---------------------------------------------------------------- text

SINDHI = set("ٻڀٺٽٿڄڃڇڌڏڊڍڙڦڪڳڱڻھ")


@lru_cache(maxsize=1)
def _families() -> frozenset:
    return frozenset(QFontDatabase.families())


def _script(text: str) -> str:
    if any(c in SINDHI for c in text):
        return "sd"
    return "ur" if any("\u0600" <= c <= "\u06ff" for c in text) else "en"


def _font(text: str, mm: float, bold: bool) -> QFont:
    """mm: height of the letters' box for English; Urdu gets the size that looks the same."""
    names = {"en": ("Segoe UI", "Arial", "Liberation Sans", "DejaVu Sans"), "ur": ("Noto Nastaliq Urdu", "Jameel Noori Nastaleeq", "Urdu Typesetting"),
             "sd": ("Noto Naskh Arabic", "Arial")}[_script(text)]
    f = QFont(next((n for n in names if n in _families()), names[-1]))
    f.setPixelSize(max(1, round(mm * U * (0.82 if _script(text) == "ur" else 1.0))))
    f.setBold(bold)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def _break(text: str, font: QFont, width: float, rtl: bool) -> tuple[QTextLayout, float, bool]:
    """Lines of text no wider than width: (layout, height, every word fits)."""
    lay = QTextLayout(text, font)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WordWrap)
    opt.setTextDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
    lay.setTextOption(opt)
    lay.beginLayout()
    y, ok = 0.0, True
    while (line := lay.createLine()).isValid():
        line.setLineWidth(width)
        line.setPosition(QPointF(0, y))
        ok = ok and line.naturalTextWidth() <= width + 1
        y += line.height()
    lay.endLayout()
    return lay, y, ok


def _put(p: QPainter, box: QRectF, text: str, mm: float, colour, bold: bool = False, align: str = "left", lines: int = 1,
         middle: bool = True) -> bool:
    """Text in a box (mm), made smaller until it fits. False when even the smallest size had to be cut short."""
    text = " ".join(str(text).split())
    if not text:
        return True
    r = QRectF(box.x() * U, box.y() * U, box.width() * U, box.height() * U)
    size, least, fits = mm, max(1.25, mm * 0.55), False
    if _script(text) == "ur" and nastaliq.usable():
        return _put_urdu(p, r, text, size, least, QColor(colour), bold, align, lines, middle)
    rtl = _script(text) != "en"
    while True:
        f = _font(text, size, bold)
        lay, h, words = _break(text, f, r.width(), rtl)
        fits = words and lay.lineCount() <= lines and h <= r.height() * 1.02
        if fits or size <= least:
            break
        size = max(least, size * 0.94)
    if not fits:   # cut at the end, with dots
        fm = QFontMetricsF(f)
        room = max(1, min(lines, int(r.height() // fm.height()) or 1))
        text = fm.elidedText(text, Qt.TextElideMode.ElideRight, r.width() * room * (1 if room == 1 else 0.92))
        lay, h, _ = _break(text, f, r.width(), rtl)
    p.setPen(QColor(colour))
    p.save()
    p.setClipRect(r.adjusted(-U, -U, U, U), Qt.ClipOperation.IntersectClip)
    y = r.y() + (max(0.0, (r.height() - h) / 2) if middle else 0)
    for i in range(lay.lineCount()):
        ln = lay.lineAt(i)
        gap = r.width() - ln.naturalTextWidth()
        want = r.x() + {"left": 0, "center": gap / 2, "right": gap}[align]
        ln.draw(p, QPointF(want - (ln.naturalTextRect().x() - ln.position().x()) - ln.position().x(), y))
    p.restore()
    return fits


def _put_urdu(p: QPainter, r: QRectF, text: str, size: float, least: float, colour: QColor, bold: bool, align: str, lines: int,
              middle: bool) -> bool:
    def at(words: str, mm: float) -> tuple[nastaliq.Text, bool]:
        t = nastaliq.Text(words, mm * U * 0.86, bold, r.width(), _font("0", mm, bold))
        return t, t.fits and len(t.lines) <= lines and t.height <= max(r.height() * 1.15, t.high)
    t, fits = at(text, size)
    while not fits and size > least:
        size = max(least, size * 0.94)
        t, fits = at(text, size)
    whole, words = fits, text.split()
    while not fits and len(words) > 1:   # leave out the last words
        words.pop()
        t, fits = at(" ".join(words), size)
    p.save()
    p.setClipRect(r.adjusted(-U, -U, U, U), Qt.ClipOperation.IntersectClip)
    t.draw(p, r.x(), r.y() + ((r.height() - t.height) / 2 if middle else 0), align, colour)
    p.restore()
    return whole


# ---------------------------------------------------------------- one card

INK, SOFT = "#1B1F27", "#59606E"


def _rect(p, x, y, w, h, colour):
    p.fillRect(QRectF(x * U, y * U, w * U, h * U), QColor(colour))


def _picture(p, img: QImage | None, x, y, w, h, frame: str):
    r = QRectF(x * U, y * U, w * U, h * U)
    if img is not None and not img.isNull():
        p.drawImage(r, img)
    else:
        p.fillRect(r, QColor("#EEF0F4"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#C3C8D2"))
        p.save()
        p.setClipRect(r, Qt.ClipOperation.IntersectClip)
        p.drawEllipse(QPointF(r.center().x(), r.y() + r.height() * 0.38), r.width() * 0.2, r.width() * 0.23)
        p.drawEllipse(QPointF(r.center().x(), r.y() + r.height() * 1.02), r.width() * 0.4, r.height() * 0.36)
        p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(frame), 0.3 * U))
    p.drawRect(r)


def _logo(p, d: Design, x, y, side) -> None:
    img = _qimage(d.logo)
    s = QSizeF(img.width(), img.height())
    s.scale(QSizeF(side * U, side * U), Qt.AspectRatioMode.KeepAspectRatio)
    path = QPainterPath()
    path.addRoundedRect(QRectF((x - 0.5) * U, (y - 0.5) * U, (side + 1) * U, (side + 1) * U), 1.2 * U, 1.2 * U)
    p.fillPath(path, QColor("white"))
    p.drawImage(QRectF((x + side / 2) * U - s.width() / 2, (y + side / 2) * U - s.height() / 2, s.width(), s.height()), img)


def _rows(p, d: Design, who: Person, x, y, w, h) -> list[str]:
    """Label and value lines; returns the values that didn't fit."""
    rows = d.rows(who)
    cut = []
    if not rows:
        return cut
    step = min(h / len(rows), 5.6)
    size = min(2.6, step * 0.62)
    lw = min(w * 0.34, 15.0)
    for i, (label, value) in enumerate(rows):
        top = y + i * step
        lx, vx = (x + w - lw, x) if d.rtl else (x, x + lw)
        _put(p, QRectF(lx, top, lw - 0.8 if not d.rtl else lw, step), label, size * 0.88, SOFT, align="right" if d.rtl else "left")
        if not _put(p, QRectF(vx, top, w - lw - (0.8 if d.rtl else 0), step), value, size, INK, True, "right" if d.rtl else "left",
                    lines=2 if len(value) > 24 else 1):
            cut.append(value)
    return cut


def _head(p, d: Design, x, y, w, h, colour="white", align="left") -> bool:
    two = bool(d.line)
    ok = _put(p, QRectF(x, y, w, h * (0.66 if two else 1)), d.org, 4.0, colour, True, align, lines=2)
    if two:
        ok = _put(p, QRectF(x, y + h * 0.66, w, h * 0.34), d.line, 2.3, colour, False, align) and ok
    return ok


def paint(p: QPainter, d: Design, who: Person, side: str, photo: QImage | None) -> list[str]:
    """Draws one side at the painter's origin, 1 mm = U units. Returns the texts that had to be cut short."""
    w, h = d.size
    col = COLOURS[d.colour]
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.setClipRect(QRectF(0, 0, w * U, h * U), Qt.ClipOperation.IntersectClip)
    _rect(p, 0, 0, w, h, "white")
    cut = (_back if side == "back" else {"band": _band, "side": _side, "upright": _upright}[d.style])(p, d, who, photo, col, w, h)
    p.restore()
    return [t for t in cut if t]


def _band(p, d, who, photo, col, w, h) -> list[str]:
    cut = []
    _rect(p, 0, 0, w, 13.6, col)   # green stays well under the limit in check()
    _rect(p, 0, h - 1.8, w, 1.8, col)
    room = 13 if d.logo is not None else 0
    if room:
        _logo(p, d, w - 13.6 if d.rtl else 3, 1.6, 10.4)
    x = 4 if d.rtl else 4 + room
    if not _head(p, d, x, 1.2, w - 8 - room, 11.6, align="right" if d.rtl else "left"):
        cut.append(d.org)
    px = w - 4 - PHOTO.width_mm if d.rtl else 4
    _picture(p, photo, px, 17, PHOTO.width_mm, PHOTO.height_mm, col)
    _put(p, QRectF(px, 45.2, PHOTO.width_mm, 5.4), d.title, 2.3, col, True, "center")
    tx = 4 if d.rtl else 4 + PHOTO.width_mm + 3.5
    tw = w - PHOTO.width_mm - 11.5
    if not _put(p, QRectF(tx, 15.6, tw, 6.4), who.get("name"), 3.9, col, True, "right" if d.rtl else "left"):
        cut.append(who.get("name"))
    return cut + _rows(p, d, who, tx, 22.4, tw, 28.6)


def _side(p, d, who, photo, col, w, h) -> list[str]:
    cut, strip = [], 28.0
    sx = w - strip if d.rtl else 0
    _rect(p, sx, 0, strip, h, col)
    _picture(p, photo, sx + 3, 5, PHOTO.width_mm, PHOTO.height_mm, "white")
    _put(p, QRectF(sx + 1.5, 34, strip - 3, 5), d.title, 2.5, "white", True, "center")
    if d.logo is not None:
        _logo(p, d, sx + (strip - 11) / 2, 40.5, 11)
    tx, tw = (4, w - strip - 8) if d.rtl else (strip + 4, w - strip - 8)
    al = "right" if d.rtl else "left"
    if not _head(p, d, tx, 2.6, tw, 11, col, al):
        cut.append(d.org)
    _rect(p, tx, 14.4, tw, 0.35, col)
    if not _put(p, QRectF(tx, 15.6, tw, 6.4), who.get("name"), 3.9, INK, True, al):
        cut.append(who.get("name"))
    return cut + _rows(p, d, who, tx, 22.4, tw, 28)


def _upright(p, d, who, photo, col, w, h) -> list[str]:
    cut = []
    _rect(p, 0, 0, w, 20, col)
    top = 6.2   # room for the strap's hole
    room = 11.5 if d.logo is not None else 0
    if room:
        _logo(p, d, w - 12.2 if d.rtl else 2.6, top, 9.6)
    al = ("right" if d.rtl else "left") if room else "center"
    if not _head(p, d, 3 if d.rtl or not room else 3 + room, top - 0.6, w - 6 - room, 12.4, align=al):
        cut.append(d.org)
    _picture(p, photo, (w - PHOTO.width_mm) / 2, 22.5, PHOTO.width_mm, PHOTO.height_mm, col)
    if not _put(p, QRectF(3, 50.2, w - 6, 6), who.get("name"), 3.8, col, True, "center"):
        cut.append(who.get("name"))
    cut += _rows(p, d, who, 4, 56.6, w - 8, 22.6)
    _rect(p, 0, h - 5.6, w, 5.6, col)
    _put(p, QRectF(2, h - 5.5, w - 4, 5.3), d.title, 2.8, "white", True, "center")
    return cut


NOTES = {"en": "If found, please return this card to the address below.", "ur": "یہ کارڈ ملے تو براہ کرم نیچے دیے پتے پر واپس کر دیں۔",
         "sd": "جيڪڏهن هي ڪارڊ ملي ته مهرباني ڪري هيٺ ڏنل پتي تي موٽايو."}


def _back(p, d, _who, _photo, col, w, h) -> list[str]:
    """The same for everyone, so a stack of sheets can be turned in any order and still be right."""
    cut = []
    al = "center"
    top = 8 if d.style == "upright" else 4
    _rect(p, 0, 0, w, 3, col)
    _rect(p, 0, h - 3, w, 3, col)
    tall = 13 if d.style == "upright" else 9
    if not _put(p, QRectF(4, top, w - 8, tall), d.org, 3.6, col, True, al, lines=2):
        cut.append(d.org)
    y = top + tall + 1
    foot = h - 3 - 11
    blocks = [(d.note or NOTES[d.lang], 2.5, False, 0.45), (d.address, 2.5, False, 0.35), (d.phone, 2.8, True, 0.2)]
    for text, size, bold, share in blocks:
        room = (foot - y0) * share if (y0 := top + tall + 1) else 0
        if text and not _put(p, QRectF(5, y, w - 10, room), text, size, INK, bold, al, lines=5):
            cut.append(text)
        y += room
    sw = 30
    sx = 5 if d.rtl else w - 5 - sw
    p.setPen(QPen(QColor(SOFT), 0.2 * U))
    p.drawLine(QPointF(sx * U, (h - 8.4) * U), QPointF((sx + sw) * U, (h - 8.4) * U))
    _put(p, QRectF(sx, h - 8.2, sw, 4.6), d.sign or d.label("sign"), 2.2, SOFT, False, "center")
    return cut


def card_image(d: Design, who: Person, side: str = "front", photo: QImage | None = None, px_per_mm: float = 12) -> QImage:
    w, h = d.size
    img = QImage(round(w * px_per_mm), round(h * px_per_mm), QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.white)
    p = QPainter(img)
    p.scale(px_per_mm / U, px_per_mm / U)
    paint(p, d, who, side, photo)
    p.end()
    return img


def cut_short(d: Design, who: Person) -> list[str]:
    """Texts of this card that are too long even at the smallest size."""
    img = QImage(8, 8, QImage.Format.Format_RGB32)
    p = QPainter(img)
    out = paint(p, d, who, "front", None)
    p.end()
    return out


# ---------------------------------------------------------------- paper

def _grid(d: Design) -> list[Placement]:
    """Places on an A4 sheet: 10 cards, or 9 upright ones."""
    w, h = d.size
    cols, rows = (3, 3) if d.style == "upright" else (2, 5)
    gx, gy = 5.0, 3.0
    x0, y0 = (A4[0] - cols * w - (cols - 1) * gx) / 2, (A4[1] - rows * h - (rows - 1) * gy) / 2
    return [Placement(x0 + c * (w + gx), y0 + r * (h + gy), w, h) for r in range(rows) for c in range(cols)]


def per_sheet(d: Design, layout: str) -> int:
    if layout == "single":
        return 1
    if layout == "beside" and d.back:
        return 3 if d.style == "upright" else 5
    return len(_grid(d))


@dataclass
class Page:
    size: tuple[float, float]
    cards: list[tuple[Placement, int, str]]   # place, person's position in the list, side


def pages(d: Design, n: int, layout: str, duplex: str = "auto_long", ox: float = 0.0, oy: float = 0.0) -> list[Page]:
    """What stands where, for n people. Two-sided layouts go front, back, front, back."""
    out: list[Page] = []
    per = per_sheet(d, layout)
    if layout == "single":
        place = Placement(0, 0, *d.size)
        for i in range(n):
            out.append(Page(d.size, [(place, i, "front")]))
            if d.back:
                out.append(Page(d.size, [(place, i, "back")]))
        return out
    grid = _grid(d)
    for start in range(0, n, per):
        who = range(start, min(n, start + per))
        if d.back and layout == "beside":
            cols = 3 if d.style == "upright" else 2
            cards = []
            for k, i in enumerate(who):
                cards += [(grid[k * cols], i, "front"), (grid[k * cols + 1], i, "back")]
            out.append(Page(A4, cards))
            continue
        out.append(Page(A4, [(grid[k], i, "front") for k, i in enumerate(who)]))
        if d.back:
            out.append(Page(A4, [(mirror_for_back(grid[k], duplex, ox, oy), i, "back") for k, i in enumerate(who)]))
    return out


def _paint_page(p: QPainter, d: Design, page: Page, crowd: list[Person], photo_of) -> None:
    for place, i, side in page.cards:
        p.save()
        p.translate(place.x * U, place.y * U)
        paint(p, d, crowd[i], side, photo_of(crowd[i]) if side == "front" else None)
        if page.size == A4:   # a thin line to cut along
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#9AA0AB"), 0.1 * U))
            p.drawRect(QRectF(0, 0, place.w * U, place.h * U))
        p.restore()


def page_image(d: Design, page: Page, crowd: list[Person], photo_of, px_per_mm: float = 6) -> QImage:
    img = QImage(round(page.size[0] * px_per_mm), round(page.size[1] * px_per_mm), QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.white)
    p = QPainter(img)
    p.scale(px_per_mm / U, px_per_mm / U)
    _paint_page(p, d, page, crowd, photo_of)
    p.end()
    return img


def render_pdf(d: Design, crowd: list[Person], out: Path, layout: str = "duplex", photo_of=lambda _w: None, duplex: str = "auto_long",
               ox: float = 0.0, oy: float = 0.0, patterns: list[tuple[str, str]] = (), step=lambda _i, _n: True) -> Path | None:
    """The finished file. Raises guard.Blocked for anything that looks official. step(i, n) returning False stops it (None)."""
    reasons = check(d, crowd, patterns)
    if reasons:
        raise guard.Blocked(reasons)
    todo = pages(d, len(crowd), layout, duplex, ox, oy)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    writer = QPdfWriter(buf)
    writer.setResolution(600)
    writer.setTitle("CopyDesk cards")
    size = todo[0].size
    writer.setPageLayout(QPageLayout(QPageSize(QSizeF(*size), QPageSize.Unit.Millimeter, "Cards", QPageSize.SizeMatchPolicy.ExactMatch),
                                     QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter))
    p = QPainter(writer)
    going = True
    for k, page in enumerate(todo):
        going = step(k, len(todo))
        if not going:
            break
        if k:
            writer.newPage()
        p.save()
        p.scale(600 / 25.4 / U, 600 / 25.4 / U)
        _paint_page(p, d, page, crowd, photo_of)
        p.restore()
    p.end()
    buf.close()
    if not going:
        return None
    out.write_bytes(bytes(data))
    return out
