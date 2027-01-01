"""Home: every part of CopyDesk as one grid of tiles, like the menu of a phone."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from . import icons
from . import theme as T
from .responsive import AutoGrid, WrapRow

# section title, icon colour, light square behind the icon, screens
SECTIONS = [
    ("Copies, photos and scans", "#2447A8", "#E6EEFF",
     ("counter", "id_copy", "passport", "scan_pdf", "pdf_tools", "print_inbox", "pvc", "id_batch", "portal")),
    ("Forms and typing", "#0F766E", "#DDF4F1", ("forms", "templates", "cards", "urdu", "bulk_cards", "school_paper", "customers", "jobs", "checklists", "links")),
    ("Shop and accounts", "#B45309", "#FDF0DC",
     ("customers_book", "ledger", "cash", "stock", "shop_today", "savings", "expenses", "settings")),
]


class HomeTile(QPushButton):
    """A square button: icon on top, name under it. The name may take two lines."""

    def __init__(self, key: str, name: str, colour: str, tint: str):
        super().__init__()
        self.setObjectName("HomeTile")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(T._tr(name))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 12, 6, 8)
        lay.setSpacing(6)
        pic = QLabel()
        pic.setFixedSize(60, 60)
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pic.setPixmap(icons.pixmap(key, 34, colour))
        pic.setStyleSheet(f"QLabel {{ background: {tint}; border-radius: 16px; }} QLabel:disabled {{ background: #EEF0F4; }}")
        lay.addWidget(pic, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.name = T.label(name, "TileName", wrap=True)
        self.name.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        lay.addWidget(self.name, 1)
        for w in (pic, self.name):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setMinimumHeight(132)


class HomeScreen(QWidget):
    def __init__(self, names: dict[str, str], go, feedback):
        super().__init__()
        self.tiles: dict[str, HomeTile] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 12)
        root.setSpacing(8)
        for title, colour, tint, keys in SECTIONS:
            root.addWidget(T.label(title, "H2"))
            grid = AutoGrid(cell=148, most=8, spacing=10, even=True)
            for key in keys:
                b = HomeTile(key, names[key], colour, tint)
                b.clicked.connect(lambda _=False, k=key: go(k))
                self.tiles[key] = b
                grid.addWidget(b)
            root.addLayout(grid)
            root.addSpacing(4)
        root.addStretch(1)
        foot = WrapRow()
        self.who = T.label("", "Muted")
        foot.addWidget(self.who)
        foot.addStretch(1)
        fb = T.button("Send feedback", "ghost", feedback)
        fb.setIcon(icons.icon("feedback", T.PRI))
        fb.setText(" " + fb.text())
        foot.addWidget(fb)
        root.addLayout(foot)
