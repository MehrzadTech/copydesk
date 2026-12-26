"""Scan to clean PDF: page detection and flattening, colour / greyscale / B&W, merge, KB target."""
from __future__ import annotations

import io
from pathlib import Path

import cv2
import numpy as np
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ..cnic_copy.detect import find_card_corners, order_corners

A4 = (210.0, 297.0)
MODES = ("colour", "grey", "bw")


def find_page(img: np.ndarray) -> np.ndarray | None:
    corners, score = find_card_corners(img, min_area_ratio=0.25)
    return corners if corners is not None and score > 0.55 else None


def flatten_page(img: np.ndarray, corners: np.ndarray, long_px: int = 2200) -> np.ndarray:
    c = order_corners(corners)
    w = (np.linalg.norm(c[1] - c[0]) + np.linalg.norm(c[2] - c[3])) / 2
    h = (np.linalg.norm(c[3] - c[0]) + np.linalg.norm(c[2] - c[1])) / 2
    if w > h:  # landscape document
        out_w, out_h = long_px, int(long_px * h / w)
    else:
        out_h, out_w = long_px, int(long_px * w / h)
    dst = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], np.float32)
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(c, dst), (out_w, out_h), flags=cv2.INTER_CUBIC)


def deskew(gray: np.ndarray) -> float:
    """Angle (degrees) of text lines, from the minimum-area box of dark pixels."""
    th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    pts = np.column_stack(np.where(th > 0))
    if len(pts) < 200:
        return 0.0
    angle = cv2.minAreaRect(pts[:, ::-1].astype(np.float32))[-1]
    if angle > 45:
        angle -= 90
    return float(angle) if abs(angle) < 15 else 0.0


def rotate(img: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 0.2:
        return img
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))


def clean_page(img: np.ndarray, mode: str = "grey", auto_crop: bool = True, preset: str | None = None,
               strength: float = 1.0) -> np.ndarray:
    """Find, flatten and straighten the page, then clean it. With a tone preset (see modules/tone.py)
    the preset decides the look and `mode` is ignored."""
    if auto_crop:
        c = find_page(img)
        if c is not None:
            img = flatten_page(img, c)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    ang = deskew(gray)
    img = rotate(img, ang)
    if preset:
        from .. import tone  # noqa: PLC0415
        return tone.apply(img, preset, strength)
    if mode == "colour":
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = cv2.createCLAHE(2.0, (8, 8)).apply(l)
        return cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    bg = cv2.medianBlur(gray, 51 if min(gray.shape) > 200 else 5)
    norm = cv2.divide(gray, bg, scale=255)  # removes shadows and uneven light
    if mode == "grey":
        return cv2.cvtColor(norm, cv2.COLOR_GRAY2BGR)
    bw = cv2.adaptiveThreshold(norm, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 12)
    return cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)


def _page_pdf(pages: list[np.ndarray], quality: int, scale: float, page_mm=A4) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(page_mm[0] * mm, page_mm[1] * mm))
    c.setTitle("Scanned document")
    for p in pages:
        if scale != 1.0:
            p = cv2.resize(p, (max(1, int(p.shape[1] * scale)), max(1, int(p.shape[0] * scale))),
                           interpolation=cv2.INTER_AREA)
        h, w = p.shape[:2]
        landscape = w > h
        pw, ph = (page_mm[1], page_mm[0]) if landscape else page_mm
        c.setPageSize((pw * mm, ph * mm))
        s = min(pw / w, ph / h)
        dw, dh = w * s, h * s
        ok, jb = cv2.imencode(".jpg", p, [cv2.IMWRITE_JPEG_QUALITY, quality])
        c.drawImage(ImageReader(io.BytesIO(jb.tobytes())), (pw - dw) / 2 * mm, (ph - dh) / 2 * mm, dw * mm, dh * mm)
        c.showPage()
    c.save()
    return buf.getvalue()


def build_pdf(pages: list[np.ndarray], out: Path, max_kb: float | None = None) -> tuple[Path, float]:
    """Merge pages into one A4 PDF. With max_kb, lowers quality then resolution until it fits."""
    if not pages:
        raise ValueError("Add at least one page")
    data = _page_pdf(pages, 85, 1.0)
    if max_kb:
        for scale in (1.0, 0.8, 0.65, 0.5, 0.4, 0.3):
            done = False
            for q in (85, 70, 55, 40, 30, 20):
                data = _page_pdf(pages, q, scale)
                if len(data) / 1024 <= max_kb:
                    done = True
                    break
            if done:
                break
    out.write_bytes(data)
    return out, len(data) / 1024
