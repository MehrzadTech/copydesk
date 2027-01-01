"""Made-up card photos for the tests: an invented card on busy backgrounds, partly covered by fingers."""
import cv2
import numpy as np


def made_up_card(portrait: bool = False) -> np.ndarray:
    """A 856 x 540 card that belongs to nobody."""
    c = np.full((540, 856, 3), (214, 232, 222), np.uint8)
    for y in range(0, 540, 14):
        cv2.line(c, (0, y), (856, y + 40), (200, 224, 210), 2)
    cv2.putText(c, "SAMPLE LIBRARY CARD", (40, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (40, 60, 40), 3)
    for i, t in enumerate(("Name  A. Reader", "Number  000-000", "Valid  01.01.2000")):
        cv2.putText(c, t, (60, 180 + i * 90), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (50, 50, 50), 2)
    cv2.rectangle(c, (600, 150), (800, 410), (170, 170, 175), -1)
    if portrait:
        c[150:410, 600:800] = _drawn_face()
    return c


def _drawn_face() -> np.ndarray:
    f = np.full((260, 200, 3), 200, np.uint8)
    cv2.ellipse(f, (100, 260), (90, 60), 0, 0, 360, (90, 70, 60), -1)
    cv2.ellipse(f, (100, 120), (58, 78), 0, 0, 360, (150, 175, 205), -1)
    cv2.ellipse(f, (100, 70), (62, 42), 0, 180, 360, (30, 30, 30), -1)
    for x in (78, 122):
        cv2.ellipse(f, (x, 112), (12, 6), 0, 0, 360, (40, 40, 40), -1)
        cv2.line(f, (x - 16, 96), (x + 16, 96), (40, 40, 40), 5)
    cv2.line(f, (100, 115), (100, 142), (110, 135, 165), 6)
    cv2.ellipse(f, (100, 165), (22, 7), 0, 0, 360, (80, 80, 140), -1)
    return cv2.GaussianBlur(f, (7, 7), 0)


def busy_background(rng, w: int = 1600, h: int = 1200) -> np.ndarray:
    img = np.full((h, w, 3), rng.integers(40, 190, 3).tolist(), np.uint8)
    for _ in range(22):  # cloth, furniture, cables
        col = rng.integers(10, 235, 3).tolist()
        p = (rng.random((4, 2)) * (w, h)).astype(np.int32)
        if rng.random() < 0.6:
            cv2.fillConvexPoly(img, cv2.convexHull(p), col)
        else:
            cv2.polylines(img, [p], False, col, int(rng.integers(4, 30)))
    return cv2.GaussianBlur(img, (0, 0), 3)


def card_in_hand(seed: int, angle: float | None = None, portrait: bool = False):
    """(photo, true corners in card order tl tr br bl)."""
    rng = np.random.default_rng(seed)
    w, h = 1600, 1200
    img = busy_background(rng, w, h)
    ang = np.radians(rng.uniform(0, 360) if angle is None else angle)
    width = rng.uniform(600, 900)
    half = np.array([[-1, -0.631], [1, -0.631], [1, 0.631], [-1, 0.631]]) * width / 2
    half *= 1 + rng.uniform(-0.05, 0.05, (4, 1))  # the phone is never held quite level
    rot = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    mid = np.array([w / 2, h / 2]) + rng.uniform(-60, 60, 2)
    dst = (half @ rot.T + mid).astype(np.float32)
    skin = np.array([rng.integers(90, 150), rng.integers(120, 170), rng.integers(165, 215)])
    cv2.ellipse(img, tuple(int(v) for v in mid), (int(width * 0.62), int(width * 0.48)), np.degrees(ang), 0, 360, skin.tolist(), -1)
    card = made_up_card(portrait)
    m = cv2.getPerspectiveTransform(np.array([[0, 0], [856, 0], [856, 540], [0, 540]], np.float32), dst)
    shape = np.zeros((540, 856), np.uint8)
    r = 32
    cv2.rectangle(shape, (r, 0), (856 - r, 540), 255, -1)
    cv2.rectangle(shape, (0, r), (856, 540 - r), 255, -1)
    for x in (r, 856 - r):
        for y in (r, 540 - r):
            cv2.circle(shape, (x, y), r, 255, -1)
    mask = cv2.warpPerspective(shape, m, (w, h))
    img[mask > 127] = cv2.warpPerspective(card, m, (w, h))[mask > 127]
    for t in (0.3, 0.55):  # two fingertips over the lower long side
        p = dst[3] + (dst[2] - dst[3]) * t
        cv2.circle(img, (int(p[0]), int(p[1])), int(width * 0.05), (skin * 0.92).tolist(), -1)
    img = cv2.GaussianBlur(img, (0, 0), 1.2).astype(np.int16)
    img += rng.normal(0, 5, img.shape).astype(np.int16)
    return np.clip(img, 0, 255).astype(np.uint8), dst
