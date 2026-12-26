"""Tone presets: one-tap corrections for ID cards and scanned copies, chosen before printing.

Every preset works on the full-resolution picture (nothing is scaled down), returns the same size
and keeps colour unless the preset is a greyscale or black-and-white one. `strength` blends the
correction with the picture it was given (1.0 = full preset, 0.0 = unchanged), so the counter can
soften a preset that goes too far.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    hint: str
    for_cards: bool = True
    for_pages: bool = True


PRESETS: tuple[Preset, ...] = (
    Preset("original", "Original", "No change"),
    Preset("standard", "Standard clean", "CopyDesk's usual clean-up: glare, contrast, sharpness", for_pages=False),
    Preset("auto", "Auto balance", "Fixes yellow or blue light and spreads the tones"),
    Preset("faded_card", "Faded card", "Old or faded CNIC: brighter, stronger colour, sharper print"),
    Preset("dark_photo", "Dark photo", "Phone photo taken in poor light"),
    Preset("remove_shadow", "Whiten paper", "Removes shadows and grey paper, keeps colour"),
    Preset("grey_clean", "Clean greyscale", "Even grey copy with a white background"),
    Preset("bw_text", "B&W photocopy", "Crisp black text on white, saves toner", for_cards=False),
    Preset("darken_text", "Darken light text", "Light pencil or faint print becomes readable"),
    Preset("vivid", "Vivid colour", "Stronger colour for photos and colour cards"),
)
BY_ID = {p.id: p for p in PRESETS}


def presets_for(kind: str = "card") -> list[Preset]:
    return [p for p in PRESETS if (p.for_cards if kind == "card" else p.for_pages)]


# ------------------------------------------------------------------ building blocks

def _bgr(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    return img


def white_balance(img: np.ndarray) -> np.ndarray:
    """Grey-world balance on the brighter half of the picture (paper and card background)."""
    f = img.astype(np.float32)
    lum = f.mean(axis=2)
    mask = lum >= np.percentile(lum, 50)
    if mask.sum() < 100:
        mask = np.ones_like(lum, bool)
    means = [f[..., c][mask].mean() for c in range(3)]
    grey = sum(means) / 3.0
    gains = [min(1.6, max(0.6, grey / max(m, 1.0))) for m in means]
    for c in range(3):
        f[..., c] *= gains[c]
    return np.clip(f, 0, 255).astype(np.uint8)


def stretch_levels(img: np.ndarray, low_pct: float = 0.5, high_pct: float = 99.5) -> np.ndarray:
    """Spread lightness between the darkest and brightest pixels, without changing colour."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l = lab[..., 0].astype(np.float32)
    lo, hi = np.percentile(l, low_pct), np.percentile(l, high_pct)
    if hi - lo < 10:
        return img
    lab[..., 0] = np.clip((l - lo) * 255.0 / (hi - lo), 0, 255).astype(np.uint8)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)


def clahe_l(img: np.ndarray, clip: float = 2.0) -> np.ndarray:
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    tiles = 8 if min(img.shape[:2]) > 300 else 4
    l = cv2.createCLAHE(clipLimit=clip, tileGridSize=(tiles, tiles)).apply(l)
    return cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)


def gamma(img: np.ndarray, g: float) -> np.ndarray:
    """g < 1 brightens the middle tones, g > 1 darkens them; black and white stay put."""
    lut = np.array([((i / 255.0) ** g) * 255 for i in range(256)], np.uint8)
    return cv2.LUT(img, lut)


def saturation(img: np.ndarray, factor: float) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[..., 1] = np.clip(hsv[..., 1] * factor, 0, 255)
    return cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)


def unsharp(img: np.ndarray, amount: float = 0.6, radius: float = 1.2) -> np.ndarray:
    blur = cv2.GaussianBlur(img, (0, 0), radius)
    return cv2.addWeighted(img, 1 + amount, blur, -amount, 0)


def _odd(n: int) -> int:
    n = max(3, int(n))
    return n if n % 2 else n + 1


def background(gray_or_bgr: np.ndarray) -> np.ndarray:
    """Estimate the paper (light, uneven) under the content: close away text, then blur.
    Worked out on a smaller copy (the paper changes slowly), then scaled back to full size."""
    h, w = gray_or_bgr.shape[:2]
    f = min(1.0, 1000 / max(h, w))
    small = cv2.resize(gray_or_bgr, (max(1, int(w * f)), max(1, int(h * f))), interpolation=cv2.INTER_AREA) \
        if f < 1 else gray_or_bgr
    k = _odd(min(small.shape[:2]) / 25)
    closed = cv2.morphologyEx(small, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    bg = cv2.medianBlur(closed, _odd(min(k, 99)))
    return cv2.resize(bg, (w, h), interpolation=cv2.INTER_LINEAR) if f < 1 else bg


def remove_shadow(img: np.ndarray) -> np.ndarray:
    out = np.empty_like(img)
    for c in range(3):
        ch = img[..., c]
        bg = background(ch)
        out[..., c] = cv2.divide(ch, np.maximum(bg, 1), scale=255)
    return out


# ------------------------------------------------------------------ presets

def _standard(img):
    from .cnic_copy.detect import enhance  # noqa: PLC0415 (avoid a cycle at import time)
    return enhance(img)


def _auto(img):
    return clahe_l(stretch_levels(white_balance(img)), 1.5)


def _faded(img):
    x = stretch_levels(white_balance(img), 1.0, 99.0)
    x = gamma(x, 0.85)
    x = saturation(x, 1.3)
    x = clahe_l(x, 2.5)
    return unsharp(x, 0.7)


def _dark(img):
    x = white_balance(img)
    x = gamma(x, 0.62)
    x = clahe_l(x, 2.0)
    x = cv2.bilateralFilter(x, 5, 25, 5)  # light noise clean-up that keeps edges
    return stretch_levels(x)


def _whiten(img):
    x = remove_shadow(img)
    return stretch_levels(x, 0.5, 99.0)


def _grey_clean(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.divide(g, np.maximum(background(g), 1), scale=255)
    lo, hi = np.percentile(g, 0.5), np.percentile(g, 99.0)
    if hi - lo >= 10:
        g = np.clip((g.astype(np.float32) - lo) * 255 / (hi - lo), 0, 255).astype(np.uint8)
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


def _bw(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.divide(g, np.maximum(background(g), 1), scale=255)
    block = _odd(min(g.shape[:2]) / 40)
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, block, 12)
    bw = cv2.medianBlur(bw, 3)  # drops single-pixel specks, keeps strokes
    return cv2.cvtColor(bw, cv2.COLOR_GRAY2BGR)


def _darken_text(img):
    x = remove_shadow(img)
    x = gamma(x, 1.8)
    return unsharp(x, 0.5)


def _vivid(img):
    x = stretch_levels(white_balance(img))
    x = saturation(x, 1.45)
    return unsharp(clahe_l(x, 1.8), 0.4)


_FUNCS = {
    "original": lambda img: img,
    "standard": _standard,
    "auto": _auto,
    "faded_card": _faded,
    "dark_photo": _dark,
    "remove_shadow": _whiten,
    "grey_clean": _grey_clean,
    "bw_text": _bw,
    "darken_text": _darken_text,
    "vivid": _vivid,
}


def apply(img: np.ndarray, preset: str = "original", strength: float = 1.0) -> np.ndarray:
    """Apply a preset at full resolution. Unknown preset ids fall back to the original."""
    if img is None:
        return img
    src = _bgr(img)
    fn = _FUNCS.get(preset)
    if fn is None or preset == "original" or strength <= 0:
        return src.copy()
    out = fn(src)
    s = min(1.0, float(strength))
    if s < 1.0:
        out = cv2.addWeighted(out, s, src, 1.0 - s, 0)
    return out


def preview(img: np.ndarray, preset: str, strength: float = 1.0, max_side: int = 320) -> np.ndarray:
    """Small, fast version for the picker's thumbnails."""
    src = _bgr(img)
    h, w = src.shape[:2]
    f = max_side / max(h, w)
    small = cv2.resize(src, (max(1, int(w * f)), max(1, int(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else src
    return apply(small, preset, strength)


def suggest(img: np.ndarray, kind: str = "card") -> str:
    """Pick a sensible starting preset from simple picture statistics."""
    src = _bgr(img)
    h, w = src.shape[:2]
    f = 400 / max(h, w)
    small = cv2.resize(src, (max(1, int(w * f)), max(1, int(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else src
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
    l = lab[..., 0].astype(np.float32)
    sat = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[..., 1].astype(np.float32)
    mean_l, spread = float(l.mean()), float(np.percentile(l, 95) - np.percentile(l, 5))
    cast = float(np.abs(lab[..., 1].astype(np.float32) - 128).mean() + np.abs(lab[..., 2].astype(np.float32) - 128).mean())
    if mean_l < 95:
        return "dark_photo"
    if kind == "page":
        if sat.mean() < 35:
            return "remove_shadow" if spread > 60 else "darken_text"
        return "auto"
    if spread < 110:
        return "faded_card"
    if cast > 18:
        return "auto"
    return "standard"
