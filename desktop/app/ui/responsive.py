"""Layouts that fit any screen: rows that wrap, grids that choose their own number of columns, and pages
that scroll. Counter PCs are often 1366 x 768, so nothing may depend on a wide or tall window."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QRect, QSize, Qt
from PySide6.QtWidgets import (QFrame, QLabel, QLayout, QScrollArea, QSizePolicy, QSpacerItem, QStackedWidget,
                               QStyle, QWidget)


class _FlowBase(QLayout):
    """Shared parts of WrapRow and AutoGrid: item storage and height-for-width."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8):
        super().__init__()
        self._items: list = []
        self._opts: list[tuple[int, int]] = []   # stretch, wanted width
        self._next = (0, 0)
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)
        if parent is not None:
            parent.setLayout(self)

    # ---- QLayout
    def addItem(self, item):  # noqa: N802
        self._items.append(item)
        self._opts.append(self._next)
        self._next = (0, 0)
        self.invalidate()

    def count(self):
        return len(self._items)

    def itemAt(self, i):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):  # noqa: N802
        if not 0 <= i < len(self._items):
            return None
        self._opts.pop(i)
        item = self._items.pop(i)
        self.invalidate()
        return item

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, w):  # noqa: N802
        m = self.contentsMargins()
        rows = self._rows(max(1, w - m.left() - m.right()))
        return sum(h for h, _ in rows) + self.spacing() * max(0, len(rows) - 1) + m.top() + m.bottom()

    def minimumSize(self):  # noqa: N802
        m = self.contentsMargins()
        s = QSize(0, 0)
        for it in self._shown():
            s = s.expandedTo(it.minimumSize())
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def setGeometry(self, rect):  # noqa: N802
        super().setGeometry(rect)
        area = rect.marginsRemoved(self.contentsMargins())
        rows = self._rows(max(1, area.width()))
        if not rows:
            return
        spare = area.height() - sum(h for h, _ in rows) - self.spacing() * (len(rows) - 1)
        more = self._share_height(spare, len(rows))
        way = self.parentWidget().layoutDirection() if self.parentWidget() else Qt.LayoutDirection.LeftToRight
        y = area.y()
        for h, cells in rows:
            h += more
            for it, x, w in cells:
                if isinstance(it, QSpacerItem):
                    continue
                ih = self._item_height(it, w, h)
                r = QRect(area.x() + x, y + (h - ih) // 2, w, ih)
                it.setGeometry(QStyle.visualRect(way, area, r))
            y += h + self.spacing()

    # ---- helpers
    def _shown(self):
        return [it for it in self._items if not isinstance(it, QSpacerItem) and not it.isEmpty()]

    @staticmethod
    def _wanted_height(it, w: int) -> int:
        h = it.heightForWidth(w) if it.hasHeightForWidth() else it.sizeHint().height()
        return max(h, it.minimumSize().height())

    def _share_height(self, spare: int, n: int) -> int:
        return 0

    def _item_height(self, it, w: int, row_h: int) -> int:
        return row_h

    def _rows(self, width: int):
        """[(row height, [(item, x, width)])] for this width."""
        raise NotImplementedError


class WrapRow(_FlowBase):
    """A row whose items move to the next line when they don't fit.

    fill=False: for buttons and fields; each keeps its own height.
    fill=True: for cards and columns; they share the full height and start from their narrowest width.
    addWidget(w, stretch, width): `stretch` shares the spare width, `width` is the width to start from."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8, fill: bool = False):
        super().__init__(parent, spacing)
        self.fill = fill

    def addWidget(self, w, stretch: int = 0, width: int = 0):  # noqa: N802
        self._next = (stretch, width)
        super().addWidget(w)

    def addStretch(self, stretch: int = 1):  # noqa: N802
        self._next = (stretch, 0)
        self.addItem(QSpacerItem(0, 0))

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation.Horizontal | Qt.Orientation.Vertical if self.fill else Qt.Orientation.Horizontal

    def sizeHint(self):  # noqa: N802
        m = self.contentsMargins()
        shown = [(it, o) for it, o in zip(self._items, self._opts) if not isinstance(it, QSpacerItem) and not it.isEmpty()]
        w = sum(self._base(it, o[1]) for it, o in shown) + self.spacing() * max(0, len(shown) - 1)
        return QSize(w + m.left() + m.right(), self.heightForWidth(w + m.left() + m.right()))

    def _base(self, it, want: int) -> int:
        low = it.minimumSize().width()
        if not want:
            want = low if self.fill else it.sizeHint().width()
        return max(low, min(want, it.maximumSize().width()))

    def _share_height(self, spare: int, n: int) -> int:
        if not self.fill:
            return 0
        return spare // n if n == 1 or spare > 0 else 0

    def _item_height(self, it, w: int, row_h: int) -> int:
        return row_h if self.fill else min(row_h, self._wanted_height(it, w))

    def _rows(self, width: int):
        gap = self.spacing()
        lines, cur, used = [], [], 0
        for it, (stretch, want) in zip(self._items, self._opts):
            if isinstance(it, QSpacerItem):
                cur.append([it, 0, stretch])
                continue
            if it.isEmpty():
                continue
            base = min(self._base(it, want), max(width, it.minimumSize().width()))
            has = any(not isinstance(c[0], QSpacerItem) for c in cur)
            if has and used + gap + base > width:
                lines.append(cur)
                cur, used, has = [], 0, False
            used += base + (gap if has else 0)
            cur.append([it, base, stretch])
        if any(not isinstance(c[0], QSpacerItem) for c in cur):
            lines.append(cur)
        out = []
        for line in lines:
            real = [c for c in line if not isinstance(c[0], QSpacerItem)]
            spare = width - sum(c[1] for c in real) - gap * (len(real) - 1)
            grow = [c for c in line if c[2] > 0] or (real if self.fill else [])
            while spare > 0 and grow:
                total = sum(max(1, c[2]) for c in grow)
                full, given = [], 0
                for c in grow:
                    add = spare * max(1, c[2]) // total
                    room = spare if isinstance(c[0], QSpacerItem) else c[0].maximumSize().width() - c[1]
                    if add >= room:
                        add = max(0, room)
                        full.append(c)
                    c[1] += add
                    given += add
                spare -= given
                grow = [c for c in grow if c not in full]
                if not full or given == 0 and not grow:
                    break
            x, cells, height = 0, [], 0
            for it, w, _ in line:
                cells.append((it, x, w))
                if isinstance(it, QSpacerItem):
                    x += w
                    continue
                x += w + gap
                if self.fill and len(lines) == 1 and isinstance(it.widget(), ScrollColumn):
                    height = max(height, it.minimumSize().height())   # scrolls by itself beside its neighbours
                else:
                    height = max(height, self._wanted_height(it, w))
            out.append((height, cells))
        return out


class AutoGrid(_FlowBase):
    """Equal cells in as many columns as fit (at least `cell` wide each, at most `most` columns)."""

    def __init__(self, parent: QWidget | None = None, cell: int = 140, most: int = 12, spacing: int = 8,
                 even: bool = False):
        super().__init__(parent, spacing)
        self.cell, self.most = cell, most
        self.even = even   # a short row keeps the cell width of a full one, so grids on one page line up

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation.Horizontal

    def sizeHint(self):  # noqa: N802
        m = self.contentsMargins()
        n = max(1, min(self.most, len(self._shown())))
        w = n * self.cell + (n - 1) * self.spacing() + m.left() + m.right()
        return QSize(w, self.heightForWidth(w))

    def _rows(self, width: int):
        shown, gap = self._shown(), self.spacing()
        if not shown:
            return []
        cell = max(self.cell, max(it.minimumSize().width() for it in shown))
        n = max(1, min(self.most, self.most if self.even else len(shown), (width + gap) // (cell + gap)))
        w = (width - gap * (n - 1)) // n
        out = []
        for i in range(0, len(shown), n):
            row = shown[i:i + n]
            out.append((max(self._wanted_height(it, w) for it in row), [(it, k * (w + gap), w) for k, it in enumerate(row)]))
        return out


class PageScroll(QScrollArea):
    """Holds one page. The page fills the window when it fits; otherwise scroll bars appear."""

    def __init__(self, page: QWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("PageScroll")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setWidget(page)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(260, 160)


def shrinkable(view: QWidget, least: int = 110) -> QWidget:
    """A list or table that scrolls inside itself: it gives up height before the page has to scroll."""
    p = view.sizePolicy()
    p.setVerticalPolicy(QSizePolicy.Policy.Ignored)
    view.setSizePolicy(p)
    view.setMinimumHeight(least)
    return view


class ScrollColumn(PageScroll):
    """A column that scrolls by itself while it stands beside others, and shows in full when they are stacked."""

    MIN_HEIGHT = 260

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Type.LayoutRequest and obj is self.widget():
            self.updateGeometry()   # the content grew or shrank: the row beside it measures again
        return super().eventFilter(obj, ev)

    def _bar(self) -> int:
        return self.verticalScrollBar().sizeHint().width()

    def minimumSizeHint(self):  # noqa: N802
        return QSize(self.widget().minimumSizeHint().width() + self._bar(), self.MIN_HEIGHT)

    def sizeHint(self):  # noqa: N802
        s = self.widget().sizeHint()
        return QSize(s.width() + self._bar(), max(self.MIN_HEIGHT, s.height()))

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, w):  # noqa: N802
        p = self.widget()
        return max(self.MIN_HEIGHT, p.heightForWidth(w) if p.hasHeightForWidth() else p.sizeHint().height())


class PageStack(QStackedWidget):
    """Stacked screens, each in its own PageScroll. Callers keep passing and getting the screens themselves."""

    def addWidget(self, page):  # noqa: N802
        return super().addWidget(PageScroll(page))

    def currentWidget(self):  # noqa: N802
        area = super().currentWidget()
        return area.widget() if area is not None else None

    def setCurrentWidget(self, page):  # noqa: N802
        for i in range(self.count()):
            if self.widget(i).widget() is page:
                self.setCurrentIndex(i)
                return

    def minimumSizeHint(self):  # noqa: N802
        return QSize(260, 160)


class PicLabel(QLabel):
    """A picture up to width x height that shrinks, in proportion, when there is less room."""

    def __init__(self, width: int, height: int, text: str = ""):
        super().__init__(text)
        self._w, self._h = width, height
        self._full = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMaximumSize(width, height)
        p = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        p.setHeightForWidth(True)
        self.setSizePolicy(p)

    def sizeHint(self):  # noqa: N802
        return QSize(self._w, self._h)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(self._w // 2, self._h // 2)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, w):  # noqa: N802
        return min(self._h, max(1, w) * self._h // self._w)

    def setPixmap(self, pm):  # noqa: N802
        self._full = pm if pm is not None and not pm.isNull() else None
        self._fit()

    def setText(self, text):  # noqa: N802
        self._full = None
        super().setText(text)

    def clear(self):
        self._full = None
        super().clear()

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if self._full is not None:
            self._fit()

    def _fit(self):
        if self._full is None:
            super().clear()
            return
        pm, room = self._full, self.contentsRect().size()
        if pm.width() > room.width() or pm.height() > room.height():
            pm = pm.scaled(room, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        super().setPixmap(pm)


def fit_window(win: QWidget) -> None:
    """Keep a window or dialog inside the usable part of its screen (without the taskbar)."""
    scr = win.screen()
    if scr is None or win.isMaximized() or win.isFullScreen():
        return
    room = scr.availableGeometry()
    frame = win.frameGeometry()
    edge_w, edge_h = frame.width() - win.width(), frame.height() - win.height()
    w, h = min(win.width(), room.width() - edge_w), min(win.height(), room.height() - edge_h)
    if (w, h) != (win.width(), win.height()):
        win.resize(w, h)
        frame = win.frameGeometry()
    x = max(room.left(), min(frame.x(), room.right() + 1 - frame.width()))
    y = max(room.top(), min(frame.y(), room.bottom() + 1 - frame.height()))
    if (x, y) != (frame.x(), frame.y()):
        win.move(x, y)
