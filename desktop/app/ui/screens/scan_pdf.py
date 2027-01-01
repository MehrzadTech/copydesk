"""Scan to PDF: pages from scanner, phone, webcam or files → clean → reorder → one PDF (KB target)."""
from __future__ import annotations

from datetime import datetime

import cv2
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QListWidget, QListWidgetItem, QSpinBox,
                               QVBoxLayout, QWidget)

from ...devices import printers
from ...modules import print_check as PC
from ...modules.bills import counter as C
from ...modules.cnic_copy.detect import save_image
from ...modules.scan_pdf import pages as PG
from .. import theme as T
from ..preview import DocPreview
from ..responsive import ScrollColumn, WrapRow
from ..capture import CaptureBar
from ..dialogs import PrintOptions
from ..tone_picker import TonePicker


class ScanPdfScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.raw: list = []
        self.clean: list = []
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)
        left = QVBoxLayout()
        left.addWidget(T.page_header("Scan to PDF", "Add pages in order. Each page is straightened and cleaned; "
                                     "drag to reorder."))
        c1, l1 = T.card(title="Pages")
        self.bar = CaptureBar(ctx, sides=("page",), multi=True)
        self.bar.captured.connect(self._add)
        l1.addWidget(self.bar)
        opts = QHBoxLayout()
        self.crop = QCheckBox("Find page edges")
        self.crop.setChecked(True)
        self.crop.toggled.connect(self._reclean)
        opts.addWidget(self.crop)
        opts.addStretch(1)
        l1.addLayout(opts)
        l1.addWidget(T.label("Correction before printing: tap the look you want. It applies to every page.", "H2", wrap=True))
        self.tone = TonePicker(ctx, "page")
        self.tone.changed.connect(lambda *_: self._reclean())
        l1.addWidget(self.tone)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setIconSize(QSize(150, 210))
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.setMovement(QListWidget.Movement.Snap)
        self.list.setSpacing(8)
        self.list.setMinimumHeight(250)   # one full row of pages
        self.list.currentItemChanged.connect(lambda *_: self._show())
        self.list.model().rowsMoved.connect(lambda *_: self._show())
        l1.addWidget(self.list, 1)
        tools = WrapRow()
        tools.addWidget(T.button("Rotate page", "ghost", self._rotate))
        tools.addWidget(T.button("Remove page", "ghost", self._remove))
        tools.addStretch(1)
        tools.addWidget(T.button("Clear all", "ghost", self._clear))
        l1.addLayout(tools)
        left.addWidget(c1, 1)
        lw = QWidget()
        lw.setLayout(left)
        root.addWidget(ScrollColumn(lw), 1, 480)   # the preview and Save stay in view

        c3, l3 = T.card(title="Preview", sub="Pages in print order")
        self.preview = DocPreview("Add a page to see it here", 420)
        self.preview.page_changed.connect(self.list.setCurrentRow)
        l3.addWidget(self.preview, 1)
        root.addWidget(c3, 0, 330)

        c2, l2 = T.card(title="Make PDF")
        self.kb = QSpinBox()
        self.kb.setRange(0, 50000)
        self.kb.setValue(0)
        self.kb.setSpecialValueText("No size limit")
        self.kb.setSuffix(" KB max")
        l2.addWidget(T.label("Size limit (for portals or WhatsApp)"))
        l2.addWidget(self.kb)
        quick = QHBoxLayout()
        for v in (300, 900, 2000):
            quick.addWidget(T.button(f"{v} KB", "ghost", lambda _=False, v=v: self.kb.setValue(v)))
        l2.addLayout(quick)
        self.count = T.label("0 pages", "H2")
        l2.addWidget(self.count)
        self.result = T.label("", "Muted", wrap=True)
        l2.addWidget(self.result)
        l2.addWidget(T.button("Save PDF to token folder", "primary", self._save))
        l2.addWidget(T.button("Print pages", "", self._print))
        l2.addStretch(1)
        root.addWidget(c2, 0, 260)

    def _thumb(self, img):
        return QIcon(T.bgr_to_pixmap(img, 150, 210))

    def _add(self, img, side, source):
        try:
            folder = self.ctx.token_folder()
        except C.CounterError as e:
            T.warn(self, str(e))
            return
        p = folder / f"scan-raw-{datetime.now():%H%M%S%f}.jpg"
        save_image(str(p), img)
        self.ctx.register(p, "scan")
        self.raw.append(img)
        if len(self.raw) == 1:
            self.tone.set_source(PG.clean_page(img, auto_crop=self.crop.isChecked(), preset="original"))
        c = self._clean(img)
        self.clean.append(c)
        it = QListWidgetItem(self._thumb(c), f"Page {len(self.raw)}")
        it.setData(Qt.ItemDataRole.UserRole, len(self.raw) - 1)
        self.list.addItem(it)
        self.list.setCurrentItem(it)
        self.count.setText(f"{self.list.count()} pages")

    def _clean(self, img):
        return PG.clean_page(img, auto_crop=self.crop.isChecked(), preset=self.tone.preset, strength=self.tone.strength)

    def _show(self):
        order = self._order()
        self.preview.show_pages(len(order), lambda i: self.clean[order[i]], max(0, self.list.currentRow()))

    def _order(self) -> list[int]:
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())]

    def _reclean(self):
        self.clean = [self._clean(r) for r in self.raw]
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setIcon(self._thumb(self.clean[it.data(Qt.ItemDataRole.UserRole)]))
        self._show()

    def _rotate(self):
        it = self.list.currentItem()
        if it:
            k = it.data(Qt.ItemDataRole.UserRole)
            self.raw[k] = cv2.rotate(self.raw[k], cv2.ROTATE_90_CLOCKWISE)
            self.clean[k] = cv2.rotate(self.clean[k], cv2.ROTATE_90_CLOCKWISE)
            it.setIcon(self._thumb(self.clean[k]))
            self._show()

    def _remove(self):
        it = self.list.currentItem()
        if it:
            self.list.takeItem(self.list.row(it))
            self._show()
            self.count.setText(f"{self.list.count()} pages")

    def _clear(self):
        self.list.clear()
        self.raw, self.clean = [], []
        self.preview.clear()
        self.tone.set_source(None)
        self.tone.reset_choice()
        self.count.setText("0 pages")
        self.result.setText("")

    def _build(self):
        order = self._order()
        if not order:
            T.warn(self, "Add at least one page.")
            return None
        out = self.ctx.token_folder() / f"scan-{datetime.now():%H%M%S}.pdf"
        out, kb = PG.build_pdf([self.clean[k] for k in order], out, self.kb.value() or None)
        self.ctx.register(out, "pdf")
        self.ctx.add_line("scan_pdf", len(order), f"Scan to PDF ({len(order)} pages)", "scanner")
        lim = self.kb.value()
        self.result.setText(f"{out.name}: {kb:.0f} KB" + ("" if not lim else (" ✔ under limit" if kb <= lim
                                                                          else " ⚠ still over the limit")))
        return out

    def _save(self):
        out = self._build()
        if out:
            T.info(self, f"Saved to the token folder:\n{out}")

    def _print(self):
        dlg = PrintOptions(self.ctx, self, colour=self.tone.is_colour())
        if not dlg.exec():
            return
        out = self._build()
        if out:
            o = dlg.opts
            try:
                printers.print_pdf(out, o["printer"], o["colour"], "none", o["copies"], count=PC.extra_copies(out, o["copies"]))
                self.ctx.db.audit("print", self.ctx.staff_id, f"scan pdf {out.name}")
            except printers.PrintError as e:
                T.warn(self, str(e))
