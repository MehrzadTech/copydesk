"""Look and feel taken from the CopyDesk Figma file: navy sidebar, light grey canvas, white
cards, blue primary, green/amber/red status colours, Inter-like sans and Nastaliq for Urdu."""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QFont, QFontDatabase, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractSpinBox, QComboBox, QFrame, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QSizePolicy, QStyledItemDelegate, QTableView, QVBoxLayout, QWidget)

from .. import config
from .responsive import WrapRow

PRI = "#2447A8"
PRI_LIGHT = "#E6EEFF"
BG = "#F3F5F9"
LINE = "#DDE2EC"
TEXT = "#1B2230"
MUTED = "#5B6478"
OK = "#1E8A4C"
WARN = "#C77700"
BAD = "#C8372D"
DARK = "#0F1B3D"
AMBER = "#F2A541"
STATUS_COL = {"waiting": "#5B6478", "working": PRI, "ready": OK, "delivered": "#8A93A6", "cancelled": BAD}

# Rush hour: text is 15 px or more, and everything to tap is about 40 px high, on every screen.
TEXT_PX = 15
SMALL_PX = 13          # notes, chips
BOX_H = 40             # least height of buttons, fields and dropdowns
ROW_H = 40             # rows of tables
_PIC = (config.assets_dir() / "icons" / "ui").as_posix()

QSS = f"""
* {{ font-family: 'Inter', 'Segoe UI', 'Noto Sans', sans-serif; font-size: {TEXT_PX}px; color: {TEXT}; }}
QMainWindow, QDialog, #Canvas {{ background: {BG}; }}
#Sidebar {{ background: {DARK}; }}
#Sidebar QPushButton {{ color: #C9D1E0; background: transparent; border: none; text-align: left;
    padding: 7px 14px; border-radius: 8px; }}
#Sidebar QPushButton:hover {{ background: #1E2C57; color: white; }}
#Sidebar QPushButton:checked {{ background: {PRI}; color: white; font-weight: 600; }}
#Sidebar QPushButton:disabled {{ color: #4A5577; }}
#Brand {{ color: white; font-size: 18px; font-weight: 700; padding: 18px 16px 4px 16px; }}
#BrandSub {{ color: #AEB8D6; font-size: 11px; padding: 0 16px 14px 16px; }}
#Card {{ background: white; border: 1px solid {LINE}; border-radius: 12px; }}
#TopBar {{ background: white; border-bottom: 1px solid {LINE}; }}
#BrandTop {{ font-size: 19px; font-weight: 700; color: {DARK}; }}
#ShopTop {{ font-size: 14px; font-weight: 600; color: {PRI}; }}
#HomeTile {{ background: white; border: 1px solid {LINE}; border-radius: 14px; padding: 0; }}
#HomeTile:hover, #HomeTile:focus {{ border: 2px solid {PRI}; background: #F7F9FF; }}
#HomeTile:pressed {{ background: {PRI_LIGHT}; }}
#HomeTile:disabled {{ background: #F7F8FB; }}
#TileName {{ font-size: {TEXT_PX}px; font-weight: 600; }}
#TileName:disabled {{ color: #A9B2C4; }}
QPushButton[kind="token"] {{ background: {PRI_LIGHT}; border: none; color: {PRI}; font-weight: 600; }}
#Banner {{ background: #FFF2D9; border-bottom: 1px solid {AMBER}; }}
#Banner QLabel {{ color: #7A4A00; }}
#BannerBad {{ background: #FDE8E6; border-bottom: 1px solid {BAD}; }}
#BannerBad QLabel {{ color: {BAD}; }}
QLabel#H1 {{ font-size: 22px; font-weight: 700; }}
QLabel#H2 {{ font-size: 17px; font-weight: 600; }}
QLabel#Muted {{ color: {MUTED}; font-size: {SMALL_PX}px; }}
QLabel#Big {{ font-size: 28px; font-weight: 700; }}
QPushButton {{ background: white; border: 1px solid #C9D1E0; border-radius: 8px; padding: 9px 14px; }}
QPushButton:hover {{ border-color: {PRI}; }}
QPushButton:disabled {{ color: #A9B2C4; background: #F7F8FB; }}
QPushButton[kind="primary"] {{ background: {PRI}; color: white; border: none; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: #1E3C8F; }}
QPushButton[kind="success"] {{ background: {OK}; color: white; border: none; font-weight: 600; }}
QPushButton[kind="danger"] {{ background: {BAD}; color: white; border: none; font-weight: 600; }}
QPushButton[kind="ghost"] {{ background: transparent; border: none; color: {PRI}; }}
QPushButton[kind="tile"] {{ background: white; border: 1px solid {LINE}; border-radius: 12px; padding: 12px;
    font-size: {TEXT_PX}px; font-weight: 600; text-align: left; }}
QPushButton[kind="tile"]:hover {{ border: 2px solid {PRI}; background: {PRI_LIGHT}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit, QTextEdit {{
    background: white; border: 1px solid #C9D1E0; border-radius: 8px; padding: 8px 10px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{ border: 2px solid {PRI}; }}
QTableWidget, QListWidget, QTreeWidget {{ background: white; border: 1px solid {LINE}; border-radius: 8px;
    gridline-color: #EDEFF3; selection-background-color: {PRI_LIGHT}; selection-color: {TEXT}; }}
QHeaderView::section {{ background: #F7F8FB; border: none; border-bottom: 1px solid {LINE}; padding: 9px 6px;
    font-weight: 600; color: {MUTED}; }}
QTabWidget::pane {{ border: 1px solid {LINE}; border-radius: 8px; background: white; }}
QTabBar::tab {{ padding: 11px 15px; background: transparent; }}
QTabBar::tab:selected {{ color: {PRI}; border-bottom: 3px solid {PRI}; font-weight: 600; }}
QCheckBox, QRadioButton {{ spacing: 9px; padding: 5px 0; }}
QCheckBox::indicator, QRadioButton::indicator, QAbstractItemView::indicator {{ width: 20px; height: 20px;
    border: 2px solid #8A97B1; background: white; border-radius: 5px; }}
QRadioButton::indicator {{ border-radius: 12px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover, QAbstractItemView::indicator:hover {{ border-color: {PRI}; }}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{ background: {PRI}; border-color: {PRI};
    image: url("{_PIC}/check.png"); }}
QRadioButton::indicator:checked {{ background: {PRI}; border-color: {PRI}; image: url("{_PIC}/dot.png"); }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: #C9D1E0; background: #EEF0F4; }}
QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled {{ background: #A9B2C4; }}
QComboBox {{ padding-right: 34px; }}
QComboBox::drop-down {{ subcontrol-origin: border; subcontrol-position: center right; width: 32px; border: none; }}
QComboBox::down-arrow {{ image: url("{_PIC}/down.png"); width: 18px; height: 18px; }}
QComboBox::down-arrow:disabled {{ image: url("{_PIC}/down-off.png"); }}
QComboBox QAbstractItemView {{ background: white; border: 1px solid #C9D1E0; outline: 0;
    selection-background-color: {PRI_LIGHT}; selection-color: {TEXT}; }}
QComboBox QAbstractItemView::item {{ min-height: 36px; padding: 0 8px; }}
QAbstractSpinBox {{ padding-right: 30px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 28px;
    background: #F3F6FD; border: none; border-left: 1px solid #C9D1E0; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 7px; margin: 1px 1px 0 0; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 7px; margin: 0 1px 1px 0; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {PRI_LIGHT}; }}
QAbstractSpinBox::up-arrow {{ image: url("{_PIC}/up.png"); width: 15px; height: 15px; }}
QAbstractSpinBox::down-arrow {{ image: url("{_PIC}/down.png"); width: 15px; height: 15px; }}
QAbstractSpinBox::up-arrow:off, QAbstractSpinBox::up-arrow:disabled {{ image: url("{_PIC}/up-off.png"); }}
QAbstractSpinBox::down-arrow:off, QAbstractSpinBox::down-arrow:disabled {{ image: url("{_PIC}/down-off.png"); }}
QDateEdit::drop-down {{ subcontrol-origin: border; subcontrol-position: center right; width: 30px; border: none; }}
QDateEdit::down-arrow {{ image: url("{_PIC}/down.png"); width: 16px; height: 16px; }}
QListWidget::item {{ padding: 7px 4px; }}
QTreeWidget::item {{ padding: 7px 2px; }}
QTableWidget::item {{ padding: 0 6px; }}
QSlider:horizontal {{ min-height: 26px; }}
QSlider::groove:horizontal {{ height: 6px; background: #D5DBE8; border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 22px; margin: -8px 0; border-radius: 11px; background: {PRI}; }}
QSlider::handle:horizontal:disabled {{ background: #A9B2C4; }}
#PageScroll, #PageScroll > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: #E9EDF5; width: 16px; margin: 0; border: none; }}
QScrollBar:horizontal {{ background: #E9EDF5; height: 16px; margin: 0; border: none; }}
QScrollBar::handle {{ background: #A3AEC6; border-radius: 6px; margin: 2px; }}
QScrollBar::handle:vertical {{ min-height: 36px; }}
QScrollBar::handle:horizontal {{ min-width: 36px; }}
QScrollBar::handle:hover {{ background: {PRI}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
#Sidebar QScrollBar:vertical {{ background: #1A2850; width: 10px; }}
#Sidebar QScrollBar::handle {{ background: #5A6A9A; }}
QToolTip {{ background: {DARK}; color: white; border: none; padding: 4px; }}
"""

# Urdu and Sindhi: the Arabic script needs larger text, but its lines are taller already, so less padding
# gives the same height. The style sheet does not mirror left and right padding by itself.
QSS_RTL = f"""
* {{ font-family: 'Segoe UI', 'Noto Naskh Arabic', 'Tahoma', 'Arial'; font-size: 16px; }}
QPushButton {{ padding: 5px 13px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit {{ padding: 4px 10px; }}
QComboBox {{ padding: 4px 10px 4px 34px; }}
QAbstractSpinBox {{ padding: 4px 10px 4px 32px; }}
QHeaderView::section {{ padding: 5px 6px; }}
QTabBar::tab {{ padding: 7px 14px; }}
"""


def load_fonts() -> None:
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if getattr(app, "_copydesk_fonts_loaded", False):
        return
    d = config.assets_dir() / "fonts"
    if d.exists():
        for f in d.glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))
        if app is not None:
            app._copydesk_fonts_loaded = True


def urdu_font(size: int = 15) -> QFont:
    fams = set(QFontDatabase.families())
    for fam in ("Noto Nastaliq Urdu", "Jameel Noori Nastaleeq", "Urdu Typesetting", "Noto Naskh Arabic"):
        if fam in fams:
            return QFont(fam, size)
    return QFont("Arial", size)


class Roomy(QObject):
    """What the style sheet can't reach: taller table rows and lines in open dropdowns, and one least height
    for everything to tap, whatever font Windows picks for the language."""

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.Type.Polish:
            if isinstance(obj, QTableView):
                obj.verticalHeader().setDefaultSectionSize(ROW_H)
                obj.horizontalHeader().setMinimumSectionSize(40)   # Qt asks about 100 px per column in Urdu
            elif isinstance(obj, QComboBox):
                obj.setItemDelegate(QStyledItemDelegate(obj))   # the default one ignores the style sheet
            if isinstance(obj, (QPushButton, QLineEdit, QComboBox, QAbstractSpinBox)) \
                    and not isinstance(obj.parent(), (QComboBox, QAbstractSpinBox)):
                obj.setMinimumHeight(max(BOX_H, obj.minimumHeight()))
        return False


def apply(app) -> None:
    """The look of the whole app: call once, before the first window."""
    app.setStyleSheet(QSS)
    if not hasattr(app, "_roomy"):
        app._roomy = Roomy(app)
        app.installEventFilter(app._roomy)


# ------------------------------------------------------------------ small widgets

def card(parent: QWidget | None = None, title: str | None = None, sub: str | None = None,
         margins: int = 16) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame(parent)
    f.setObjectName("Card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(margins, margins, margins, margins)
    lay.setSpacing(10)
    if title:
        h = WrapRow(spacing=6)
        t = QLabel(_tr(title))
        t.setObjectName("H2")
        h.addWidget(t)
        if sub:
            s = QLabel(_tr(sub))
            s.setObjectName("Muted")
            h.addWidget(s)
        lay.addLayout(h)
    return f, lay


def button(text: str, kind: str = "", slot=None, tip: str = "") -> QPushButton:
    b = QPushButton(_tr(text).replace("&", "&&"))
    if kind:
        b.setProperty("kind", kind)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(_tr(tip))
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(_tr(text))
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def logo(size: int) -> QLabel:
    lab = QLabel()
    pm = QPixmap(str(config.assets_dir() / "icons" / "copydesk.png"))
    if not pm.isNull():
        pm = pm.scaled(size * 2, size * 2, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pm.setDevicePixelRatio(2)
        lab.setPixmap(pm)
    lab.setFixedSize(size, size)
    return lab


def tint(colour: str) -> str:
    """The colour, very light (Qt writes the transparency first: #AARRGGBB)."""
    return f"#22{colour[1:]}"


def chip(text: str, colour: str = PRI) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet(f"background: {tint(colour)}; color: {colour}; border-radius: 9px; padding: 2px 9px; "
                      f"font-size: {SMALL_PX}px; font-weight: 600;")
    lab.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return lab


def page_header(title: str, sub: str = "") -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 6)
    lay.setSpacing(2)
    lay.addWidget(label(title, "H1"))
    if sub:
        lay.addWidget(label(sub, "Muted", wrap=True))
    return w


def bgr_to_pixmap(img: np.ndarray, max_w: int | None = None, max_h: int | None = None) -> QPixmap:
    if img is None:
        return QPixmap()
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    qimg = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    pm = QPixmap.fromImage(qimg)
    if max_w or max_h:
        pm = pm.scaled(max_w or 10_000, max_h or 10_000, Qt.AspectRatioMode.KeepAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    return pm


def _tr(text):
    from .. import i18n  # noqa: PLC0415
    return i18n.tr(text)


# Rush hour: notices never stop the counter. info() and warn() show a strip at the bottom of the
# window that goes away by itself (click it to close); only ask() still waits for an answer.

def toast(parent, text: str, kind: str = "info", ms: int = 0) -> None:
    from PySide6.QtCore import QTimer  # noqa: PLC0415
    win = parent.window() if parent is not None else None
    if win is None or not win.isVisible():
        (QMessageBox.warning if kind == "warn" else QMessageBox.information)(parent, "CopyDesk", text)
        return
    col = {"warn": WARN, "ok": OK}.get(kind, PRI)
    lab = QLabel(text, win)
    lab.setWordWrap(True)
    lab.setStyleSheet(f"background: {col}; color: white; border-radius: 10px; padding: 12px 18px; font-size: {TEXT_PX}px;")
    fm = lab.fontMetrics()
    lab.setFixedWidth(min(560, max(220, win.width() - 80), fm.horizontalAdvance(text) + 48))
    lab.adjustSize()
    stack = [w for w in win.findChildren(QLabel, "Toast") if w.isVisible()]
    y = win.height() - 24 - lab.height() - sum(w.height() + 8 for w in stack)
    lab.setObjectName("Toast")
    lab.move(max(16, (win.width() - lab.width()) // 2), max(16, y))
    lab.setCursor(Qt.CursorShape.PointingHandCursor)
    lab.mousePressEvent = lambda _e: lab.deleteLater()
    lab.show()
    lab.raise_()
    QTimer.singleShot(ms or min(9000, 3500 + 45 * len(text)), lab.deleteLater)


def info(parent, text: str, title: str = "CopyDesk") -> None:
    toast(parent, _tr(text), "info")


def warn(parent, text: str, title: str = "CopyDesk") -> None:
    toast(parent, _tr(text), "warn")


def ask(parent, text: str, title: str = "CopyDesk") -> bool:
    return QMessageBox.question(parent, title, _tr(text)) == QMessageBox.StandardButton.Yes
