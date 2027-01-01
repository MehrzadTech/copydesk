"""Prepare PDF pages for download or the shop print inbox."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QListWidget, QListWidgetItem,
                               QSpinBox, QVBoxLayout, QWidget)

from ...modules import pdf_tools as PDF
from .. import theme as T
from ..preview import DocPreview
from ..responsive import ScrollColumn, WrapRow
from .extra import run_bg

ROLE = Qt.ItemDataRole.UserRole


class PdfToolsScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.generation = 0
        self.data = None
        self.busy = False
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        panel = QWidget()
        column = QVBoxLayout(panel)
        column.addWidget(T.page_header("PDF tools", "Add PDFs in order. Drag pages to reorder. Ctrl or Shift selects more pages."))
        card, lay = T.card(title="Pages")
        row = WrapRow()
        row.addWidget(T.button("Add PDFs…", "primary", self._pick))
        row.addWidget(T.button("Rotate 90°", "", self._rotate))
        row.addWidget(T.button("Remove", "", self._remove))
        row.addWidget(T.button("Clear", "ghost", self._clear))
        lay.addLayout(row)
        self.list = QListWidget()
        self.list.setMinimumHeight(155)
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        self.list.model().rowsMoved.connect(self._invalidate)
        self.list.itemSelectionChanged.connect(self._selected)
        lay.addWidget(self.list, 1)
        self.total = T.label("", "Muted")
        lay.addWidget(self.total)
        column.addWidget(card, 1)
        options, lay = T.card(title="Output")
        self.mode = QComboBox()
        for label, value in [("Merge all pages", "normal"), ("Extract selected pages", "extract"),
                             ("Split into individual PDFs", "split"), ("A4 booklet · short-edge duplex", "booklet")]:
            self.mode.addItem(T._tr(label), value)
        self.mode.currentIndexChanged.connect(self._invalidate)
        lay.addWidget(self.mode)
        row = WrapRow()
        self.kb = QSpinBox()
        self.kb.setRange(0, 100000)
        self.kb.setSpecialValueText(T._tr("Original quality"))
        self.kb.setSuffix(" KB target")
        self.kb.valueChanged.connect(self._invalidate)
        row.addWidget(self.kb, 1, 170)
        self.ocr = QCheckBox("Searchable · English OCR")
        self.ocr.toggled.connect(self._invalidate)
        row.addWidget(self.ocr)
        lay.addLayout(row)
        self.hint = T.label("", "Muted", wrap=True)
        lay.addWidget(self.hint)
        column.addWidget(options)
        root.addWidget(ScrollColumn(panel), 1, 440)

        right, lay = T.card(title="Output preview")
        self.preview = DocPreview("Add a PDF, then choose Preview.", 370)
        lay.addWidget(self.preview, 1)
        self.status = T.label("", "Muted", wrap=True)
        lay.addWidget(self.status)
        actions = WrapRow()
        for label, action in [("Preview", "preview"), ("Save as…", "save"), ("Print…", "print")]:
            actions.addWidget(T.button(label, "primary" if action == "save" else "",
                                       lambda _=False, a=action: self._run(a)))
        lay.addLayout(actions)
        root.addWidget(right, 1, 380)
        self._invalidate()
        ctx.job_changed.connect(lambda *_: self._clear())
        ctx.staff_changed.connect(self._clear)

    def _selected(self):
        self.total.setText(f"{self.list.count()} pages   ·   {len(self.list.selectedItems())} selected")
        if self.mode.currentData() == "extract":
            self._invalidate()

    def _invalidate(self, *_):
        self.generation += 1
        self.data = None
        self.preview.clear()
        self.status.clear()
        self.total.setText(f"{self.list.count()} pages   ·   {len(self.list.selectedItems())} selected")
        split = self.mode.currentData() == "split"
        self.kb.setEnabled(not split)
        hints = []
        if split:
            hints.append("Save creates a new folder with a separate PDF for every page.")
        if self.mode.currentData() == "booklet":
            hints.append("Print landscape, double-sided, flip on the short edge. Blank pages complete each sheet.")
        if self.kb.value() and not split:
            hints.append("Compression may flatten text to images. Check legibility and final size.")
        if self.ocr.isChecked():
            hints.append("Windows recognises scanned English pages offline. Check the text for mistakes.")
        self.hint.setText(" ".join(hints))
        self.hint.setVisible(bool(hints))

    def _items(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def _clear(self):
        self.list.clear()
        self._invalidate()

    def _pick(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add PDF files", "", "PDF files (*.pdf)")
        if paths:
            try:
                self.add_files([Path(p) for p in paths])
            except Exception as exc:
                T.warn(self, f"Cannot read PDF. {exc}")

    def add_files(self, paths):
        entries = [page for path in paths for page in PDF.pages(path)]
        for page in entries:
            item = QListWidgetItem()
            item.setToolTip(str(page.path))
            self._set(item, page)
            self.list.addItem(item)
        self._invalidate()

    @staticmethod
    def _set(item, page):
        item.setData(ROLE, page)
        turn = f"   ·   {page.rotation}°" if page.rotation else ""
        item.setText(f"{page.path.name}   ·   page {page.index + 1}{turn}")

    def _rotate(self):
        for item in self.list.selectedItems():
            page = item.data(ROLE)
            self._set(item, replace(page, rotation=(page.rotation + 90) % 360))
        self._invalidate()

    def _remove(self):
        for row in reversed(sorted(self.list.row(item) for item in self.list.selectedItems())):
            self.list.takeItem(row)
        self._invalidate()

    def _run(self, action):
        if self.busy:
            return
        layout = self.mode.currentData()
        entries = [item.data(ROLE) for item in self._items() if layout != "extract" or item.isSelected()]
        if not entries:
            T.warn(self, "Select pages to extract." if layout == "extract" else "Add PDF files first.")
            return
        if self.data:
            self._output(action)
            return
        kb = self.kb.value() if layout != "split" else 0
        ocr = self.ocr.isChecked()
        version = self.generation
        self.status.setText("Preparing pages…")
        self.busy = True

        def done(result, error):
            self.busy = False
            if self.generation != version:
                return
            if error:
                self.status.setText(f"Cannot prepare this PDF. {error}")
                return
            self.data, words = result
            size = len(self.data) / 1024
            notes = [f"{size:.1f} KB" if layout != "split" else f"{len(entries)} separate files"]
            if kb and size > kb:
                notes.append("Over target. Increase KB or extract fewer pages.")
            if ocr:
                notes.append(f"{words} words recognised" if words else "No new text found")
            self.status.setText(" · ".join(notes))
            self.preview.show_pdf(self.data)
            if self.isVisible():
                self._output(action)
        run_bg(self, lambda: PDF.build(entries, layout, kb, ocr), done)

    def _output(self, action):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        try:
            if action == "print":
                data = self.data
                booklet = self.mode.currentData() == "booklet"
                prefix = "Booklet" if booklet else "Print"
                path = self.ctx.token_folder() / f"{prefix}-{stamp}.pdf"
                path.write_bytes(data)
                self.ctx.register(path, "pdf")
                self.go("print_inbox", path=path, booklet=booklet)
            elif action == "save":
                if self.mode.currentData() == "split":
                    folder = QFileDialog.getExistingDirectory(self, "Save pages in a new subfolder")
                    if not folder:
                        return
                    path = Path(folder) / f"Pages-{stamp}"
                    PDF.split(self.data, path)
                else:
                    name, _ = QFileDialog.getSaveFileName(self, "Save PDF", "CopyDesk.pdf", "PDF (*.pdf)")
                    if not name:
                        return
                    path = Path(name)
                    if path.suffix.lower() != ".pdf":
                        path = Path(name + ".pdf")
                        if path.exists() and not T.ask(self, "Replace the existing PDF?"):
                            return
                    if path.exists() and any(path.samefile(item.data(ROLE).path) for item in self._items()):
                        raise ValueError("Choose a new file name to keep the original PDF.")
                    path.write_bytes(self.data)
                self.status.setText(f"Saved · {path}")
        except Exception as exc:
            T.warn(self, f"Cannot save this PDF. {exc}")

