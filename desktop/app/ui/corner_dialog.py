"""Set a card's four corners by hand: drag each dot onto a corner of the card in the photo."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from ..modules.cnic_copy.detect import order_corners
from . import theme as T


def usable(corners: np.ndarray) -> bool:
    """The four corners make a proper four-sided shape, not a folded or flat one."""
    c = order_corners(corners)
    n, p = np.roll(c, -1, axis=0) - c, c - np.roll(c, 1, axis=0)
    turn = p[:, 0] * n[:, 1] - p[:, 1] * n[:, 0]
    return bool((turn > 0).all() and np.linalg.norm(n, axis=1).min() > 20)


class CornerView(QWidget):
    PAD = 14

    def __init__(self, img: np.ndarray, corners: np.ndarray | None):
        super().__init__()
        self.setMinimumSize(320, 240)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.img_h, self.img_w = img.shape[:2]
        self.pix = T.bgr_to_pixmap(img, 1600, 1600)
        self.full = T.bgr_to_pixmap(img)
        self.drag: int | None = None
        self.set_corners(corners)

    def set_corners(self, corners: np.ndarray | None) -> None:
        if corners is None:  # a card shape in the middle to start from
            w, h = self.img_w, self.img_h
            corners = np.array([[w * .2, h * .2], [w * .8, h * .2], [w * .8, h * .8], [w * .2, h * .8]])
        self.corners = np.clip(np.asarray(corners, np.float32).reshape(4, 2), 0, [self.img_w - 1, self.img_h - 1])
        self.update()

    def _area(self) -> QRectF:
        w, h = max(1, self.width() - 2 * self.PAD), max(1, self.height() - 2 * self.PAD)
        s = min(w / self.img_w, h / self.img_h)
        return QRectF((self.width() - self.img_w * s) / 2, (self.height() - self.img_h * s) / 2, self.img_w * s, self.img_h * s)

    def to_screen(self, p) -> QPointF:
        a = self._area()
        return QPointF(a.x() + p[0] / self.img_w * a.width(), a.y() + p[1] / self.img_h * a.height())

    def to_photo(self, q: QPointF) -> tuple[float, float]:
        a = self._area()
        return (min(max((q.x() - a.x()) / a.width(), 0), 1) * (self.img_w - 1),
                min(max((q.y() - a.y()) / a.height(), 0), 1) * (self.img_h - 1))

    def mousePressEvent(self, e):
        d = [(self.to_screen(c) - e.position()).manhattanLength() for c in self.corners]
        self.drag = int(np.argmin(d))  # the nearest dot jumps to the click
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            self.corners[self.drag] = self.to_photo(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        self.drag = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(self._area(), self.pix, QRectF(self.pix.rect()))
        pts = [self.to_screen(c) for c in self.corners]
        p.setPen(QPen(QColor("#1FA35C"), 2))
        p.drawPolygon(QPolygonF([self.to_screen(c) for c in order_corners(self.corners)]))
        p.setBrush(QColor(255, 255, 255, 170))
        for q in pts:
            p.drawEllipse(q, 9, 9)
        if self.drag is not None:
            self._magnify(p, self.corners[self.drag], pts[self.drag])
        p.end()

    def _magnify(self, p: QPainter, corner, at: QPointF):
        """A close-up of the corner being dragged, in the opposite top corner of the photo."""
        size = min(150.0, self.width() * 0.3)
        x = 8.0 if at.x() > self.width() / 2 else self.width() - size - 8
        box = QRectF(x, 8, size, size)
        r = max(self.img_w, self.img_h) * 0.03
        p.fillRect(box, QColor("#111111"))
        p.drawPixmap(box, self.full, QRectF(corner[0] - r, corner[1] - r, 2 * r, 2 * r))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(box)
        c = box.center()
        p.drawLine(QPointF(c.x() - 12, c.y()), QPointF(c.x() + 12, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - 12), QPointF(c.x(), c.y() + 12))


class CornerDialog(QDialog):
    """.corners holds the 4 x 2 photo positions after accept."""

    def __init__(self, img: np.ndarray, corners: np.ndarray | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Set corners")
        self.corners: np.ndarray | None = None
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Drag the four dots onto the corners of the card. If the corner is rounded or under a "
                              "finger, put the dot where the two edges would meet.", "Muted", wrap=True))
        self.view = CornerView(img, corners)
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(T.button("Cancel", "", self.reject))
        row.addWidget(T.button("Use these corners", "primary", self._ok))
        lay.addLayout(row)
        room = self.screen().availableGeometry()
        self.resize(min(900, int(room.width() * 0.9)), min(700, int(room.height() * 0.85)))

    def _ok(self):
        if not usable(self.view.corners):
            T.warn(self, "Put one dot on each corner of the card.")
            return
        self.corners = order_corners(self.view.corners)
        self.accept()
