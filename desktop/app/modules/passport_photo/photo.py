"""Passport photo desk: face guide, checks, white background, crop to spec, print sheets.

Face detection uses OpenCV's bundled Haar cascades (offline, CPU). Background replacement uses
GrabCut seeded from the face box. The plan's MediaPipe models can replace both later.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


@dataclass
class PhotoSpec:
    name: str
    width_mm: float
    height_mm: float
    face_min: float = 0.70
    face_max: float = 0.80
    sheets: tuple[int, ...] = (4, 6, 8, 12)


PASSPORT = PhotoSpec("Passport / visa 35 x 45 mm", 35, 45, 0.70, 0.80)


@dataclass
class FaceInfo:
    box: tuple[int, int, int, int] | None   # x, y, w, h of the face in the source
    eyes: list[tuple[int, int]] = field(default_factory=list)
    tilt_deg: float = 0.0
    warnings: list[str] = field(default_factory=list)


def _cascade(name: str) -> cv2.CascadeClassifier:
    path = Path(cv2.data.haarcascades) / name
    c = cv2.CascadeClassifier(str(path))
    if c.empty():
        raise RuntimeError(f"OpenCV face model missing: {name}")
    return c


_FACE = None
_EYES = None


def detect_face(img: np.ndarray) -> FaceInfo:
    global _FACE, _EYES
    _FACE = _FACE or _cascade("haarcascade_frontalface_default.xml")
    _EYES = _EYES or _cascade("haarcascade_eye.xml")
    gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    h, w = gray.shape
    min_side = max(40, int(min(h, w) * 0.12))
    faces = _FACE.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(min_side, min_side))
    info = FaceInfo(None)
    if len(faces) == 0:
        info.warnings.append("No face found. Ask the customer to face the camera, or import another photo.")
        return info
    faces = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)
    if len(faces) > 1 and faces[1][2] * faces[1][3] > 0.3 * faces[0][2] * faces[0][3]:
        info.warnings.append("More than one face in the picture. Only one person should be in the photo.")
    x, y, fw, fh = map(int, faces[0])
    info.box = (x, y, fw, fh)
    roi = gray[y:y + fh // 2 + fh // 8, x:x + fw]
    eyes = _EYES.detectMultiScale(roi, 1.1, 8, minSize=(fw // 10, fw // 10))
    eyes = sorted(eyes, key=lambda e: e[2] * e[3], reverse=True)[:2]
    centres = sorted([(x + ex + ew // 2, y + ey + eh // 2) for ex, ey, ew, eh in eyes])
    info.eyes = centres
    if len(centres) == 2:
        (x1, y1), (x2, y2) = centres
        info.tilt_deg = math.degrees(math.atan2(y2 - y1, x2 - x1))
        if abs(info.tilt_deg) > 4:
            info.warnings.append(f"Head is tilted by about {abs(info.tilt_deg):.0f}°. Ask for a straight head "
                                 f"or use Straighten.")
    elif len(centres) < 2:
        info.warnings.append("Eyes not clearly visible. Check for glasses glare, hair or a turned head.")
    face = gray[y:y + fh, x:x + fw].astype(np.float32)
    left, right = face[:, : fw // 2].mean(), face[:, fw // 2:].mean()
    if abs(left - right) / max(left, right, 1) > 0.22:
        info.warnings.append("One side of the face is darker. Move the light or the customer to remove shadows.")
    mean = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[y:y + fh, x:x + fw].mean()
    if mean < 70:
        info.warnings.append("Photo is too dark.")
    elif mean > 215:
        info.warnings.append("Photo is too bright.")
    if fh < 0.15 * h:
        info.warnings.append("Face is small in the picture; move the camera closer for a sharper photo.")
    return info


def straighten(img: np.ndarray, info: FaceInfo) -> tuple[np.ndarray, FaceInfo]:
    if not info.box or abs(info.tilt_deg) < 0.5:
        return img, info
    x, y, w, h = info.box
    m = cv2.getRotationMatrix2D((x + w / 2, y + h / 2), info.tilt_deg, 1.0)
    out = cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), flags=cv2.INTER_CUBIC,
                         borderMode=cv2.BORDER_REPLICATE)
    new = detect_face(out)
    return out, new if new.box else info


# Photo sizes asked for in Pakistan, beyond the ones in the catalog. Sizes vary by office: check the form.
EXTRA_SPECS = [
    PhotoSpec("Pakistani forms 1.5 x 2 in (38 x 51 mm)", 38, 51, 0.62, 0.78, (4, 6, 8, 12)),
    PhotoSpec("Pakistani forms 1 x 1.25 in (25 x 32 mm)", 25.4, 31.75, 0.62, 0.78, (8, 12, 16)),
    PhotoSpec("US visa 2 x 2 in (51 x 51 mm)", 51, 51, 0.50, 0.69, (2, 4, 6)),
    PhotoSpec("UAE / Gulf visa 43 x 55 mm", 43, 55, 0.70, 0.80, (2, 4, 6)),
    PhotoSpec("Saudi visa 40 x 60 mm", 40, 60, 0.60, 0.75, (2, 4, 6)),
    PhotoSpec("China visa 33 x 48 mm", 33, 48, 0.58, 0.69, (4, 6, 8)),
    PhotoSpec("Canada 50 x 70 mm", 50, 70, 0.44, 0.51, (2, 4)),
    PhotoSpec("Square for online forms 50 x 50 mm", 50, 50, 0.50, 0.69, (2, 4, 6)),
]

# Background colours for the photo. White is what most passport and visa offices want.
BACKGROUNDS = {
    "White": (255, 255, 255),
    "Off-white": (238, 242, 245),
    "Light blue": (240, 214, 170),
    "Sky blue": (235, 190, 120),
    "Royal blue": (160, 80, 20),
    "Light grey": (215, 215, 215),
    "Red": (40, 40, 200),
}
DRESSES = ["None", "Coat and tie", "Waistcoat and tie", "Shirt and tie"]


def person_mask(img: np.ndarray, info: FaceInfo, iterations: int = 5) -> np.ndarray | None:
    """0..1 float mask of the person (head, hair, neck, shoulders), from GrabCut seeded by the face."""
    h, w = img.shape[:2]
    if not info.box:
        return None
    x, y, fw, fh = info.box
    scale = 800.0 / max(h, w) if max(h, w) > 800 else 1.0
    small = cv2.resize(img, (int(w * scale), int(h * scale))) if scale != 1 else img
    sh, sw = small.shape[:2]
    mask = np.full((sh, sw), cv2.GC_PR_BGD, np.uint8)
    px0, px1 = int((x - fw * 1.2) * scale), int((x + fw * 2.2) * scale)
    py0 = int((y - fh * 0.65) * scale)
    mask[max(py0, 0):, max(px0, 0):min(px1, sw)] = cv2.GC_PR_FGD
    fx0, fy0 = int((x + fw * 0.2) * scale), int((y + fh * 0.1) * scale)
    fx1, fy1 = int((x + fw * 0.8) * scale), int((y + fh * 0.95) * scale)
    mask[fy0:fy1, fx0:fx1] = cv2.GC_FGD
    mask[min(fy1 + int(fh * 0.3 * scale), sh - 1):, int((x + fw * 0.3) * scale):int((x + fw * 0.7) * scale)] = cv2.GC_FGD
    b = max(2, int(0.02 * sw))
    mask[:b, :] = cv2.GC_BGD
    mask[:, :b] = np.where(mask[:, :b] == cv2.GC_FGD, cv2.GC_FGD, cv2.GC_BGD)
    mask[:, -b:] = np.where(mask[:, -b:] == cv2.GC_FGD, cv2.GC_FGD, cv2.GC_BGD)
    mask[:max(0, py0), :] = cv2.GC_BGD
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(small, mask, None, bgd, fgd, iterations, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return None
    fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(fg)
    if n > 1:
        # keep the face's blob and the biggest one (shoulders), drop specks in the background
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        keep = {big} | set(int(v) for v in np.unique(lab[fy0:fy1, fx0:fx1]) if v)
        fg = np.where(np.isin(lab, list(keep)), 255, 0).astype(np.uint8)
    # fill holes (eyes, buttons) and smooth the outline
    inv = cv2.bitwise_not(fg)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(inv)
    for i in range(1, n):
        x0, y0, ww, hh, area = stats[i]
        if x0 > 0 and y0 > 0 and x0 + ww < sw and y0 + hh < sh:
            fg[lab == i] = 255
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    m = cv2.resize(fg.astype(np.float32) / 255.0, (w, h), interpolation=cv2.INTER_LINEAR)
    # soft edge, a little wider for hair
    return cv2.GaussianBlur(m, (0, 0), max(1.0, w / 700))


def replace_background(img: np.ndarray, info: FaceInfo, colour: tuple[int, int, int] = (255, 255, 255),
                       mask: np.ndarray | None = None) -> np.ndarray:
    """The person on a plain background of the chosen colour (BGR)."""
    m = mask if mask is not None else person_mask(img, info)
    if m is None:
        return img
    bg = np.empty_like(img)
    bg[:] = colour
    m3 = m[..., None]
    return (img.astype(np.float32) * m3 + bg.astype(np.float32) * (1 - m3)).clip(0, 255).astype(np.uint8)


def add_dress(img: np.ndarray, info: FaceInfo, style: str, mask: np.ndarray | None = None) -> np.ndarray:
    """Draws a plain formal dress (coat or waistcoat, white shirt collar and a tie) over the shoulders,
    under the chin. Drawn shapes, not a photo: fine for school and job forms; offices that check
    passports and visas may refuse an edited photo."""
    if style == "None" or not info.box:
        return img
    out = img.copy()
    h, w = out.shape[:2]
    x, y, fw, fh = info.box
    cx = x + fw / 2
    chin = y + fh * 1.02
    neck_w = fw * 0.46
    shoulder_y = chin + fh * 0.42
    half = fw * 1.35
    dark = (40, 34, 30) if style == "Coat and tie" else (55, 50, 48)
    canvas_ = np.zeros((h, w), np.uint8)
    body = np.array([[cx - neck_w / 2, chin - fh * 0.02], [cx + neck_w / 2, chin - fh * 0.02],
                     [cx + half * 0.55, shoulder_y - fh * 0.08], [cx + half, shoulder_y + fh * 0.12],
                     [cx + half * 1.1, h + 10], [cx - half * 1.1, h + 10],
                     [cx - half, shoulder_y + fh * 0.12], [cx - half * 0.55, shoulder_y - fh * 0.08]], np.int32)
    cv2.fillPoly(canvas_, [body], 255, lineType=cv2.LINE_AA)
    # keep the face and the neck where the person is: only the clothes area below the chin changes
    clothes = canvas_.astype(np.float32) / 255.0
    clothes[: int(chin), :] = 0
    layer = out.copy()
    if style == "Shirt and tie":
        layer[:] = (250, 250, 250)
    else:
        layer[:] = dark
    # white shirt V and collar
    v_depth = shoulder_y + fh * (0.95 if style != "Shirt and tie" else 1.6)
    shirt = np.array([[cx - neck_w * 0.62, chin], [cx + neck_w * 0.62, chin], [cx + neck_w * 0.2, v_depth], [cx - neck_w * 0.2, v_depth]], np.int32)
    cv2.fillPoly(layer, [shirt], (250, 250, 250), lineType=cv2.LINE_AA)
    collar_l = np.array([[cx - neck_w * 0.62, chin - fh * 0.04], [cx - neck_w * 0.05, chin + fh * 0.22], [cx - neck_w * 0.5, chin + fh * 0.28]], np.int32)
    collar_r = np.array([[cx + neck_w * 0.62, chin - fh * 0.04], [cx + neck_w * 0.05, chin + fh * 0.22], [cx + neck_w * 0.5, chin + fh * 0.28]], np.int32)
    for c in (collar_l, collar_r):
        cv2.fillPoly(layer, [c], (255, 255, 255), lineType=cv2.LINE_AA)
        cv2.polylines(layer, [c], True, (200, 200, 200), 1, cv2.LINE_AA)
    # tie: knot and blade
    tie = (60, 30, 120)
    knot = np.array([[cx - neck_w * 0.12, chin + fh * 0.12], [cx + neck_w * 0.12, chin + fh * 0.12], [cx + neck_w * 0.08, chin + fh * 0.26], [cx - neck_w * 0.08, chin + fh * 0.26]], np.int32)
    blade = np.array([[cx - neck_w * 0.08, chin + fh * 0.26], [cx + neck_w * 0.08, chin + fh * 0.26], [cx + neck_w * 0.17, v_depth], [cx, v_depth + fh * 0.12], [cx - neck_w * 0.17, v_depth]], np.int32)
    cv2.fillPoly(layer, [knot], tie, lineType=cv2.LINE_AA)
    cv2.fillPoly(layer, [blade], tie, lineType=cv2.LINE_AA)
    if style == "Coat and tie":
        # lapels
        for sgn in (-1, 1):
            lap = np.array([[cx + sgn * neck_w * 0.62, chin + fh * 0.05], [cx + sgn * neck_w * 0.2, v_depth], [cx + sgn * neck_w * 0.95, shoulder_y + fh * 0.2]], np.int32)
            cv2.fillPoly(layer, [lap], (30, 26, 24), lineType=cv2.LINE_AA)
    if style == "Waistcoat and tie":
        # shirt sleeves at the shoulders, waistcoat in the middle
        for sgn in (-1, 1):
            sleeve = np.array([[cx + sgn * neck_w * 0.62, chin], [cx + sgn * half * 0.55, shoulder_y - fh * 0.08], [cx + sgn * half, shoulder_y + fh * 0.12],
                               [cx + sgn * half * 1.1, h + 10], [cx + sgn * half * 0.62, h + 10], [cx + sgn * neck_w * 0.9, shoulder_y + fh * 0.3]], np.int32)
            cv2.fillPoly(layer, [sleeve], (245, 245, 245), lineType=cv2.LINE_AA)
    a = cv2.GaussianBlur(clothes, (0, 0), 1.2)[..., None]
    return (out.astype(np.float32) * (1 - a) + layer.astype(np.float32) * a).clip(0, 255).astype(np.uint8)


def white_background(img: np.ndarray, info: FaceInfo, iterations: int = 4) -> np.ndarray:
    """Replace the background with white using GrabCut seeded from the face position."""
    h, w = img.shape[:2]
    if not info.box:
        return img
    x, y, fw, fh = info.box
    scale = 640.0 / max(h, w) if max(h, w) > 640 else 1.0
    small = cv2.resize(img, (int(w * scale), int(h * scale))) if scale != 1 else img
    sh, sw = small.shape[:2]
    mask = np.full((sh, sw), cv2.GC_PR_BGD, np.uint8)
    # Person: head and shoulders region is probably foreground.
    px0, px1 = int((x - fw * 1.1) * scale), int((x + fw * 2.1) * scale)
    py0 = int((y - fh * 0.6) * scale)
    mask[max(py0, 0):, max(px0, 0):min(px1, sw)] = cv2.GC_PR_FGD
    # Face itself is surely foreground.
    fx0, fy0 = int((x + fw * 0.2) * scale), int((y + fh * 0.15) * scale)
    fx1, fy1 = int((x + fw * 0.8) * scale), int((y + fh * 0.95) * scale)
    mask[fy0:fy1, fx0:fx1] = cv2.GC_FGD
    # Neck/chest below the face.
    mask[min(fy1 + int(fh * 0.3 * scale), sh - 1):, int((x + fw * 0.3) * scale):int((x + fw * 0.7) * scale)] = cv2.GC_FGD
    # Top corners and image border are surely background.
    b = max(2, int(0.02 * sw))
    mask[:b, :] = cv2.GC_BGD
    mask[:, :b] = np.where(mask[:, :b] == cv2.GC_FGD, cv2.GC_FGD, cv2.GC_BGD)
    mask[:, -b:] = np.where(mask[:, -b:] == cv2.GC_FGD, cv2.GC_FGD, cv2.GC_BGD)
    top_bg = max(0, py0)
    mask[:top_bg, :] = cv2.GC_BGD
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(small, mask, None, bgd, fgd, iterations, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return img
    fg = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 1.0, 0.0).astype(np.float32)
    # keep the largest connected blob (the person)
    n, lab, stats, _ = cv2.connectedComponentsWithStats((fg > 0).astype(np.uint8))
    if n > 1:
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        fg = (lab == big).astype(np.float32)
    fg = cv2.resize(fg, (w, h), interpolation=cv2.INTER_LINEAR)
    fg = cv2.GaussianBlur(fg, (0, 0), max(1.0, w / 600))[..., None]
    white = np.full_like(img, 255)
    return (img.astype(np.float32) * fg + white.astype(np.float32) * (1 - fg)).clip(0, 255).astype(np.uint8)


def crop_to_spec(img: np.ndarray, info: FaceInfo, spec: PhotoSpec, dpi: int = 300,
                 nudge_x: float = 0.0, nudge_y: float = 0.0, zoom: float = 1.0) -> np.ndarray:
    """Crop so the head (crown to chin) fills the middle of the spec's face range.

    Haar's box runs roughly from the eyebrows to the chin; the full head is about 1.45 x its
    height with the crown about 0.45 box-heights above the box top.
    """
    out_w = int(round(spec.width_mm / 25.4 * dpi))
    out_h = int(round(spec.height_mm / 25.4 * dpi))
    h, w = img.shape[:2]
    if info.box:
        x, y, fw, fh = info.box
        head_h = fh * 1.45
        crown = y - fh * 0.45
        ratio = spec.face_min + 0.35 * (spec.face_max - spec.face_min)  # leave a little headroom
        crop_h = head_h / ratio / zoom
        crop_w = crop_h * spec.width_mm / spec.height_mm
        top = crown - (crop_h - head_h) * 0.42 + nudge_y * crop_h
        cx = x + fw / 2 + nudge_x * crop_w
    else:
        crop_h = min(h, w * spec.height_mm / spec.width_mm) / zoom
        crop_w = crop_h * spec.width_mm / spec.height_mm
        top, cx = (h - crop_h) / 2 + nudge_y * crop_h, w / 2 + nudge_x * crop_w
    left = cx - crop_w / 2
    src = np.array([[left, top], [left + crop_w, top], [left + crop_w, top + crop_h]], np.float32)
    dst = np.array([[0, 0], [out_w, 0], [out_w, out_h]], np.float32)
    m = cv2.getAffineTransform(src, dst)
    return cv2.warpAffine(img, m, (out_w, out_h), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=(255, 255, 255))


def face_ratio_in(cropped: np.ndarray) -> float | None:
    info = detect_face(cropped)
    if not info.box:
        return None
    return info.box[3] * 1.45 / cropped.shape[0]


def guide_overlay(img: np.ndarray, info: FaceInfo, spec: PhotoSpec) -> np.ndarray:
    """Draw the face box and the 70–80 % head band on a copy of the live picture."""
    out = img.copy()
    if not info.box:
        return out
    x, y, fw, fh = info.box
    ok = not info.warnings
    col = (76, 138, 30) if ok else (0, 119, 199)
    cv2.rectangle(out, (x, int(y - fh * 0.45)), (x + fw, y + fh), col, 2)
    head_h = fh * 1.45
    for r in (spec.face_min, spec.face_max):
        crop_h = head_h / r
        crop_w = crop_h * spec.width_mm / spec.height_mm
        top = (y - fh * 0.45) - (crop_h - head_h) * 0.42
        cx = x + fw / 2
        cv2.rectangle(out, (int(cx - crop_w / 2), int(top)), (int(cx + crop_w / 2), int(top + crop_h)),
                      (168, 71, 36), 1)
    for ex, ey in info.eyes:
        cv2.circle(out, (ex, ey), 4, col, -1)
    return out


# ------------------------------------------------------------------ sheets

PAPERS = {"4x6 photo paper": (101.6, 152.4), "A4": (210.0, 297.0), "5x7 photo paper": (127.0, 177.8)}


def sheet_positions(n: int, spec: PhotoSpec, paper=(101.6, 152.4), gap: float = 2.0,
                    margin: float = 4.0) -> list[tuple[float, float]]:
    pw, ph = paper
    w, h = spec.width_mm, spec.height_mm
    best = None
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        tw, th = cols * w + (cols - 1) * gap, rows * h + (rows - 1) * gap
        if tw <= pw - 2 * margin and th <= ph - 2 * margin:
            waste = abs((pw - tw) - (ph - th))
            if best is None or waste < best[0]:
                best = (waste, cols, rows, tw, th)
    if best is None:
        raise ValueError(f"{n} photos of {w} x {h} mm do not fit on this paper")
    _, cols, rows, tw, th = best
    x0, y0 = (pw - tw) / 2, (ph - th) / 2
    return [(x0 + (i % cols) * (w + gap), y0 + (i // cols) * (h + gap)) for i in range(n)]


def counts_that_fit(spec: PhotoSpec, paper) -> list[int]:
    out = []
    for n in spec.sheets:
        try:
            sheet_positions(n, spec, paper)
            out.append(n)
        except ValueError:
            pass
    return out


def sheet_pdf(photo: np.ndarray, spec: PhotoSpec, n: int, out: Path, paper=(101.6, 152.4)) -> Path:
    pw, ph = paper
    c = canvas.Canvas(str(out), pagesize=(pw * mm, ph * mm))
    ok, buf = cv2.imencode(".png", photo)
    r = ImageReader(io.BytesIO(buf.tobytes()))
    c.setLineWidth(0.2)
    c.setStrokeGray(0.6)
    for x, y in sheet_positions(n, spec, paper):
        X, Y = x * mm, (ph - y - spec.height_mm) * mm
        c.drawImage(r, X, Y, spec.width_mm * mm, spec.height_mm * mm)
        c.rect(X, Y, spec.width_mm * mm, spec.height_mm * mm)  # cut guide
    c.showPage()
    c.save()
    return out


def sheet_image(photo: np.ndarray, spec: PhotoSpec, n: int, paper=(101.6, 152.4), dpi: int = 300) -> np.ndarray:
    pw, ph = paper
    W, H = int(pw / 25.4 * dpi), int(ph / 25.4 * dpi)
    sheet = np.full((H, W, 3), 255, np.uint8)
    pw_px, ph_px = int(spec.width_mm / 25.4 * dpi), int(spec.height_mm / 25.4 * dpi)
    tile = cv2.resize(photo, (pw_px, ph_px), interpolation=cv2.INTER_AREA)
    for x, y in sheet_positions(n, spec, paper):
        X, Y = int(x / 25.4 * dpi), int(y / 25.4 * dpi)
        sheet[Y:Y + ph_px, X:X + pw_px] = tile
        cv2.rectangle(sheet, (X, Y), (X + pw_px - 1, Y + ph_px - 1), (170, 170, 170), 1)
    return sheet
