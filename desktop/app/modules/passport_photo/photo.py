"""Passport photo desk: face guide, checks, plain background, crop to spec, print sheets.

Four models that ship with the app (assets/models) do the work offline on the CPU, in a fraction of a second:
YuNet finds the face, MediaPipe's face mesh finds the eyes and lips, and its two selfie models separate the
person from the background and tell hair, skin and clothes apart. The dresses are cut from official portraits
in the public domain (assets/dress).
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field, replace
from functools import lru_cache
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
    background: str = ""   # the colour this office asks for, chosen by itself with the size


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


SHADE = "One side of the face is darker. Move the light or the customer to remove shadows."
SHADE_FIXED = "One side of the face was darker; Improve light has evened it. Check it, or take the photo again."

_FACE = None
_MESH = None
_PERSON = None
_PARTS = None


def _model(name: str) -> np.ndarray:
    return _asset("models", name)


def _asset(folder: str, name: str) -> np.ndarray:
    path = config.assets_dir() / folder / name
    if not path.exists():
        raise RuntimeError(f"A CopyDesk file is missing: {name}. Install CopyDesk again.")
    return np.fromfile(str(path), np.uint8)   # read here: OpenCV can't open non-English Windows paths


def _faces(img: np.ndarray) -> tuple[np.ndarray, float]:
    """YuNet's faces, the biggest first, and the scale they were found at. The last column is how sure it is."""
    global _FACE
    if _FACE is None:
        _FACE = cv2.FaceDetectorYN.create("onnx", _model("face_detection_yunet_2023mar.onnx"),
                                          np.empty(0, np.uint8), (320, 320), 0.7)
    h, w = img.shape[:2]
    f = min(1.0, 640 / max(h, w))
    small = cv2.resize(img, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else img
    _FACE.setInputSize((small.shape[1], small.shape[0]))
    faces = _FACE.detect(small)[1]
    if faces is None:
        faces = np.empty((0, 15), np.float32)
    return faces[np.argsort(-faces[:, 2] * faces[:, 3])], f


def detect_face(img: np.ndarray) -> FaceInfo:
    faces, f = _faces(img)
    info = FaceInfo(None)
    if len(faces) == 0:
        info.warnings.append("No face found. Ask the customer to face the camera, or import another photo.")
        return info
    if len(faces) > 1 and faces[1][2] * faces[1][3] > 0.3 * faces[0][2] * faces[0][3]:
        info.warnings.append("More than one face in the picture. Only one person should be in the photo.")
    x, y, fw, fh = (int(round(float(v) / f)) for v in faces[0][:4])
    info.box = (x, y, fw, fh)
    ((x1, y1), (x2, y2)), lips = _eyes(img, info.box)
    info.eyes = [(round(x1), round(y1)), (round(x2), round(y2))]
    info.tilt_deg = math.degrees(math.atan2(y2 - y1, x2 - x1))
    if abs(info.tilt_deg) > 4:
        info.warnings.append(f"Head is tilted by about {abs(info.tilt_deg):.0f}°. Ask for a straight head "
                             f"or use Straighten.")
    if x2 - x1 < 0.3 * fw:
        info.warnings.append("The head is turned to one side. Ask the customer to look straight at the camera.")
    if lips > 0.05:
        info.warnings.append("The mouth is open. Passport and visa photos need a closed mouth.")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    face = cv2.equalizeHist(gray)[max(0, y):y + fh, max(0, x):x + fw].astype(np.float32)
    half = face.shape[1] // 2
    left, right = face[:, :half].mean(), face[:, half:].mean()
    if abs(left - right) / max(left, right, 1) > 0.22:
        info.warnings.append(SHADE)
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


def _eyes(img: np.ndarray, box: tuple[int, int, int, int]) -> tuple[list[tuple[float, float]], float]:
    """Centres of the two eyes, and the gap between the lips as a share of the face height. Looks twice: the second time with the head already upright, because the mesh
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
    return [(x + w / 2 + (px - n) * side / n, y + h / 2 + (py - n) * side / n) for px, py in back], \
        float(np.linalg.norm(pts[13] - pts[14])) * side / n / h


def upright(img: np.ndarray) -> np.ndarray:
    """Turns photos sent or scanned sideways or upside down. YuNet often finds a turned face too, but it is surest
    of an upright one (tried on 40 portraits turned all four ways)."""
    f = min(1.0, 640 / max(img.shape[:2]))
    small = cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA) if f < 1 else img

    def sure(turn):
        faces = _faces(small if turn is None else cv2.rotate(small, turn))[0]
        return float(faces[0][14]) if len(faces) else 0.0
    now = sure(None)
    if now >= 0.93:
        return img
    turn = max((cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_180), key=sure)
    return cv2.rotate(img, turn) if sure(turn) > now + 0.04 else img


def straighten(img: np.ndarray, info: FaceInfo) -> tuple[np.ndarray, FaceInfo]:
    if not info.box or abs(info.tilt_deg) < 0.5:
        return img, info
    x, y, w, h = info.box
    m = cv2.getRotationMatrix2D((x + w / 2, y + h / 2), info.tilt_deg, 1.0)
    out = cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), flags=cv2.INTER_CUBIC,
                         borderMode=cv2.BORDER_REPLICATE)
    new = detect_face(out)
    return out, new if new.box else info


# Photo sizes used in Pakistan, beyond the ones in the catalog. NADRA cards take the passport size on white;
# university and board forms (Punjab University, Karachi board) take it on light blue. The inch sizes are the usual
# ones on school, job and licence forms: the form itself says which.
PAKISTAN_SPECS = [
    PhotoSpec("CNIC / NICOP / POC 35 x 45 mm, white", 35, 45, 0.70, 0.80, background="White"),
    PhotoSpec("Board / university form 35 x 45 mm, blue", 35, 45, 0.70, 0.80, background="Light blue"),
    PhotoSpec("Pakistani forms 1.5 x 2 in (38 x 51 mm)", 38, 51, 0.62, 0.78, (4, 6, 8, 12)),
    PhotoSpec("Pakistani forms 2 x 2 in (51 x 51 mm)", 50.8, 50.8, 0.55, 0.70, (2, 4, 6, 12)),
    PhotoSpec("Pakistani forms 1.5 x 1.5 in (38 x 38 mm)", 38.1, 38.1, 0.58, 0.72, (4, 6, 8, 12)),
    PhotoSpec("Pakistani forms 1 x 1.25 in (25 x 32 mm)", 25.4, 31.75, 0.62, 0.78, (8, 12, 16)),
    PhotoSpec("Pakistani forms 1 x 1 in (25 x 25 mm)", 25.4, 25.4, 0.58, 0.75, (8, 12, 16)),
    PhotoSpec("30 x 40 mm", 30, 40, 0.65, 0.78, (4, 6, 8, 12)),
]
EXTRA_SPECS = [
    PhotoSpec("US visa 2 x 2 in (51 x 51 mm)", 51, 51, 0.50, 0.69, (2, 4, 6)),
    PhotoSpec("UAE / Gulf visa 43 x 55 mm", 43, 55, 0.70, 0.80, (2, 4, 6)),
    PhotoSpec("Saudi visa 40 x 60 mm", 40, 60, 0.60, 0.75, (2, 4, 6)),
    PhotoSpec("China visa 33 x 48 mm", 33, 48, 0.58, 0.69, (4, 6, 8)),
    PhotoSpec("Canada 50 x 70 mm", 50, 70, 0.44, 0.51, (2, 4)),
    PhotoSpec("Square for online forms 50 x 50 mm", 50, 50, 0.50, 0.69, (2, 4, 6)),
]


def custom_spec(width_mm: float, height_mm: float) -> PhotoSpec:
    """Any other size; the head takes less of a square or wide photo, as on the usual ones."""
    low = 0.62 if height_mm >= 1.15 * width_mm else 0.55
    return PhotoSpec(f"{width_mm:g} x {height_mm:g} mm", width_mm, height_mm, low, low + 0.16, (1, 2, 4, 6, 8, 12, 16, 20))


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
# Shown name: file in assets/dress. Each picture has the wearer's chin at DRESS_CHIN and a face DRESS_FACE high,
# so it fits any customer by the size of the face.
DRESSES = {
    "None": "",
    "Black coat, dark tie": "coat-black",
    "Navy coat, navy tie": "coat-navy",
    "Navy coat, striped tie": "coat-striped-tie",
    "Blue coat, red tie": "coat-red-tie",
    "Dark coat, blue tie": "coat-blue-tie",
    "Charcoal coat, maroon tie": "coat-charcoal",
    "Grey coat, blue tie": "coat-grey",
    "Ladies' black coat, white collar": "ladies-coat",
}
DRESS_FACE = 420
DRESS_CHIN = (630, 189)

# (row, centre x) along each source portrait's neckline, knot and tie.
# The second point marks the base of the visible neck opening.
_GARMENT_AXIS = {
    "coat-black": ((170, 640), (276, 690), (350, 700), (480, 718)),
    "coat-navy": ((165, 627), (304, 570), (350, 565), (480, 525)),
    "coat-striped-tie": ((162, 632), (260, 607), (335, 590), (480, 581)),
    "coat-red-tie": ((160, 614), (264, 552), (340, 545), (470, 495)),
    "coat-blue-tie": ((160, 641), (275, 663), (350, 670), (480, 688)),
    "coat-charcoal": ((170, 628), (300, 581), (360, 557), (470, 523)),
    "coat-grey": ((165, 631), (294, 685), (360, 700), (480, 729)),
    "ladies-coat": ((170, 625), (360, 613), (490, 604)),
}


@dataclass
class Person:
    """Soft maps (0..1) of a square around the head and shoulders."""
    left: float
    top: float
    side: float
    mask: np.ndarray      # the whole person
    skin: np.ndarray      # face, neck and hair: everything that is not clothes
    front: np.ndarray     # face, hair and beard: what lies over a collar

    def cut(self, m: np.ndarray, left: float, top: float, w: float, h: float, out: tuple[int, int]) -> np.ndarray:
        k = m.shape[0] / self.side
        return np.clip(cut(m, (left - self.left) * k, (top - self.top) * k, w * k, h * k, out), 0, 1)


def _classes(img: np.ndarray) -> np.ndarray:
    """256 x 256 x 6: background, hair, body skin, face skin, clothes, other."""
    global _PARTS
    if _PARTS is None:
        _PARTS = cv2.dnn.readNetFromONNX(_model("selfie_multiclass_fp16.onnx"))
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32)[None] / 255.0
    _PARTS.setInput(rgb)
    o = _PARTS.forward().reshape(256, 256, 6)
    o = np.exp(o - o.max(axis=2, keepdims=True))
    return o / o.sum(axis=2, keepdims=True)


def find_person(img: np.ndarray, info: FaceInfo) -> Person | None:
    """Separates the person from the background. Also sets info.crown."""
    global _PERSON
    if not info.box:
        return None
    if _PERSON is None:
        _PERSON = cv2.dnn.readNetFromTFLite(_model("selfie_segmentation.tflite"))
    x, y, fw, fh = info.box
    side, n = fh * 3.6, 768
    left, top, k = x + fw / 2 - side / 2, y - fh, n / side
    part = cut(img, left, top, side, side, (n, n))
    small = cv2.resize(part, (256, 256), interpolation=cv2.INTER_AREA)
    c = _classes(small)
    _PERSON.setInput(cv2.dnn.blobFromImage(small, 1 / 255.0, (256, 256), swapRB=True))
    body = np.squeeze(_PERSON.forward()).astype(np.float32)
    # The parts model is the better one around the head, the plain one has no holes in the clothes.
    m = 1 - c[..., 0]
    chin = int((y + fh * 1.1 - top) / side * 256)
    m[chin:] = np.maximum(m, body)[chin:]
    m = _follow_edges(part, cv2.resize(m, (n, n), interpolation=cv2.INTER_LINEAR))
    cnt, lab, stats, _ = cv2.connectedComponentsWithStats((m > 0.5).astype(np.uint8))
    if cnt > 2:   # only the person, no specks or people behind
        own = lab[int((y + fh / 2 - top) * k), n // 2] or 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        m *= cv2.dilate((lab == own).astype(np.uint8), np.ones((9, 9), np.uint8))
    # past the edge of the picture there is no person, except below, where the clothes go on
    m[:, :max(0, int(-left * k))] = 0
    m[:, max(0, int((img.shape[1] - left) * k)):] = 0
    half = int(0.2 * fw * k)
    rows = np.flatnonzero((m[:, n // 2 - half:n // 2 + half + 1] > 0.5).any(axis=1))
    if len(rows):   # high hair, a cap or a turban does not count as the head
        info.crown = float(np.clip(top + rows[0] / k, y - 0.42 * fh, y - 0.05 * fh))
    big = [cv2.resize(p, (n, n), interpolation=cv2.INTER_LINEAR) for p in
           (np.ascontiguousarray(c[..., 1] + c[..., 2] + c[..., 3]), np.ascontiguousarray(c[..., 1] + c[..., 3]))]
    skin, front = (_follow_edges(part, p) for p in big)
    return Person(left, top, side, m, skin, front)


def _follow_edges(img: np.ndarray, m: np.ndarray, r: int = 10, eps: float = 1e-4) -> np.ndarray:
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


def _spread(img: np.ndarray, weight: np.ndarray, sigma: float) -> np.ndarray:
    """Colours of the weighted parts, carried smoothly into the rest of the picture."""
    f = min(1.0, 6 / sigma)   # a wide blur is the same on a small copy
    size = max(1, round(img.shape[1] * f)), max(1, round(img.shape[0] * f))
    w = cv2.resize(weight, size, interpolation=cv2.INTER_AREA)
    c = cv2.resize(img.astype(np.float32) * (weight[..., None] if img.ndim == 3 else weight), size, interpolation=cv2.INTER_AREA)
    near, far = (cv2.GaussianBlur(np.dstack([c, w]), (0, 0), s * f) for s in (sigma, sigma * 5))
    both = near + 0.02 * far
    out = both[..., :-1] / np.maximum(both[..., -1:], 1e-6)
    return cv2.resize(out, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)


def even_light(img: np.ndarray, info: FaceInfo, skin: np.ndarray) -> np.ndarray:
    """Lifts the darker side of the face to match the other, corrects a photo that is clearly too dark or too
    bright, and sharpens a little. The colour of the skin is not changed."""
    x, y, fw, fh = info.box
    h, w = img.shape[:2]
    yy, xx = np.ogrid[:h, :w]
    cx, cy = x + fw / 2, y + fh / 2
    face = skin * (((xx - cx) / (fw * 0.5)) ** 2 + ((yy - cy) / (fh * 0.5)) ** 2 < 1)
    if face.sum() < 100:
        return img
    light = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32) + 4
    smooth = _spread(light, face.astype(np.float32), fh * 0.16)
    flip = cv2.warpAffine(smooth, np.array([[-1, 0, 2 * cx], [0, 1, 0]], np.float32), (w, h), borderMode=cv2.BORDER_REPLICATE)
    gain = np.clip(((smooth + flip) / 2 / smooth) ** 1.0, 0.7, 1.8)
    # the correction belongs to the head and fades out over the shoulders and past the hair
    fade = np.exp(-np.maximum(0, np.sqrt(((xx - cx) / (fw * 0.75)) ** 2 + ((yy - cy) / (fh * 0.8)) ** 2) - 1) * 3)
    gain = 1 + (cv2.GaussianBlur(gain, (0, 0), fh * 0.05) - 1) * fade.astype(np.float32)
    mean = float((light * gain * face).sum() / face.sum())
    if mean < 85:
        gain = gain * min(1.7, 85 / mean)
    elif mean > 205:
        gain = gain * 205 / mean
    p = img.astype(np.float32) * gain[..., None]
    p = np.where(p > 225, 225 + 30 * (1 - np.exp(-(p - 225) / 30)), p)   # highlights roll off, nothing burns out
    soft = cv2.GaussianBlur(p, (0, 0), max(0.8, fh / 260))
    return (p + 0.35 * (p - soft)).clip(0, 255).astype(np.uint8)


@lru_cache(maxsize=16)
def dress_picture(style: str) -> tuple[np.ndarray, np.ndarray]:
    """The dress (BGRA, colours multiplied by alpha, 0..1 alpha) and the opening of its collar."""
    data = _asset("dress", DRESSES[style] + ".webp")
    pic = cv2.imdecode(data, cv2.IMREAD_UNCHANGED).astype(np.float32)
    a = pic[..., 3] / 255.0
    cx, cy = DRESS_CHIN
    solid = (a > 0.5).astype(np.uint8)
    top = np.where(solid.any(axis=0), solid.argmax(axis=0), len(a))      # height of the cloth in every column
    near = DRESS_FACE // 2
    left, right = cx - near + int(np.argmin(top[cx - near:cx])), cx + int(np.argmin(top[cx:cx + near]))   # collar tips
    collar = np.zeros_like(solid)
    collar[:cy + DRESS_FACE, left:right + 1] = solid[:cy + DRESS_FACE, left:right + 1]
    opening = np.zeros_like(a)
    cv2.fillConvexPoly(opening, cv2.convexHull(cv2.findNonZero(collar)), 1.0)
    pic[..., :3] *= a[..., None]
    pic[..., 3] = a
    # Straighten the garment once in template coordinates. Apply the same
    # horizontal correction to the neck opening and premultiplied colour.
    anchors = _GARMENT_AXIS[DRESSES[style]]
    ys, xs = zip(*anchors)
    yy, xx = np.indices(a.shape, dtype=np.float32)
    xx += (np.interp(np.arange(len(a)), ys, xs) - cx)[:, None]
    pic = cv2.remap(pic, xx, yy, cv2.INTER_LINEAR)
    opening = cv2.remap(opening, xx, yy, cv2.INTER_LINEAR)
    return pic, cv2.dilate(opening, np.ones((5, 5), np.uint8))


def dress_thumb(style: str) -> np.ndarray:
    """Small picture for the list."""
    pic = cv2.resize(dress_picture(style)[0][40:640, 170:1090], (138, 90), interpolation=cv2.INTER_AREA)
    return (pic[..., :3] + 235 * (1 - pic[..., 3:])).clip(0, 255).astype(np.uint8)


def put_dress(pic: np.ndarray, info: FaceInfo, style: str, m: np.ndarray, skin: np.ndarray, front: np.ndarray,
              behind: np.ndarray, down: float = 0.0, size: float = 1.0, side: float = 0.0) -> np.ndarray:
    """Takes the customer's own clothes off the photo and puts the dress on, under the chin, hair and beard.
    info is in the photo's own pixels; behind is the background picture."""
    h, w = pic.shape[:2]
    x, y, fw, fh = info.box
    chin, cx = y + fh, x + fw / 2
    coat, opening = dress_picture(style)
    s = fh / DRESS_FACE * size
    # Keep the knot close to the jaw even when resizing the shoulders.
    garment = DRESSES[style]
    knot_y = _GARMENT_AXIS[garment][1][0]
    gap = 0.30 if garment == "ladies-coat" else 0.06
    to = np.array([[s, 0, cx + side * fh - DRESS_CHIN[0] * s],
                   [0, s, chin + (down + gap) * fh - knot_y * s]], np.float32)
    if s < 0.6:   # shrink cleanly
        half = cv2.resize(coat, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        coat = cv2.warpAffine(half, to @ np.array([[2, 0, 0.5], [0, 2, 0.5], [0, 0, 1]], np.float32), (w, h))
    else:
        coat = cv2.warpAffine(coat, to, (w, h))
    opening = cv2.warpAffine(opening, to, (w, h))[..., None]
    yy = np.arange(h, dtype=np.float32)[:, None]
    below = np.clip((yy - (chin - 0.35 * fh)) / (0.05 * fh), 0, 1)     # clothes can start beside the jaw
    tight = cv2.erode(skin, np.ones((max(3, int(0.03 * fh)),) * 2, np.uint8))   # no rim of the old collar
    own = (m * (1 - below * (1 - tight)))[..., None]
    # neck: the customer's own skin, and the same shade where their collar was
    cheek = skin * front * ((yy > y + 0.4 * fh) & (yy < y + 0.75 * fh)) * (np.abs(np.arange(w) - cx) < 0.35 * fw)
    neck = np.clip(skin - front, 0, 1) * (yy > chin - 0.1 * fh)
    shade = pic.reshape(-1, 3)[(cheek > 0.9).ravel()]
    shade = np.median(shade, axis=0) * 0.8 if len(shade) else np.array([110, 130, 165])
    seen = cv2.erode(neck.astype(np.float32), np.ones((5, 5), np.uint8))
    trust = np.clip(cv2.GaussianBlur(seen, (0, 0), 0.12 * fh) * 4, 0, 1)[..., None]
    throat = _spread(pic, seen, 0.05 * fh) * trust + shade * (1 - trust)
    # Fade the shadow under the chin into the exposed neck. Keep it off
    # the face, beard and shirt, which are composited in the next layers.
    distance = np.maximum(yy - chin, 0) / fh
    shadow = np.exp(-distance / 0.065) * np.exp(-((np.arange(w) - cx) / (0.38 * fw)) ** 2)
    throat *= 1 - 0.16 * shadow[..., None]
    out = behind * (1 - opening) + throat * opening
    out = out * (1 - own) + pic * own
    out = out * (1 - coat[..., 3:]) + coat[..., :3]
    over = (m * front * np.clip((chin + 0.2 * fh - yy) / (0.06 * fh), 0, 1))[..., None]
    return (out * (1 - over) + pic * over).clip(0, 255).astype(np.uint8)


def with_border(photo: np.ndarray, colour: tuple[int, int, int] = (0, 0, 0)) -> np.ndarray:
    """A thin frame inside the photo, so its size stays right: about 0.4 mm on a 35 mm photo."""
    out = photo.copy()
    t = max(2, round(photo.shape[1] * 0.012))
    out[:t], out[-t:], out[:, :t], out[:, -t:] = colour, colour, colour, colour
    return out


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
                 nudge_y: float = 0.0, zoom: float = 1.0, person: Person | None = None,
                 colour: tuple[int, int, int] | None = None, dress: str = "None", light: bool = False,
                 dress_down: float = 0.0, dress_size: float = 1.0, dress_side: float = 0.0) -> np.ndarray:
    """The finished photo: cropped to the spec's size, then light, background and dress at print quality."""
    out = int(round(spec.width_mm / 25.4 * dpi)), int(round(spec.height_mm / 25.4 * dpi))
    area = crop_box(img.shape[:2], info, spec, nudge_x, nudge_y, zoom)
    pic = cut(img, *area, out)
    if person is None:
        return pic
    left, top, _, ch = area
    s = out[1] / ch
    x, y, fw, fh = info.box
    here = replace(info, box=(round((x - left) * s), round((y - top) * s), round(fw * s), round(fh * s)))
    m, skin, front = (person.cut(p, *area, out) for p in (person.mask, person.skin, person.front))
    old = pic
    if light:
        pic = even_light(pic, here, skin)
    if dress != "None":
        plain = np.full(pic.shape, colour, np.float32) if colour is not None else _spread(old, 1 - m, 0.1 * here.box[3])
        if colour is None:   # the real background stays; only the place of the old clothes is filled
            plain = old * (1 - m[..., None]) + plain * m[..., None]
        return put_dress(pic, here, dress, m, skin, front, plain, dress_down, dress_size, dress_side)
    behind = np.array(colour, np.float32) if colour is not None else old
    return (pic * m[..., None] + behind * (1 - m[..., None])).clip(0, 255).astype(np.uint8)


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
                    margin: float = 4.0, columns: int = 0) -> list[tuple[float, float]]:
    pw, ph = paper
    w, h = spec.width_mm, spec.height_mm
    best = None
    for cols in range(1, n + 1):
        if columns and columns != cols:
            continue
        rows = math.ceil(n / cols)
        tw, th = cols * w + (cols - 1) * gap, rows * h + (rows - 1) * gap
        if tw <= pw - 2 * margin and th <= ph - 2 * margin:
            # Prefer complete rows, then a grid with the paper’s aspect ratio.
            waste = (cols * rows - n, abs(math.log(tw * ph / (th * pw))))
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


def sheet_pdf(photo: np.ndarray, spec: PhotoSpec, n: int, out: Path, paper=(101.6, 152.4), columns: int = 0) -> Path:
    pw, ph = paper
    c = canvas.Canvas(str(out), pagesize=(pw * mm, ph * mm))
    ok, buf = cv2.imencode(".png", photo)
    r = ImageReader(io.BytesIO(buf.tobytes()))
    c.setLineWidth(0.2)
    c.setStrokeGray(0.6)
    for x, y in sheet_positions(n, spec, paper, columns=columns):
        X, Y = x * mm, (ph - y - spec.height_mm) * mm
        c.drawImage(r, X, Y, spec.width_mm * mm, spec.height_mm * mm)
        c.rect(X, Y, spec.width_mm * mm, spec.height_mm * mm)  # cut guide
    c.showPage()
    c.save()
    return out


def sheet_image(photo: np.ndarray, spec: PhotoSpec, n: int, paper=(101.6, 152.4), dpi: int = 300, columns: int = 0) -> np.ndarray:
    pw, ph = paper
    W, H = int(pw / 25.4 * dpi), int(ph / 25.4 * dpi)
    sheet = np.full((H, W, 3), 255, np.uint8)
    pw_px, ph_px = int(spec.width_mm / 25.4 * dpi), int(spec.height_mm / 25.4 * dpi)
    tile = cv2.resize(photo, (pw_px, ph_px), interpolation=cv2.INTER_AREA)
    for x, y in sheet_positions(n, spec, paper, columns=columns):
        X, Y = int(x / 25.4 * dpi), int(y / 25.4 * dpi)
        sheet[Y:Y + ph_px, X:X + pw_px] = tile
        cv2.rectangle(sheet, (X, Y), (X + pw_px - 1, Y + ph_px - 1), (170, 170, 170), 1)
    return sheet
