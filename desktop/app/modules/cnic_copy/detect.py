"""Card edge detection, perspective correction and clean-up (OpenCV).

Input: a photo or scan (BGR numpy array). Output: the card flattened to its true size at
`dpi` pixels per inch, ready to place at exact millimetres.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .photo_detect import find_card_in_photo

CARD_SIZES_MM = {
    "ID-1": (85.6, 54.0),   # CNIC, SNIC, NICOP, licence, student, bank cards
    "ID-2": (105.0, 74.0),
    "ID-3": (125.0, 88.0),  # passport data page
}


@dataclass
class CardResult:
    image: np.ndarray            # flattened card, BGR, true size at dpi
    corners: np.ndarray | None   # 4x2 float32 in source pixels (tl, tr, br, bl), None if not found
    found: bool
    kind: str                    # ID-1 / ID-2 / ID-3 / custom
    size_mm: tuple[float, float]
    confidence: float            # 0..1
    turned: int = 0              # quarter turns clockwise given to the photo to make the card upright: 0..3


def order_corners(pts: np.ndarray) -> np.ndarray:
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    # Clockwise round the middle, so a card lying at 45 degrees keeps four different corners.
    mid = pts - pts.mean(axis=0)
    pts = pts[np.argsort(np.arctan2(mid[:, 1], mid[:, 0]))]
    return np.roll(pts, -int(np.argmin(pts.sum(axis=1))), axis=0)


def _quad_size(c: np.ndarray) -> tuple[float, float]:
    tl, tr, br, bl = c
    w = (np.linalg.norm(tr - tl) + np.linalg.norm(br - bl)) / 2
    h = (np.linalg.norm(bl - tl) + np.linalg.norm(br - tr)) / 2
    return float(w), float(h)


def guess_kind(aspect: float) -> tuple[str, float]:
    """Return (kind, closeness 0..1) for a width/height aspect ratio >= 1."""
    best, score = "custom", 0.0
    for k, (w, h) in CARD_SIZES_MM.items():
        r = w / h
        diff = abs(aspect - r) / r
        s = max(0.0, 1.0 - diff / 0.12)
        if s > score:
            best, score = k, s
    return (best if score > 0.0 else "custom"), score


def find_card_corners(img: np.ndarray, min_area_ratio: float = 0.05) -> tuple[np.ndarray | None, float]:
    """Find the four corners of the largest card-like quadrilateral. Returns (corners, score)."""
    h0, w0 = img.shape[:2]
    scale = 1000.0 / max(h0, w0) if max(h0, w0) > 1000 else 1.0
    small = cv2.resize(img, (int(w0 * scale), int(h0 * scale))) if scale != 1.0 else img.copy()
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    area_img = gray.shape[0] * gray.shape[1]

    masks = []
    # The card against the table: pixels that differ from the colour around the photo's edge.
    masks.append(_foreground_mask(small))
    edges = cv2.Canny(gray, 30, 110)
    masks.append(cv2.dilate(edges, np.ones((5, 5), np.uint8), iterations=2))
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    masks.append(cv2.morphologyEx(otsu, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)))
    masks.append(cv2.morphologyEx(255 - otsu, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8)))

    best, best_score = None, 0.0
    for m in masks:
        contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
            area = cv2.contourArea(cnt)
            ratio = area / area_img
            if ratio < min_area_ratio or ratio > 0.98:
                continue
            peri = cv2.arcLength(cnt, True)
            approx = cv2.approxPolyDP(cnt, 0.02 * peri, True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                quad = approx.reshape(4, 2).astype(np.float32)
                rectness = 1.0
            else:
                quad = cv2.boxPoints(cv2.minAreaRect(cnt)).astype(np.float32)
                rectness = area / max(cv2.contourArea(quad), 1.0)
                if rectness < 0.85:
                    continue
            c = order_corners(quad)
            w, h = _quad_size(c)
            aspect = max(w, h) / max(min(w, h), 1.0)
            _, close = guess_kind(aspect)
            score = 0.45 * rectness + 0.35 * close + 0.2 * min(1.0, ratio / 0.3)
            if score > best_score:
                best, best_score = c / scale, score
    return best, best_score


def _foreground_mask(small: np.ndarray) -> np.ndarray:
    """Separate the card from whatever is behind it by colour: the background is taken from a band
    around the photo's edge, and every pixel far from it (in LAB colour) counts as card."""
    if small.ndim != 3:
        small = cv2.cvtColor(small, cv2.COLOR_GRAY2BGR)
    lab = cv2.cvtColor(cv2.GaussianBlur(small, (7, 7), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    h, w = lab.shape[:2]
    b = max(4, int(min(h, w) * 0.04))
    band = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3), lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    bg = np.median(band, axis=0)
    dist = np.linalg.norm(lab - bg, axis=2)
    dist = cv2.normalize(dist, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
    _, m = cv2.threshold(dist, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    return cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))


def find_all_cards(img: np.ndarray, min_area_ratio: float = 0.02, max_cards: int = 12) -> list[np.ndarray]:
    """Several cards in one photo or scan (for example four CNICs on the scanner glass).
    Returns the corners of each card-shaped area, top-to-bottom then left-to-right."""
    h0, w0 = img.shape[:2]
    scale = 1200.0 / max(h0, w0) if max(h0, w0) > 1200 else 1.0
    small = cv2.resize(img, (int(w0 * scale), int(h0 * scale))) if scale != 1.0 else img.copy()
    area_img = small.shape[0] * small.shape[1]
    found: list[np.ndarray] = []
    for m in (_foreground_mask(small),):
        contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in sorted(contours, key=cv2.contourArea, reverse=True)[: max_cards * 3]:
            area = cv2.contourArea(cnt)
            if area / area_img < min_area_ratio:
                continue
            quad = cv2.boxPoints(cv2.minAreaRect(cnt)).astype(np.float32)
            rectness = area / max(cv2.contourArea(quad), 1.0)
            c = order_corners(quad)
            w, h = _quad_size(c)
            _, close = guess_kind(max(w, h) / max(min(w, h), 1.0))
            if rectness < 0.82 or close < 0.3:
                continue
            found.append(c / scale)
    found.sort(key=lambda c: (round(float(c[:, 1].mean()) / max(1.0, h0 * 0.15)), float(c[:, 0].mean())))
    return found[:max_cards]


def round_corners(card: np.ndarray, size_mm: tuple[float, float], radius_mm: float = 3.18, inset_mm: float = 0.35) -> np.ndarray:
    """Whiten whatever of the table still shows: outside the card's rounded corners and a hair-thin edge."""
    h, w = card.shape[:2]
    pxmm = w / size_mm[0]
    r = max(1, int(round(radius_mm * pxmm)))
    ins = max(0, int(round(inset_mm * pxmm)))
    mask = np.zeros((h, w), np.uint8)
    x0, y0, x1, y1 = ins, ins, w - 1 - ins, h - 1 - ins
    cv2.rectangle(mask, (x0 + r, y0), (x1 - r, y1), 255, -1)
    cv2.rectangle(mask, (x0, y0 + r), (x1, y1 - r), 255, -1)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
        cv2.circle(mask, (cx, cy), r, 255, -1, lineType=cv2.LINE_AA)
    out = card.copy()
    out[mask == 0] = 255
    return out


def flatten(img: np.ndarray, corners: np.ndarray, size_mm: tuple[float, float], dpi: int = 300) -> np.ndarray:
    return _flatten(img, corners, size_mm, dpi)[0]


def _flatten(img: np.ndarray, corners: np.ndarray, size_mm: tuple[float, float], dpi: int) -> tuple[np.ndarray, int]:
    """The flattened card and the quarter turns (clockwise) it needed to lie on its long side."""
    w_px = int(round(size_mm[0] / 25.4 * dpi))
    h_px = int(round(size_mm[1] / 25.4 * dpi))
    c = order_corners(corners)
    w, h = _quad_size(c)
    turned = int((h > w) != (h_px > w_px))
    if turned:  # card photographed in portrait: rotate corner order so the long side is horizontal
        c = np.array([c[3], c[0], c[1], c[2]], dtype=np.float32)
    dst = np.array([[0, 0], [w_px - 1, 0], [w_px - 1, h_px - 1], [0, h_px - 1]], dtype=np.float32)
    m = cv2.getPerspectiveTransform(c, dst)
    # Shrinking a large photo in one step loses fine print: average it down first.
    shrink = min(_quad_size(c)[0] / w_px, _quad_size(c)[1] / h_px)
    if shrink > 1.5:
        img = cv2.GaussianBlur(img, (0, 0), 0.35 * shrink)
    return cv2.warpPerspective(img, m, (w_px, h_px), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), turned


def _face_strength(card: np.ndarray) -> float:
    """How surely an upright portrait is seen on the card (0 = none)."""
    global _FACES
    if _FACES is None:
        _FACES = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    gray = cv2.cvtColor(card, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=640 / gray.shape[1], fy=640 / gray.shape[1], interpolation=cv2.INTER_AREA)
    _, _, weights = _FACES.detectMultiScale3(gray, 1.08, 5, minSize=(50, 50), maxSize=(260, 260), outputRejectLevels=True)
    return float(np.max(weights)) if len(weights) else 0.0


_FACES = None


def is_upside_down(card: np.ndarray) -> bool:
    """True when the portrait on the card stands on its head. Cards without a portrait: False."""
    return _face_strength(cv2.rotate(card, cv2.ROTATE_180)) > _face_strength(card)


def reduce_glare(img: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (0, 0, 245), (180, 40, 255))
    frac = mask.mean() / 255.0
    if 0.0005 < frac < 0.15:
        mask = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=2)
        img = cv2.inpaint(img, mask, 5, cv2.INPAINT_TELEA)
    return img


def enhance(img: np.ndarray, grey: bool = False, glare: bool = True) -> np.ndarray:
    if glare:
        img = reduce_glare(img)
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
    img = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
    blur = cv2.GaussianBlur(img, (0, 0), 1.2)
    img = cv2.addWeighted(img, 1.5, blur, -0.5, 0)
    if grey:
        img = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    return img


def true_aspect(corners: np.ndarray, photo_w: int, photo_h: int) -> float:
    """Long side / short side of the real card, with the slant of the photo taken out. A card held at an
    angle looks shorter than it is; the lens of a usual phone camera tells how much."""
    c = order_corners(corners).astype(np.float64) - (photo_w / 2, photo_h / 2)
    c /= 0.75 * max(photo_w, photo_h)  # focal length of a phone's main camera, against the photo's long side
    m = cv2.getPerspectiveTransform(np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32), c.astype(np.float32))
    a = float(np.linalg.norm(m[:, 0]) / max(np.linalg.norm(m[:, 1]), 1e-6))
    return max(a, 1 / a)


def size_for(aspect: float) -> tuple[str, tuple[float, float]]:
    """The card size that goes with a shape. ID-2 and ID-3 have the same shape: the passport page is far more
    common. A card of any other shape keeps its own proportions at the width of an ID-1 card."""
    if 1.47 <= aspect <= 1.72:
        return "ID-1", CARD_SIZES_MM["ID-1"]
    if 1.35 <= aspect < 1.47:
        return "ID-3", CARD_SIZES_MM["ID-3"]
    w = CARD_SIZES_MM["ID-1"][0]
    return "custom", (w, round(w / aspect, 1))


def find_card(img: np.ndarray, kind: str | None = None, custom_mm: tuple[float, float] | None = None
              ) -> tuple[np.ndarray | None, float]:
    """Corners of the card in a scan, a photo on a mat, or a phone photo with anything behind it."""
    if kind == "custom" and custom_mm:
        sizes = [custom_mm]
    elif kind in CARD_SIZES_MM:
        sizes = [CARD_SIZES_MM[kind]]
    else:
        sizes = list(CARD_SIZES_MM.values())
    aspects = [max(s) / min(s) for s in sizes]
    quick, quick_score = find_card_corners(img)
    corners, score = find_card_in_photo(img, aspects, [quick] if quick is not None else None)
    h, w = img.shape[:2]
    id1 = CARD_SIZES_MM["ID-1"][0] / CARD_SIZES_MM["ID-1"][1]
    if id1 in aspects and abs(np.log(max(w, h) / min(w, h) / id1)) < 0.02:
        # The picture has the exact shape of a card: it was cropped before. A small box found in it is
        # the portrait or the QR code, not the card.
        if corners is None or cv2.contourArea(corners.astype(np.float32)) < 0.35 * w * h:
            return np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32), 0.9
    if corners is not None:
        return order_corners(corners), score
    if quick is not None:  # low contrast, e.g. a white card on a white scanner lid
        w, h = _quad_size(quick)
        if min(abs(np.log(max(w, h) / max(min(w, h), 1.0) / a)) for a in aspects) < 0.12:
            return quick, quick_score
    return None, 0.0


def process_card(img: np.ndarray, kind: str | None = None, dpi: int = 300, grey: bool = False,
                 custom_mm: tuple[float, float] | None = None, clean: bool = True,
                 corners: np.ndarray | None = None, turned: int | None = None) -> CardResult:
    """Full pipeline: corners → perspective fix → true size → clean-up.
    clean=False returns the flattened card untouched, for a tone preset chosen on screen.
    corners: set by hand on screen, so nothing is searched. turned: how the other side of the same card
    was turned upright (CardResult.turned), used when this side has no portrait to go by."""
    if corners is not None:
        corners, score = order_corners(corners), 1.0
    else:
        corners, score = find_card(img, kind, custom_mm)
    if corners is None:
        h, w = img.shape[:2]
        corners = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
        found = False
    else:
        found = True
    if kind == "custom" and custom_mm:
        size = custom_mm
        k = "custom"
    elif kind in CARD_SIZES_MM:
        size, k = CARD_SIZES_MM[kind], kind
    elif found:
        k, size = size_for(true_aspect(corners, img.shape[1], img.shape[0]))
    else:
        size, k = CARD_SIZES_MM["ID-1"], "ID-1"
    flat, turn = _flatten(img, corners, size, dpi)
    if turned is not None and turned % 2 == turn % 2:
        flip = turned != turn
    else:
        flip = is_upside_down(flat)
    if flip:
        flat, turn = cv2.rotate(flat, cv2.ROTATE_180), turn + 2
    out = enhance(flat, grey) if clean else flat
    if found and k != "custom":
        out = round_corners(out, size)
    return CardResult(out, corners if found else None, found, k, size, score if found else 0.0, turn)


def process_many(img: np.ndarray, dpi: int = 300, grey: bool = False, clean: bool = True) -> list[CardResult]:
    """Every card in one photo or scan, each flattened to true size with the background removed."""
    out = []
    for c in find_all_cards(img):
        w, h = _quad_size(c)
        k, _ = guess_kind(max(w, h) / max(min(w, h), 1.0))
        size = CARD_SIZES_MM.get(k, CARD_SIZES_MM["ID-1"])
        flat = flatten(img, c, size, dpi)
        card = enhance(flat, grey) if clean else flat
        out.append(CardResult(round_corners(card, size), c, True, k if k in CARD_SIZES_MM else "ID-1", size, 1.0))
    return out


def load_image(path: str) -> np.ndarray:
    """cv2.imread fails on non-ASCII Windows paths; read bytes instead."""
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Cannot read image: {path}")
    return img


def save_image(path: str, img: np.ndarray, quality: int = 92) -> None:
    ext = "." + path.rsplit(".", 1)[-1].lower()
    params = [cv2.IMWRITE_JPEG_QUALITY, quality] if ext in (".jpg", ".jpeg") else []
    ok, buf = cv2.imencode(ext, img, params)
    if not ok:
        raise ValueError("Could not encode image")
    buf.tofile(path)
