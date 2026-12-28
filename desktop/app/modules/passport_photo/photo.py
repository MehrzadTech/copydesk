"""Passport photo desk: face guide, checks, plain background, crop to spec, print sheets.

Three small models that ship with the app (assets/models) do the work offline on the CPU, in milliseconds:
YuNet finds the face, MediaPipe's face mesh finds the eyes, and its selfie model separates the person from
the background.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ... import config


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
    box: tuple[int, int, int, int] | None   # x, y, w, h: forehead to chin, in the source
    eyes: list[tuple[int, int]] = field(default_factory=list)
    tilt_deg: float = 0.0
    warnings: list[str] = field(default_factory=list)
    crown: float | None = None              # y of the top of the head, once the person mask is known

    @property
    def head(self) -> tuple[float, float]:
        """Top of the head and chin (y)."""
        _, y, _, h = self.box
        return (y - 0.2 * h if self.crown is None else self.crown), y + h


_FACE = None
_MESH = None
_PERSON = None


def _model(name: str) -> np.ndarray:
    path = config.assets_dir() / "models" / name
    if not path.exists():
        raise RuntimeError(f"A CopyDesk file is missing: {name}. Install CopyDesk again.")
    return np.fromfile(str(path), np.uint8)   # read here: OpenCV can't open non-English Windows paths


def detect_face(img: np.ndarray) -> FaceInfo:
    global _FACE
    if _FACE is None:
        _FACE = cv2.FaceDetectorYN.create("onnx", _model("face_detection_yunet_2023mar.onnx"),
                                          np.empty(0, np.uint8), (320, 320), 0.7)
    h, w = img.shape[:2]
    f = min(1.0, 640 / max(h, w))
    small = cv2.resize(img, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else img
    _FACE.setInputSize((small.shape[1], small.shape[0]))
    faces = _FACE.detect(small)[1]
    info = FaceInfo(None)
    if faces is None or len(faces) == 0:
        info.warnings.append("No face found. Ask the customer to face the camera, or import another photo.")
        return info
    faces = sorted(faces, key=lambda r: r[2] * r[3], reverse=True)
    if len(faces) > 1 and faces[1][2] * faces[1][3] > 0.3 * faces[0][2] * faces[0][3]:
        info.warnings.append("More than one face in the picture. Only one person should be in the photo.")
    x, y, fw, fh = (int(round(float(v) / f)) for v in faces[0][:4])
    info.box = (x, y, fw, fh)
    (x1, y1), (x2, y2) = _eyes(img, info.box)
    info.eyes = [(round(x1), round(y1)), (round(x2), round(y2))]
    info.tilt_deg = math.degrees(math.atan2(y2 - y1, x2 - x1))
    if abs(info.tilt_deg) > 4:
        info.warnings.append(f"Head is tilted by about {abs(info.tilt_deg):.0f}°. Ask for a straight head "
                             f"or use Straighten.")
    if x2 - x1 < 0.3 * fw:
        info.warnings.append("The head is turned to one side. Ask the customer to look straight at the camera.")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    face = cv2.equalizeHist(gray)[max(0, y):y + fh, max(0, x):x + fw].astype(np.float32)
    half = face.shape[1] // 2
    left, right = face[:, :half].mean(), face[:, half:].mean()
    if abs(left - right) / max(left, right, 1) > 0.22:
        info.warnings.append("One side of the face is darker. Move the light or the customer to remove shadows.")
    mean = gray[max(0, y):y + fh, max(0, x):x + fw].mean()
    if mean < 70:
        info.warnings.append("Photo is too dark.")
    elif mean > 215:
        info.warnings.append("Photo is too bright.")
    if fh < 200:   # printed at 300 dpi a passport head needs about 390 pixels
        info.warnings.append("Face is small in the picture; move the camera closer for a sharper photo.")
    if y < 0.12 * fh:
        info.warnings.append("The top of the head is cut off. Leave some space above the head.")
    return info


def _eyes(img: np.ndarray, box: tuple[int, int, int, int]) -> list[tuple[float, float]]:
    """Centres of the two eyes. Looks twice: the second time with the head already upright, because the mesh
    reads a tilted head as less tilted than it is."""
    global _MESH
    if _MESH is None:
        _MESH = cv2.dnn.readNetFromTFLite(_model("face_landmark.tflite"))
    x, y, w, h = box
    n, side, turn = 192, h * 1.5, 0.0
    big = cut(img, x + w / 2 - side, y + h / 2 - side, 2 * side, 2 * side, (2 * n, 2 * n))   # room to turn in
    for _ in range(2):
        m = cv2.getRotationMatrix2D((n, n), turn, 1.0)
        m[:, 2] -= n / 2
        face = cv2.warpAffine(big, m, (n, n), borderMode=cv2.BORDER_REPLICATE)
        _MESH.setInput(cv2.dnn.blobFromImage(face, 1 / 255.0, (n, n), swapRB=True))
        pts = next(o for o in _MESH.forward(_MESH.getUnconnectedOutLayersNames()) if o.size == 468 * 3)
        pts = pts.reshape(468, 3)[:, :2]
        eyes = np.array([pts[[33, 133]].mean(axis=0), pts[[362, 263]].mean(axis=0)])   # the corners of each eye
        dx, dy = eyes[1] - eyes[0]
        turn += math.degrees(math.atan2(dy, dx))
    back = cv2.transform(eyes[None].astype(np.float64), cv2.invertAffineTransform(m))[0]
    return [(x + w / 2 + (px - n) * side / n, y + h / 2 + (py - n) * side / n) for px, py in back]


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


def person_mask(img: np.ndarray, info: FaceInfo) -> np.ndarray | None:
    """0..1 float mask of the person (head, hair, neck, shoulders). Also sets info.crown."""
    global _PERSON
    if not info.box:
        return None
    if _PERSON is None:
        _PERSON = cv2.dnn.readNetFromTFLite(_model("selfie_segmentation.tflite"))
    h, w = img.shape[:2]
    x, y, fw, fh = info.box
    # The model sees a square around the head and shoulders; anything outside the picture is background.
    side = int(fh * 3.6)
    left, top = int(x + fw / 2 - side / 2), int(y - fh)
    n = 512
    to_n = np.array([[n / side, 0, -left * n / side], [0, n / side, -top * n / side]], np.float32)
    part = cut(img, left, top, side, side, (n, n))
    small = cv2.resize(part, (256, 256), interpolation=cv2.INTER_AREA)
    _PERSON.setInput(cv2.dnn.blobFromImage(small, 1 / 255.0, (256, 256), swapRB=True))
    m = np.squeeze(_PERSON.forward()).astype(np.float32)
    m = cv2.resize(m, (n, n), interpolation=cv2.INTER_LINEAR)
    m = _follow_edges(part, m)
    keep = (m > 0.5).astype(np.uint8)
    cnt, lab, stats, _ = cv2.connectedComponentsWithStats(keep)
    if cnt > 2:   # only the person, no specks or people behind
        cx, cy = int((x + fw / 2 - left) * n / side), int((y + fh / 2 - top) * n / side)
        own = lab[cy, cx] or 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        m *= cv2.dilate((lab == own).astype(np.uint8), np.ones((9, 9), np.uint8))
    rows = np.flatnonzero((m[:, int(n / 2 - 0.2 * fw * n / side):int(n / 2 + 0.2 * fw * n / side) + 1] > 0.5).any(axis=1))
    if len(rows):   # high hair, a cap or a turban does not count as the head
        info.crown = float(np.clip(top + rows[0] * side / n, y - 0.42 * fh, y - 0.05 * fh))
    return cv2.warpAffine(m, cv2.invertAffineTransform(to_n), (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)


def _follow_edges(img: np.ndarray, m: np.ndarray, r: int = 7, eps: float = 1e-4) -> np.ndarray:
    """Guided filter: moves the model's soft outline onto the real edge of the hair and clothes."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0

    def box(a):
        return cv2.blur(a, (2 * r + 1, 2 * r + 1))
    mg, mm_ = box(g), box(m)
    a = (box(g * m) - mg * mm_) / (box(g * g) - mg * mg + eps)
    b = mm_ - a * mg
    out = box(a) * g + box(b)
    # sure parts stay sure; a slightly steeper edge leaves no halo of the old background
    out = np.where(m > 0.97, 1.0, np.where(m < 0.03, 0.0, out))
    return np.clip((out - 0.35) / 0.55, 0, 1).astype(np.float32)


def on_background(img: np.ndarray, mask: np.ndarray, colour: tuple[int, int, int]) -> np.ndarray:
    """The person on a plain background of the chosen colour (BGR)."""
    m = mask[..., None]
    return (img * m + np.array(colour, np.float32) * (1 - m)).clip(0, 255).astype(np.uint8)


def add_dress(img: np.ndarray, info: FaceInfo, style: str, mask: np.ndarray | None = None) -> np.ndarray:
    """Draws a plain formal dress (coat or waistcoat, white shirt collar and a tie) over the shoulders,
    under the chin. Drawn shapes, not a photo: fine for school and job forms; offices that check
    passports and visas may refuse an edited photo."""
    if style == "None" or not info.box:
        return img
    h, w = img.shape[:2]
    x, y, bw, bh = info.box
    fw = fh = bh * 0.92
    cx, chin = x + bw / 2, y + bh * 1.04
    neck_w, half, shoulder_y = fw * 0.56, fw * 1.35, chin + fh * 0.42

    def shape(*pts):
        return np.array(pts, np.float32).round().astype(np.int32)

    region = np.zeros((h, w), np.uint8)
    cv2.fillPoly(region, [shape(
        (cx - neck_w * 0.62, chin), (cx + neck_w * 0.62, chin),
        (cx + half * 0.62, shoulder_y - fh * 0.1), (cx + half, shoulder_y + fh * 0.12), (cx + half * 1.1, h + 10),
        (cx - half * 1.1, h + 10), (cx - half, shoulder_y + fh * 0.12), (cx - half * 0.62, shoulder_y - fh * 0.1))], 255)
    if mask is not None:   # the customer's own clothes must not show beside the drawn ones
        own = (mask > 0.3).astype(np.uint8) * 255
        yy = np.arange(h, dtype=np.float32)[:, None]
        xx = np.abs(np.arange(w, dtype=np.float32)[None, :] - cx)
        slope = chin + (xx - neck_w * 0.62) * 0.15
        own[(yy < slope) | (xx < neck_w * 0.62)] = 0
        region = np.maximum(region, cv2.dilate(own, np.ones((5, 5), np.uint8)) * (yy >= chin))
    layer = np.empty_like(img)
    white, dark = (248, 248, 248), (40, 34, 30) if style == "Coat and tie" else (75, 62, 52)
    layer[:] = white if style == "Shirt and tie" else dark
    line = max(1, round(fh / 220))

    def fill(colour, *pts, edge=None):
        cv2.fillPoly(layer, [shape(*pts)], colour, lineType=cv2.LINE_AA)
        if edge:
            cv2.polylines(layer, [shape(*pts)], True, edge, line, cv2.LINE_AA)

    deep = shoulder_y + fh * (0.95 if style != "Shirt and tie" else 1.6)
    if style == "Waistcoat and tie":   # shirt sleeves outside, waistcoat in the middle
        for s in (-1, 1):
            fill(white, (cx + s * neck_w * 0.62, chin), (cx + s * w, chin), (cx + s * w, h + 10),
                 (cx + s * half * 0.62, h + 10), (cx + s * neck_w * 1.0, shoulder_y + fh * 0.1), edge=(205, 205, 205))
    fill(white, (cx - neck_w * 0.62, chin), (cx + neck_w * 0.62, chin), (cx + neck_w * 0.2, deep), (cx - neck_w * 0.2, deep))
    if style == "Coat and tie":
        for s in (-1, 1):
            fill((58, 50, 45), (cx + s * neck_w * 0.62, chin + fh * 0.03), (cx + s * neck_w * 0.2, deep),
                 (cx + s * neck_w * 1.05, shoulder_y + fh * 0.2), edge=(25, 21, 19))
    tie, tie_edge = (60, 30, 120), (40, 18, 85)
    top = chin + fh * 0.13
    fill(tie, (cx - neck_w * 0.08, top + fh * 0.13), (cx + neck_w * 0.08, top + fh * 0.13), (cx + neck_w * 0.17, deep),
         (cx, deep + fh * 0.12), (cx - neck_w * 0.17, deep), edge=tie_edge)
    fill(tie, (cx - neck_w * 0.13, top), (cx + neck_w * 0.13, top), (cx + neck_w * 0.08, top + fh * 0.14),
         (cx - neck_w * 0.08, top + fh * 0.14), edge=tie_edge)
    # the open collar shows the neck between its two wings
    neck = np.zeros((h, w), np.uint8)
    cv2.fillPoly(neck, [shape((cx - neck_w * 0.5, chin - 2), (cx + neck_w * 0.5, chin - 2), (cx, top + fh * 0.03))], 255,
                 lineType=cv2.LINE_AA)
    for s in (-1, 1):
        fill((255, 255, 255), (cx + s * neck_w * 0.62, chin - fh * 0.02), (cx + s * neck_w * 0.5, chin), (cx, top),
             (cx + s * neck_w * 0.36, top + fh * 0.17), edge=(195, 195, 195))
    region = np.where(neck > 0, np.minimum(region, 255 - neck), region)
    a = cv2.GaussianBlur(region.astype(np.float32) / 255.0, (0, 0), max(0.8, fh / 350))[..., None]
    return (img * (1 - a) + layer * a).clip(0, 255).astype(np.uint8)


def crop_box(size: tuple[int, int], info: FaceInfo, spec: PhotoSpec, nudge_x: float = 0.0, nudge_y: float = 0.0,
             zoom: float = 1.0) -> tuple[float, float, float, float]:
    """left, top, width, height of the photo in a source of size (height, width), so that crown to chin
    sits inside the spec's range."""
    h, w = size
    if info.box:
        x, _, fw, _ = info.box
        crown, chin = info.head
        ratio = spec.face_min + 0.35 * (spec.face_max - spec.face_min)  # leave a little headroom
        crop_h = (chin - crown) / ratio / zoom
        crop_w = crop_h * spec.width_mm / spec.height_mm
        middle = crown + (chin - crown) / 2   # zoom about the head, with a bit more room below it than above
        top = middle - crop_h * (0.42 + 0.16 * ratio / 2) + nudge_y * crop_h
        cx = x + fw / 2 + nudge_x * crop_w
    else:
        crop_h = min(h, w * spec.height_mm / spec.width_mm) / zoom
        crop_w = crop_h * spec.width_mm / spec.height_mm
        top, cx = (h - crop_h) / 2 + nudge_y * crop_h, w / 2 + nudge_x * crop_w
    return cx - crop_w / 2, top, crop_w, crop_h


def cut(img: np.ndarray, left: float, top: float, cw: float, ch: float, out: tuple[int, int]) -> np.ndarray:
    """That part of the picture at the out size (w, h). Averages when shrinking, so big phone photos stay
    clean; past the edge of the picture its last pixels continue."""
    f = min(1.0, max(out[0] / cw, out[1] / ch))
    if f < 1:   # shrink only the part that is used, then place it exactly
        h, w = img.shape[:2]
        x0, y0 = max(0, min(w - 1, int(left) - 4)), max(0, min(h - 1, int(top) - 4))
        x1, y1 = min(w, max(x0 + 1, int(left + cw) + 5)), min(h, max(y0 + 1, int(top + ch) + 5))
        part = img[y0:y1, x0:x1]
        small = cv2.resize(part, (max(1, round(part.shape[1] * f)), max(1, round(part.shape[0] * f))), interpolation=cv2.INTER_AREA)
        fx, fy = small.shape[1] / part.shape[1], small.shape[0] / part.shape[0]
        img, left, top, cw, ch = small, (left - x0) * fx, (top - y0) * fy, cw * fx, ch * fy
    sx, sy = out[0] / cw, out[1] / ch
    m = np.array([[sx, 0, -left * sx], [0, sy, -top * sy]], np.float32)
    return cv2.warpAffine(img, m, out, flags=cv2.INTER_CUBIC if img.ndim == 3 else cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)


def crop_to_spec(img: np.ndarray, info: FaceInfo, spec: PhotoSpec, dpi: int = 300, nudge_x: float = 0.0,
                 nudge_y: float = 0.0, zoom: float = 1.0, mask: np.ndarray | None = None,
                 colour: tuple[int, int, int] | None = None, dress: str = "None") -> np.ndarray:
    """The finished photo: cropped to the spec's size, then background and dress at print quality."""
    out = int(round(spec.width_mm / 25.4 * dpi)), int(round(spec.height_mm / 25.4 * dpi))
    left, top, cw, ch = crop_box(img.shape[:2], info, spec, nudge_x, nudge_y, zoom)
    pic = cut(img, left, top, cw, ch, out)
    m = cut(mask, left, top, cw, ch, out) if mask is not None else None
    if m is not None and colour is not None:
        pic = on_background(pic, m, colour)
    if dress != "None" and info.box:
        s = out[1] / ch
        x, y, fw, fh = info.box
        here = replace(info, box=(round((x - left) * s), round((y - top) * s), round(fw * s), round(fh * s)))
        pic = add_dress(pic, here, dress, m)
    return pic


def head_ratio(info: FaceInfo, spec: PhotoSpec, zoom: float = 1.0) -> float | None:
    """Share of the photo's height that the head fills, crown to chin."""
    if not info.box:
        return None
    crown, chin = info.head
    return (chin - crown) / crop_box((0, 0), info, spec, zoom=zoom)[3]


def guide_overlay(img: np.ndarray, info: FaceInfo, spec: PhotoSpec) -> np.ndarray:
    """Draw the head and the smallest and largest allowed photo frame on a copy of the picture."""
    out = img.copy()
    if not info.box:
        return out
    x, _, fw, fh = info.box
    crown, chin = info.head
    ok = not info.warnings
    col = (76, 138, 30) if ok else (0, 119, 199)
    line = max(1, round(max(img.shape[:2]) / 520))   # still visible when a big photo is shown small
    cv2.rectangle(out, (x, int(crown)), (x + fw, int(chin)), col, 2 * line)
    normal = head_ratio(info, spec)
    for r in (spec.face_min, spec.face_max):
        l, t, w, h = crop_box(img.shape[:2], info, spec, zoom=r / normal)
        cv2.rectangle(out, (int(l), int(t)), (int(l + w), int(t + h)), (168, 71, 36), line)
    for ex, ey in info.eyes:
        cv2.circle(out, (ex, ey), 3 * line, col, -1)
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
