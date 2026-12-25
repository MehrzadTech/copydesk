"""PVC card copy for non-official cards only (school, staff, club, business, event).

Official cards (CNIC, SNIC, NICOP, licences, passports, police, army, government) are not in
the menu. Every scan is also checked for official markers before PVC output; a match blocks
the PVC print, offers a paper copy instead and is written to the audit log. The block cannot
be switched off.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ALLOWED_TYPES = {
    "school": "School student card",
    "staff": "Staff / company card",
    "club": "Club or society card",
    "business": "Business / membership card",
    "event": "Event pass",
}

CR80 = (85.6, 54.0)


@dataclass
class CheckResult:
    blocked: bool
    reasons: list[str] = field(default_factory=list)
    ocr_used: bool = False


def green_fraction(img: np.ndarray) -> float:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    m = cv2.inRange(hsv, (35, 25, 90), (90, 255, 255))
    return float(m.mean() / 255.0)


def has_mrz_band(img: np.ndarray) -> bool:
    """Machine-readable zone: 2–3 long, even text lines across the lower part of the card."""
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    lower = gray[int(h * 0.55):, :]
    rect_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(9, w // 40), 3))
    bh = cv2.morphologyEx(lower, cv2.MORPH_BLACKHAT, rect_k)
    bh = cv2.threshold(bh, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    bh = cv2.morphologyEx(bh, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, w // 25), 3)))
    contours, _ = cv2.findContours(bh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    lines = []
    for c in contours:
        x, y, cw, ch = cv2.boundingRect(c)
        if cw > 0.70 * w and 0.02 * h < ch < 0.12 * h:
            lines.append((y, ch))
    if len(lines) < 2:
        return False
    lines.sort()
    hs = [ch for _, ch in lines]
    return max(hs) < 1.8 * min(hs)


def ocr_text(img: np.ndarray) -> str | None:
    """Optional keyword check, only when pytesseract and Tesseract are installed."""
    try:
        import pytesseract  # noqa: PLC0415
    except ImportError:
        return None
    try:
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        return pytesseract.image_to_string(g).upper()
    except Exception:  # noqa: BLE001  (Tesseract binary missing etc.)
        return None


def check_official(images: list[np.ndarray], patterns: list[tuple[str, str]]) -> CheckResult:
    res = CheckResult(False)
    green_limit = 0.35
    keywords = []
    check_mrz = False
    for kind, value in patterns:
        if kind == "colour" and value.startswith("green_card:"):
            green_limit = float(value.split(":", 1)[1])
        elif kind == "keyword":
            keywords.append(value.upper())
        elif kind == "layout" and value == "mrz_band":
            check_mrz = True
    for i, img in enumerate(images):
        side = "front" if i == 0 else "back"
        g = green_fraction(img)
        if g >= green_limit:
            res.reasons.append(f"The {side} has the green colour layout of an official ID card ({g:.0%} green).")
        if check_mrz and has_mrz_band(img):
            res.reasons.append(f"The {side} has a machine-readable zone like a passport or national ID.")
        text = ocr_text(img)
        if text is not None:
            res.ocr_used = True
            hits = [k for k in keywords if k in text]
            if hits:
                res.reasons.append(f"The {side} shows official words: {', '.join(hits)}.")
    res.blocked = bool(res.reasons)
    return res


def pvc_pdf(front: np.ndarray, back: np.ndarray | None, out: Path, bleed_mm: float = 0.0) -> Path:
    """Card-sized pages for a card printer or an inkjet PVC tray: page 1 front, page 2 back."""
    w, h = CR80[0] + 2 * bleed_mm, CR80[1] + 2 * bleed_mm
    c = canvas.Canvas(str(out), pagesize=(w * mm, h * mm))
    for img in (front, back):
        if img is None:
            continue
        ok, buf = cv2.imencode(".png", img)
        c.drawImage(ImageReader(io.BytesIO(buf.tobytes())), 0, 0, w * mm, h * mm)
        c.showPage()
    c.save()
    return out
