"""Fit a photo, signature or document to a portal's pixel and KB limits."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Preset:
    portal: str
    doc_type: str
    width_px: int | None
    height_px: int | None
    min_kb: int
    max_kb: int
    fmt: str = "jpg"
    background: str = ""
    dpi: int = 300


@dataclass
class ResizeResult:
    data: bytes
    width: int
    height: int
    kb: float
    quality: int
    ok: bool
    message: str


def fit_pixels(img: np.ndarray, w: int | None, h: int | None, mode: str = "crop") -> np.ndarray:
    """crop: fill the box and trim the excess (photos). pad: fit inside on white (signatures)."""
    if not w and not h:
        return img
    ih, iw = img.shape[:2]
    if w and not h:
        h = int(round(ih * w / iw))
    if h and not w:
        w = int(round(iw * h / ih))
    assert w and h
    if mode == "crop":
        s = max(w / iw, h / ih)
        nw, nh = int(round(iw * s)), int(round(ih * s))
        r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        x0, y0 = (nw - w) // 2, (nh - h) // 2
        return r[y0:y0 + h, x0:x0 + w].copy()
    s = min(w / iw, h / ih)
    nw, nh = max(1, int(round(iw * s))), max(1, int(round(ih * s)))
    r = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    out = np.full((h, w, 3), 255, np.uint8)
    x0, y0 = (w - nw) // 2, (h - nh) // 2
    out[y0:y0 + nh, x0:x0 + nw] = r
    return out


def _jpeg(img: np.ndarray, q: int) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(q), cv2.IMWRITE_JPEG_OPTIMIZE, 1])
    return buf.tobytes()


def to_kb_jpeg(img: np.ndarray, min_kb: float, max_kb: float, allow_downscale: bool = True
               ) -> tuple[bytes, int, np.ndarray]:
    """Highest JPEG quality under max_kb; downscale only if quality 15 is still too big."""
    cur = img
    while True:
        lo, hi, best = 15, 95, None
        while lo <= hi:
            mid = (lo + hi) // 2
            data = _jpeg(cur, mid)
            if len(data) / 1024 <= max_kb:
                best = (data, mid)
                lo = mid + 1
            else:
                hi = mid - 1
        if best is not None:
            data, q = best
            if len(data) / 1024 < min_kb:
                data100 = _jpeg(cur, 100)
                if len(data100) / 1024 <= max_kb:
                    data, q = data100, 100
            return data, q, cur
        if not allow_downscale or min(cur.shape[:2]) < 60:
            return _jpeg(cur, 15), 15, cur
        cur = cv2.resize(cur, (int(cur.shape[1] * 0.85), int(cur.shape[0] * 0.85)), interpolation=cv2.INTER_AREA)


def resize_to_preset(img: np.ndarray, p: Preset) -> ResizeResult:
    mode = "pad" if p.doc_type in ("signature", "thumb") else "crop"
    fitted = fit_pixels(img, p.width_px, p.height_px, mode)
    if p.doc_type == "signature":
        fitted = clean_signature(fitted)
    if p.fmt == "png":
        ok, buf = cv2.imencode(".png", fitted, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        data = buf.tobytes()
        if len(data) / 1024 > p.max_kb:  # reduce colours
            g = cv2.cvtColor(fitted, cv2.COLOR_BGR2GRAY)
            ok, buf = cv2.imencode(".png", g, [cv2.IMWRITE_PNG_COMPRESSION, 9])
            data = buf.tobytes()
        q, final = 100, fitted
    else:
        data, q, final = to_kb_jpeg(fitted, p.min_kb, p.max_kb, allow_downscale=not (p.width_px and p.height_px))
    kb = len(data) / 1024
    h, w = final.shape[:2]
    ok = p.min_kb <= kb <= p.max_kb
    if ok:
        msg = f"{w} x {h} px, {kb:.0f} KB (limit {p.min_kb}–{p.max_kb} KB)"
    elif kb > p.max_kb:
        msg = f"Still {kb:.0f} KB at the lowest quality; the limit is {p.max_kb} KB."
    else:
        msg = f"Only {kb:.0f} KB at full quality; the portal asks for at least {p.min_kb} KB. Use a larger photo."
    return ResizeResult(data, w, h, kb, q, ok, msg)


def clean_signature(img: np.ndarray) -> np.ndarray:
    """White paper, dark ink: lifts the grey background of phone photos of signatures."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    bg = cv2.medianBlur(g, 31) if min(g.shape) > 40 else g
    norm = cv2.divide(g, bg, scale=255)
    norm = cv2.normalize(norm, None, 0, 255, cv2.NORM_MINMAX)
    norm[norm > 200] = 255
    return cv2.cvtColor(norm, cv2.COLOR_GRAY2BGR)


def safe_name(*parts: str) -> str:
    s = "_".join(p for p in parts if p)
    return "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in s).strip("-_") or "file"


def write(result: ResizeResult, folder: Path, name: str, fmt: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{name}.{fmt if fmt != 'jpeg' else 'jpg'}"
    out.write_bytes(result.data)
    return out
