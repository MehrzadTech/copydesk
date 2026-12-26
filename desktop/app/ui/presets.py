"""Dialogs for document presets and the certificate header (Print inbox > Presets…)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSpinBox, QVBoxLayout)

from ..modules import doc_presets as DP
from . import theme as T


class PresetEditor(QDialog):
    def __init__(self, parent, preset: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Edit preset" if preset else "New preset")
        p = preset or {"name": "", "page": "A4", "orientation": "portrait", "margin_mm": 0, "fit": "fit", "colour": False,
                       "copies": 1, "duplex": "none", "header": "none", "header_mode": "shrink"}
        self.pid = p.get("id")
        f = QFormLayout(self)
        self.name = QLineEdit(p["name"])
        self.name.setPlaceholderText("Matric certificate, A4 with header")
        self.page = QComboBox()
        self.page.addItems(list(DP.PAGE_SIZES))
        self.page.setCurrentText(p["page"])
        self.orient = QComboBox()
        self.orient.addItems(["Portrait (tall)", "Landscape (wide)"])
        self.orient.setCurrentIndex(1 if p["orientation"] == "landscape" else 0)
        self.margin = QSpinBox()
        self.margin.setRange(0, 40)
        self.margin.setSuffix(" mm")
        self.margin.setValue(p["margin_mm"])
        self.fit = QComboBox()
        for k, v in DP.FITS.items():
            self.fit.addItem(v, k)
        self.fit.setCurrentIndex(list(DP.FITS).index(p["fit"]))
        self.colour = QCheckBox("Colour")
        self.colour.setChecked(p["colour"])
        self.copies = QSpinBox()
        self.copies.setRange(1, 99)
        self.copies.setValue(p["copies"])
        self.duplex = QComboBox()
        for k, v in DP.DUPLEX.items():
            self.duplex.addItem(v, k)
        self.duplex.setCurrentIndex(list(DP.DUPLEX).index(p["duplex"]))
        self.header = QComboBox()
        for k, v in DP.HEADER_PAGES.items():
            self.header.addItem(v, k)
        self.header.setCurrentIndex(list(DP.HEADER_PAGES).index(p["header"]))
        self.hmode = QComboBox()
        for k, v in DP.HEADER_MODES.items():
            self.hmode.addItem(v, k)
        self.hmode.setCurrentIndex(list(DP.HEADER_MODES).index(p["header_mode"]))
        f.addRow("Name", self.name)
        f.addRow("Page size", self.page)
        f.addRow("Orientation", self.orient)
        f.addRow("Margins", self.margin)
        f.addRow("Size on paper", self.fit)
        f.addRow("", self.colour)
        f.addRow("Copies", self.copies)
        f.addRow("Sides", self.duplex)
        f.addRow("Certificate header", self.header)
        f.addRow("Header space", self.hmode)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def value(self) -> dict:
        return {"id": self.pid, "name": self.name.text(), "page": self.page.currentText(),
                "orientation": "landscape" if self.orient.currentIndex() else "portrait", "margin_mm": self.margin.value(),
                "fit": self.fit.currentData(), "colour": self.colour.isChecked(), "copies": self.copies.value(),
                "duplex": self.duplex.currentData(), "header": self.header.currentData(), "header_mode": self.hmode.currentData()}


def header_pixmap(h: dict, width: int = 640) -> QPixmap:
    from ..devices.printers import paint_header  # noqa: PLC0415
    dpi = width / (190 / 25.4)
    hh = int(h.get("height_mm", 28) / 25.4 * dpi) + 6
    img = QImage(width, hh, QImage.Format.Format_RGB32)
    img.fill(Qt.GlobalColor.white)
    p = QPainter(img)
    paint_header(p, QRectF(0, 2, width, hh - 6), h, dpi)
    p.end()
    return QPixmap.fromImage(img)


class HeaderEditor(QDialog):
    """Set once, edit any time: header text, left logo, right logo."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Certificate header")
        self.h = DP.header(ctx.db)
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Printed at the top of certificates and other documents when a preset asks for it. "
                              "Every part is optional.", "Muted", wrap=True))
        f = QFormLayout()
        self.title = QLineEdit(self.h["title"])
        self.title.setPlaceholderText("Government High School Jacobabad")
        self.sub = QLineEdit(self.h["subtitle"])
        self.sub.setPlaceholderText("Station Road, Jacobabad · Phone 0722-000000")
        self.tsize = QSpinBox()
        self.tsize.setRange(8, 40)
        self.tsize.setValue(self.h["title_pt"])
        self.ssize = QSpinBox()
        self.ssize.setRange(6, 24)
        self.ssize.setValue(self.h["subtitle_pt"])
        self.height_mm = QSpinBox()
        self.height_mm.setRange(12, 60)
        self.height_mm.setSuffix(" mm")
        self.height_mm.setValue(self.h["height_mm"])
        self.line = QCheckBox("Line under the header")
        self.line.setChecked(self.h["line"])
        f.addRow("Header text", self.title)
        f.addRow("Second line", self.sub)
        f.addRow("Text size", self.tsize)
        f.addRow("Second line size", self.ssize)
        f.addRow("Header height", self.height_mm)
        f.addRow("", self.line)
        self.logo_lbl = {}
        for side, name in (("left", "Left logo"), ("right", "Right logo")):
            row = QHBoxLayout()
            lbl = QLabel(Path(self.h[side + "_logo"]).name if self.h[side + "_logo"] else "None")
            self.logo_lbl[side] = lbl
            row.addWidget(lbl, 1)
            row.addWidget(QPushButton("Choose…", clicked=lambda _=False, s=side: self._pick(s)))
            row.addWidget(QPushButton("Remove", clicked=lambda _=False, s=side: self._clear(s)))
            f.addRow(name, row)
        lay.addLayout(f)
        self.preview = QLabel()
        self.preview.setStyleSheet("border:1px solid #ccc;background:white")
        lay.addWidget(self.preview)
        for w in (self.title, self.sub):
            w.textChanged.connect(self._refresh)
        for w in (self.tsize, self.ssize, self.height_mm):
            w.valueChanged.connect(self._refresh)
        self.line.toggled.connect(self._refresh)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._refresh()

    def _current(self) -> dict:
        return {**self.h, "title": self.title.text(), "subtitle": self.sub.text(), "title_pt": self.tsize.value(),
                "subtitle_pt": self.ssize.value(), "height_mm": self.height_mm.value(), "line": self.line.isChecked()}

    def _refresh(self, *_):
        self.preview.setPixmap(header_pixmap(self._current()))

    def _pick(self, side):
        p, _ = QFileDialog.getOpenFileName(self, "Choose logo", str(Path.home()), "Pictures (*.png *.jpg *.jpeg *.bmp *.webp)")
        if p:
            if QImage(p).isNull():
                T.warn(self, "That picture could not be opened.")
                return
            self.h[side + "_logo"] = p
            self.logo_lbl[side].setText(Path(p).name)
            self._refresh()

    def _clear(self, side):
        self.h[side + "_logo"] = ""
        self.logo_lbl[side].setText("None")
        self._refresh()

    def _save(self):
        try:
            DP.save_header(self.ctx.db, self._current())
        except DP.PresetError as e:
            T.warn(self, str(e))
            return
        self.ctx.db.audit("settings_change", self.ctx.staff_id, "certificate header saved")
        self.accept()


class PresetsDialog(QDialog):
    """List of presets with New, Edit, Delete and the certificate header."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Print presets")
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Presets set the page size, margins, colour, copies, sides and the certificate header "
                              "for Word, Excel, PDF and picture files.", "Muted", wrap=True))
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda *_: self._edit())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(T.button("New preset", "primary", self._new))
        row.addWidget(T.button("Edit", "", self._edit))
        row.addWidget(T.button("Delete", "", self._delete))
        row.addStretch(1)
        row.addWidget(T.button("Certificate header…", "", lambda: HeaderEditor(self.ctx, self).exec()))
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.accept)
        lay.addWidget(bb)
        self._load()

    def _load(self):
        self.list.clear()
        for p in DP.presets(self.ctx.db):
            bits = [p["page"], p["orientation"], "colour" if p["colour"] else "B&W"]
            if p["header"] != "none":
                bits.append("header")
            it = QListWidgetItem(f"{p['name']}   ·   {', '.join(bits)}")
            it.setData(Qt.ItemDataRole.UserRole, p["id"])
            self.list.addItem(it)

    def _sel(self):
        it = self.list.currentItem()
        return DP.get(self.ctx.db, it.data(Qt.ItemDataRole.UserRole)) if it else None

    def _new(self):
        self._open(None)

    def _edit(self):
        p = self._sel()
        if p:
            self._open(p)

    def _open(self, p):
        d = PresetEditor(self, p)
        while d.exec():
            try:
                DP.save(self.ctx.db, d.value())
                self._load()
                return
            except DP.PresetError as e:
                T.warn(self, str(e))

    def _delete(self):
        p = self._sel()
        if p and T.ask(self, f"Delete the preset “{p['name']}”?"):
            try:
                DP.delete(self.ctx.db, p["id"])
            except DP.PresetError as e:
                T.warn(self, str(e))
            self._load()
