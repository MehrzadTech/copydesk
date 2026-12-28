"""Find a card in an ordinary phone photo: held in a hand, on a cloth, on a busy table.

The quick finder in detect.py needs the whole card outline to stand out from its background. Here the
card may be partly covered by fingers and the background may be any colour. Straight line pieces are
collected from the photo, every plausible pair of opposite sides is combined into a four-sided shape,
and each shape is scored by how much of its outline really is an edge, how alike the card looks just
inside that outline, how different it is from what lies just outside, and how close it is to the
proportions of a card.
"""
from __future__ import annotations

import cv2
import numpy as np

WORK = 640          # long side of the working copy, in pixels
MAX_LINES = 36      # lines kept per direction
MIN_SCORE = 0.82    # below this the shape is not trusted and the operator sets the corners
_T = np.linspace(0.06, 0.94, 28, dtype=np.float32)  # sample points along a side (corners are rounded)


def _segments(small: np.ndarray) -> np.ndarray:
    """Straight pieces from the lightness and both colour channels: N x 4 (x1, y1, x2, y2)."""
    lab = cv2.cvtColor(cv2.GaussianBlur(small, (3, 3), 0), cv2.COLOR_BGR2LAB)
    lsd = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
    out = []
    for i, ch in enumerate(cv2.split(lab)):
        if i:  # colour channels use little of the 0..255 range
            ch = cv2.normalize(ch, None, 0, 255, cv2.NORM_MINMAX)
        s = lsd.detect(ch)[0]
        if s is not None:
            out.append(s.reshape(-1, 4))
    if not out:
        return np.zeros((0, 4), np.float32)
    s = np.concatenate(out).astype(np.float32)
    return s[np.hypot(s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]) > 0.03 * max(small.shape[:2])]


def _lines(seg: np.ndarray, centre: np.ndarray) -> np.ndarray:
    """Join pieces lying on the same line. Rows: angle (0..pi), offset from the centre, total length."""
    d = seg[:, 2:] - seg[:, :2]
    length = np.hypot(d[:, 0], d[:, 1])
    ang = np.arctan2(d[:, 1], d[:, 0]) % np.pi
    mid = (seg[:, :2] + seg[:, 2:]) / 2 - centre
    rho = -np.sin(ang) * mid[:, 0] + np.cos(ang) * mid[:, 1]
    used = np.zeros(len(seg), bool)
    lines = []
    for i in np.argsort(-length):
        if used[i]:
            continue
        da = np.abs((ang - ang[i] + np.pi / 2) % np.pi - np.pi / 2)
        # distance of each piece's middle from this line
        off = np.abs(-np.sin(ang[i]) * mid[:, 0] + np.cos(ang[i]) * mid[:, 1] - rho[i])
        same = ~used & (da < np.radians(4)) & (off < 3.0)
        used |= same
        p = (seg[same].reshape(-1, 2) - centre)
        weight = np.repeat(length[same], 2)
        m = np.average(p, axis=0, weights=weight)
        q = (p - m) * np.sqrt(weight)[:, None]
        _, vec = np.linalg.eigh(q.T @ q)
        a = float(np.arctan2(vec[1, 1], vec[0, 1]) % np.pi)
        lines.append((a, -np.sin(a) * m[0] + np.cos(a) * m[1], float(length[same].sum())))
    return np.array(lines, np.float32).reshape(-1, 3)


def _cross(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Crossing points of lines a and b (rows: angle, offset), relative to the centre."""
    det = np.sin(b[..., 0] - a[..., 0])
    det = np.where(np.abs(det) < 1e-4, 1e-4, det)
    x = (a[..., 1] * np.cos(b[..., 0]) - b[..., 1] * np.cos(a[..., 0])) / det
    y = (a[..., 1] * np.sin(b[..., 0]) - b[..., 1] * np.sin(a[..., 0])) / det
    return np.stack([x, y], axis=-1)


def _pairs(ln: np.ndarray, gap: float) -> tuple[np.ndarray, np.ndarray]:
    i, j = np.triu_indices(len(ln), 1)
    da = np.abs((ln[i, 0] - ln[j, 0] + np.pi / 2) % np.pi - np.pi / 2)
    flip = np.abs(ln[i, 0] - ln[j, 0]) > np.pi / 2  # the same direction written as 1 and 179 degrees
    dist = np.abs(ln[i, 1] - np.where(flip, -ln[j, 1], ln[j, 1]))
    ok = (da < np.radians(14)) & (dist > gap)
    return i[ok], j[ok]


def _candidates(small: np.ndarray, aspects: list[float], min_area: float) -> np.ndarray:
    h, w = small.shape[:2]
    centre = np.array([w / 2, h / 2], np.float32)
    seg = _segments(small)
    if len(seg) < 4:
        return np.zeros((0, 4, 2), np.float32)
    lines = _lines(seg, centre)
    lines = lines[np.argsort(-lines[:, 2])]
    # The card can lie at any angle: try the directions that carry the most line length.
    hist = np.zeros(18)
    np.add.at(hist, (lines[:, 0] / np.pi * 18).astype(int) % 18, lines[:, 2])
    power = hist + np.roll(hist, 1) + np.roll(hist, -1)
    power = power[:9] + power[9:]  # a direction together with the one at right angles to it
    out = []
    for k in np.argsort(-power)[:4]:
        base = (k + 0.5) * np.pi / 18

        def near(angle):
            return lines[np.abs((lines[:, 0] - angle + np.pi / 2) % np.pi - np.pi / 2) < np.radians(17)][:MAX_LINES]
        a, b = near(base), near(base + np.pi / 2)
        gap = 0.12 * min(h, w)
        (a1, a2), (b1, b2) = _pairs(a, gap), _pairs(b, gap)
        if not len(a1) or not len(b1):
            continue
        ia, ib = (g.ravel() for g in np.meshgrid(np.arange(len(a1)), np.arange(len(b1)), indexing="ij"))
        A1, A2, B1, B2 = a[a1[ia]], a[a2[ia]], b[b1[ib]], b[b2[ib]]
        out.append(_plausible(np.stack([_cross(A1, B1), _cross(A1, B2), _cross(A2, B2), _cross(A2, B1)], axis=1) + centre,
                              w, h, aspects, min_area))
    return np.concatenate(out) if out else np.zeros((0, 4, 2), np.float32)


def _sides(q: np.ndarray) -> np.ndarray:
    return np.linalg.norm(np.roll(q, -1, axis=1) - q, axis=2)


def _aspect_error(q: np.ndarray, aspects: list[float]) -> np.ndarray:
    s = _sides(q)
    u, v = (s[:, 0] + s[:, 2]) / 2, (s[:, 1] + s[:, 3]) / 2
    r = np.maximum(u, v) / np.maximum(np.minimum(u, v), 1.0)
    return np.min([np.abs(np.log(r / a)) for a in aspects], axis=0)


def _plausible(q: np.ndarray, w: int, h: int, aspects: list[float], min_area: float) -> np.ndarray:
    x, y = q[..., 0], q[..., 1]
    m = 0.02 * max(w, h)
    ok = ((x > -m) & (x < w + m) & (y > -m) & (y < h + m)).all(axis=1)
    q = q[ok]
    if not len(q):
        return q
    n = np.roll(q, -1, axis=1)
    area = np.abs((q[..., 0] * n[..., 1] - n[..., 0] * q[..., 1]).sum(axis=1)) / 2
    s = _sides(q)
    # Opposite sides stay close in length in any normal photo of a card.
    skew = np.maximum(np.abs(np.log(np.maximum(s[:, 0], 1) / np.maximum(s[:, 2], 1))),
                      np.abs(np.log(np.maximum(s[:, 1], 1) / np.maximum(s[:, 3], 1))))
    ok = (area > min_area * w * h) & (area < 0.97 * w * h) & (skew < 0.3) & (_aspect_error(q, aspects) < 0.2)
    return q[ok].astype(np.float32)


def _clockwise(q: np.ndarray) -> np.ndarray:
    n = np.roll(q, -1, axis=1)
    ccw = (q[..., 0] * n[..., 1] - n[..., 0] * q[..., 1]).sum(axis=1) < 0
    q = q.copy()
    q[ccw] = q[ccw][:, ::-1]
    return q


def _score(lab: np.ndarray, q: np.ndarray, aspects: list[float], ts: np.ndarray) -> np.ndarray:
    h, w = lab.shape[:2]
    start = q[:, :, None, :]
    step = np.roll(q, -1, axis=1)[:, :, None, :] - start
    pts = start + step * ts[None, None, :, None]                      # N x 4 x samples x 2
    d = step[:, :, 0, :]
    normal = np.stack([d[..., 1], -d[..., 0]], axis=-1)               # points out of a clockwise shape
    normal = (normal / np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-3))[:, :, None, :]

    def at(dist):
        p = pts + normal * dist
        x = np.clip(np.rint(p[..., 0]), 0, w - 1).astype(np.int32)
        y = np.clip(np.rint(p[..., 1]), 0, h - 1).astype(np.int32)
        return lab[y, x]
    step_px = 4.0
    inside, outside = at(-step_px), at(step_px)
    jump = np.linalg.norm(inside - outside, axis=-1)
    support = np.clip((jump - 8) / 16, 0, 1).mean(axis=2)             # share of each side that is an edge
    # One card colour all round: the typical colour just inside, and how much of the rim has it.
    rim = inside.reshape(len(q), -1, 3)
    med = np.median(rim, axis=1, keepdims=True)
    alike = np.clip(1.4 - np.linalg.norm(rim - med, axis=-1) / 28, 0, 1).mean(axis=1)
    out = at(2.5 * step_px).reshape(len(q), -1, 3)
    differs = np.clip((np.linalg.norm(out - med, axis=-1) - 12) / 24, 0, 1).mean(axis=1)
    area = np.abs((q[..., 0] * np.roll(q, -1, 1)[..., 1] - np.roll(q, -1, 1)[..., 0] * q[..., 1]).sum(1)) / 2 / (w * h)
    shape = np.clip(1 - _aspect_error(q, aspects) / 0.2, 0, 1)
    total = 0.28 * support.mean(axis=1) + 0.17 * support.min(axis=1) + 0.22 * alike + 0.20 * differs + 0.13 * shape
    return total + 0.05 * np.clip(area / 0.3, 0, 1)


def _refine(small: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """Slide each side a few pixels to the strongest edge and cross the sides again."""
    lab = cv2.cvtColor(cv2.GaussianBlur(small, (3, 3), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    h, w = lab.shape[:2]
    centre = np.array([w / 2, h / 2], np.float32)
    dists = np.arange(-5, 5.01, 0.5, dtype=np.float32)
    fitted = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        d = (b - a) / max(float(np.linalg.norm(b - a)), 1e-3)
        n = np.array([d[1], -d[0]], np.float32)
        base = a + (b - a) * _T[:, None]

        def at(off):
            p = base[:, None] + n * off[None, :, None]
            return cv2.remap(lab, p[..., 0].astype(np.float32), p[..., 1].astype(np.float32), cv2.INTER_LINEAR,
                             borderMode=cv2.BORDER_REPLICATE)
        jump = np.linalg.norm(at(dists + 1.5) - at(dists - 1.5), axis=-1)
        best = jump.argmax(axis=1)
        strong = jump.max(axis=1) > 14
        p = base + n * dists[best][:, None]
        if strong.sum() >= 8:
            vx, vy, x0, y0 = cv2.fitLine(p[strong].astype(np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
            ang, m = float(np.arctan2(vy, vx)), np.array([x0, y0]) - centre
            old = float(np.arctan2(d[1], d[0]))
            if abs((ang - old + np.pi / 2) % np.pi - np.pi / 2) < np.radians(3):
                fitted.append((ang, -np.sin(ang) * m[0] + np.cos(ang) * m[1]))
                continue
        ang, m = float(np.arctan2(d[1], d[0])), a - centre
        fitted.append((ang, -np.sin(ang) * m[0] + np.cos(ang) * m[1]))
    f = np.array(fitted, np.float32)
    new = _cross(np.roll(f, 1, axis=0), f) + centre
    return new.astype(np.float32) if np.abs(new - quad).max() < 14 else quad


def find_card_in_photo(img: np.ndarray, aspects: list[float], extra: list[np.ndarray] | None = None,
                       min_area: float = 0.04) -> tuple[np.ndarray | None, float]:
    """Four corners (clockwise, in photo pixels) and a 0..1 score, or (None, best score).
    `aspects` are the long/short proportions a card may have; `extra` are shapes found another way."""
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    h, w = img.shape[:2]
    scale = min(1.0, WORK / max(h, w))
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else img
    q = _candidates(small, aspects, min_area)
    if extra:
        e = _plausible(np.asarray(extra, np.float32).reshape(-1, 4, 2) * scale, small.shape[1], small.shape[0], aspects, min_area)
        q = np.concatenate([q, e])
    if not len(q):
        return None, 0.0
    q = _clockwise(q)
    lab = cv2.cvtColor(cv2.GaussianBlur(small, (5, 5), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    lab[..., 1:] *= 1.6  # colour separates a card from skin and cloth better than brightness
    if len(q) > 600:  # a rough look at every shape first, then a careful one at the best
        rough = np.concatenate([_score(lab, q[i:i + 4000], aspects, _T[1::4]) for i in range(0, len(q), 4000)])
        q = q[np.argsort(-rough)[:600]]
    scores = _score(lab, q, aspects, _T)
    best = int(scores.argmax())
    score = float(min(scores[best], 1.0))
    if score < MIN_SCORE:
        return None, score
    return _refine(small, q[best]) / scale, score
