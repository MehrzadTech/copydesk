"""Look and feel taken from the CopyDesk Figma file: navy sidebar, light grey canvas, white
cards, blue primary, green/amber/red status colours, Inter-like sans and Nastaliq for Urdu."""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QImage, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from .. import config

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

QSS = f"""
* {{ font-family: 'Inter', 'Segoe UI', 'Noto Sans', sans-serif; font-size: 13px; color: {TEXT}; }}
QMainWindow, QDialog, #Canvas {{ background: {BG}; }}
#Sidebar {{ background: {DARK}; }}
#Sidebar QPushButton {{ color: #C9D1E0; background: transparent; border: none; text-align: left;
    padding: 9px 16px; border-radius: 8px; font-size: 13px; }}
#Sidebar QPushButton:hover {{ background: #1E2C57; color: white; }}
#Sidebar QPushButton:checked {{ background: {PRI}; color: white; font-weight: 600; }}
#Sidebar QPushButton:disabled {{ color: #4A5577; }}
#Brand {{ color: white; font-size: 18px; font-weight: 700; padding: 18px 16px 4px 16px; }}
#BrandSub {{ color: #AEB8D6; font-size: 11px; padding: 0 16px 14px 16px; }}
#Card {{ background: white; border: 1px solid {LINE}; border-radius: 12px; }}
#Banner {{ background: #FFF2D9; border-bottom: 1px solid {AMBER}; }}
#Banner QLabel {{ color: #7A4A00; }}
#BannerBad {{ background: #FDE8E6; border-bottom: 1px solid {BAD}; }}
#BannerBad QLabel {{ color: {BAD}; }}
QLabel#H1 {{ font-size: 20px; font-weight: 700; }}
QLabel#H2 {{ font-size: 15px; font-weight: 600; }}
QLabel#Muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#Big {{ font-size: 26px; font-weight: 700; }}
QPushButton {{ background: white; border: 1px solid #C9D1E0; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {PRI}; }}
QPushButton:disabled {{ color: #A9B2C4; background: #F7F8FB; }}
QPushButton[kind="primary"] {{ background: {PRI}; color: white; border: none; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: #1E3C8F; }}
QPushButton[kind="success"] {{ background: {OK}; color: white; border: none; font-weight: 600; }}
QPushButton[kind="danger"] {{ background: {BAD}; color: white; border: none; font-weight: 600; }}
QPushButton[kind="ghost"] {{ background: transparent; border: none; color: {PRI}; }}
QPushButton[kind="tile"] {{ background: white; border: 1px solid {LINE}; border-radius: 12px; padding: 14px;
    font-size: 14px; font-weight: 600; text-align: left; }}
QPushButton[kind="tile"]:hover {{ border: 2px solid {PRI}; background: {PRI_LIGHT}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit, QTextEdit {{
    background: white; border: 1px solid #C9D1E0; border-radius: 8px; padding: 6px 8px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{ border: 2px solid {PRI}; }}
QTableWidget, QListWidget, QTreeWidget {{ background: white; border: 1px solid {LINE}; border-radius: 8px;
    gridline-color: #EDEFF3; selection-background-color: {PRI_LIGHT}; selection-color: {TEXT}; }}
QHeaderView::section {{ background: #F7F8FB; border: none; border-bottom: 1px solid {LINE}; padding: 6px;
    font-weight: 600; color: {MUTED}; }}
QTabWidget::pane {{ border: 1px solid {LINE}; border-radius: 8px; background: white; }}
QTabBar::tab {{ padding: 8px 14px; background: transparent; }}
QTabBar::tab:selected {{ color: {PRI}; border-bottom: 2px solid {PRI}; font-weight: 600; }}
QCheckBox, QRadioButton {{ spacing: 6px; }}
QToolTip {{ background: {DARK}; color: white; border: none; padding: 4px; }}
"""


def load_fonts() -> None:
    d = config.assets_dir() / "fonts"
    if d.exists():
        for f in d.glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))


def urdu_font(size: int = 15) -> QFont:
    fams = set(QFontDatabase.families())
    for fam in ("Noto Nastaliq Urdu", "Jameel Noori Nastaleeq", "Urdu Typesetting", "Noto Naskh Arabic"):
        if fam in fams:
            return QFont(fam, size)
    return QFont("Arial", size)


# ------------------------------------------------------------------ small widgets

def card(parent: QWidget | None = None, title: str | None = None, sub: str | None = None,
         margins: int = 16) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame(parent)
    f.setObjectName("Card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(margins, margins, margins, margins)
    lay.setSpacing(10)
    if title:
        h = QHBoxLayout()
        t = QLabel(title)
        t.setObjectName("H2")
        h.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setObjectName("Muted")
            h.addWidget(s)
        h.addStretch(1)
        lay.addLayout(h)
    return f, lay


def button(text: str, kind: str = "", slot=None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lab = QLabel(text)
    if name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def chip(text: str, colour: str = PRI) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet(f"background: {colour}22; color: {colour}; border-radius: 9px; padding: 2px 9px; "
                      f"font-size: 11px; font-weight: 600;")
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


def info(parent, text: str, title: str = "CopyDesk") -> None:
    QMessageBox.information(parent, title, text)


def warn(parent, text: str, title: str = "CopyDesk") -> None:
    QMessageBox.warning(parent, title, text)


def ask(parent, text: str, title: str = "CopyDesk") -> bool:
    return QMessageBox.question(parent, title, text) == QMessageBox.StandardButton.Yes
