"""Print inbox: files from WhatsApp Desktop, USB drives and hot folders, with pages and price."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHeaderView, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ... import config

from ...devices import folder_watch as FW
from ...devices import printers
from ...modules.bills import counter as C
from ...modules import doc_presets as DP
from .. import theme as T
from ..responsive import WrapRow
from ..dialogs import PrintOptions, print_two_sided
from ..presets import PresetsDialog
from ..preview import DocPreview


class PrintInboxScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.files: list[FW.InboxFile] = []
        self.done: set[str] = set()
        self.booklets: set[Path] = set()
        self.opened: dict[str, float] = {}   # files picked with Open files (not copied) → when
        self.bt_since: float | None = None   # Bluetooth receive window opened at
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("Print inbox", "Files from WhatsApp Desktop, the CopyDesk phone app, Bluetooth, "
                                    "USB drives, or Open files. Files that arrived together are grouped."), 1, 420)
        self.window = QComboBox()
        for h, t in ((2, "Last 2 hours"), (8, "Today (8 h)"), (24, "Last 24 hours")):
            self.window.addItem(t, h)
        self.window.setCurrentIndex(1)
        self.window.currentIndexChanged.connect(self.rescan)
        self.usb = QCheckBox("Include USB drives")
        self.usb.setChecked(True)
        top.addWidget(self.window)
        top.addWidget(self.usb)
        top.addWidget(T.button("📂  Open files…", "primary", self.open_files, "PDF, pictures, Word, Excel from this PC"))
        top.addWidget(T.button("ᛒ  Receive by Bluetooth", "", self.receive_bluetooth,
                               "Opens Windows' Bluetooth receive window; received files appear here"))
        top.addWidget(T.button("Refresh", "", self.rescan))
        root.addLayout(top)
        body = WrapRow(spacing=14, fill=True)
        c, l = T.card()
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["✓", "Arrived", "File", "Type", "Pages", "Colour", "Price"])
        hh = self.table.horizontalHeader()
        for i in (0, 1, 3, 5):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.itemChanged.connect(self._totals)
        self.table.currentCellChanged.connect(lambda r, _c, was, _d: self._show_soon() if r != was else None)
        l.addWidget(self.table, 1)
        self.folders = T.label("", "Muted", wrap=True)
        l.addWidget(self.folders)
        bottom = WrapRow()
        self.total = T.label("", "H2")
        bottom.addWidget(self.total)
        bottom.addStretch(1)
        bottom.addWidget(T.label("Preset", "Muted"))
        self.preset = QComboBox()
        self.preset.setMinimumWidth(220)
        self.preset.setToolTip("Page size, margins, colour, copies, sides and certificate header for these files")
        self.preset.currentIndexChanged.connect(self._preset_changed)
        bottom.addWidget(self.preset, 0, 220)
        bottom.addWidget(T.button("Presets…", "", self._edit_presets, "Add or change presets and the certificate header"))
        bottom.addWidget(T.button("Open file", "", self._open))
        bottom.addWidget(T.button("Add to ticket only", "", lambda: self._go(print_=False)))
        bottom.addWidget(T.button("Print selected", "primary", lambda: self._go(print_=True)))
        l.addLayout(bottom)
        body.addWidget(c, 1, 620)
        pc, pl = T.card(title="Preview", sub="As it will print")
        self.preview = DocPreview("Click a file to see it here", 420)
        pl.addWidget(self.preview, 1)
        body.addWidget(pc, 0, 330)
        root.addLayout(body, 1)
        self.showing = QTimer(self)
        self.showing.setSingleShot(True)
        self.showing.timeout.connect(self._show)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.rescan)
        self._load_presets()
        ctx.phone_doc.connect(lambda *_: (setattr(self, "files", []), self.rescan()) if self.isVisible() else None)

    def showEvent(self, e):
        self.rescan()
        self.timer.start(5000)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _folders(self) -> list[str]:
        f = list(self.ctx.db.get("watch_folders", []) or [])
        f.append(str(config.phone_docs_dir()))
        if self.usb.isChecked():
            f += FW.removable_drives()
        return f

    def receive(self, path: Path, booklet: bool = False):
        if booklet:
            self.booklets.add(path)
            # A preset could reflow the already imposed sheets. Keep the shop default in the DB.
            with QSignalBlocker(self.preset):
                self.preset.setCurrentIndex(0)
        self.opened[str(path)] = time.time()
        self.files = []
        self.rescan()
        # Start with only this form selected, never the last customer's files.
        with QSignalBlocker(self.table):
            for r, candidate, _, _ in self._rows(only_checked=False):
                match = candidate == path
                self.table.item(r, 0).setCheckState(Qt.CheckState.Checked if match else Qt.CheckState.Unchecked)
                if match:
                    self.table.setCurrentCell(r, 2)
        self._totals()
        self._show_soon()

    def open_files(self):
        """Open any PDF, picture or Office file on this PC (for example one saved from WhatsApp)."""
        exts = " ".join("*" + e for e in sorted(FW.PRINTABLE))
        paths, _ = QFileDialog.getOpenFileNames(self, "Open files to print", str(Path.home()), f"Printable files ({exts})")
        for p in paths:
            self.opened.setdefault(p, time.time())
        if paths:
            self.files = []
            self.rescan()

    def receive_bluetooth(self):
        import subprocess  # noqa: PLC0415
        import sys  # noqa: PLC0415
        if sys.platform != "win32":
            T.warn(self, "Receiving over Bluetooth works on Windows with the PC's Bluetooth turned on.")
            return
        self.bt_since = time.time() - 5
        try:
            subprocess.Popen(["fsquirt.exe", "-receive"])
        except OSError:
            T.warn(self, "Windows' Bluetooth File Transfer didn't open. Turn Bluetooth on (Settings > Bluetooth), "
                         "then use \"Send or receive files via Bluetooth\" > Receive files.")
            return
        T.info(self, "Windows is now waiting for a file. On the phone: CopyDesk > Send files to PC > Send by Bluetooth, "
                     "and pick this PC. The first time, pair the phone in Windows Settings > Bluetooth.\n\n"
                     "When Windows asks where to save, keep the suggested folder; the file shows up here.")

    def _bluetooth_files(self, since: float) -> list[FW.InboxFile]:
        if self.bt_since is None:
            return []
        dirs = [str(d) for d in config.bluetooth_dirs()]
        return FW.scan_folders(dirs, max(since, self.bt_since))

    def _opened_files(self) -> list[FW.InboxFile]:
        out = []
        for p, at in self.opened.items():
            path = Path(p)
            try:
                st = path.stat()
            except OSError:
                continue
            out.append(FW.InboxFile(path, st.st_size, at, FW.page_count(path)))
        return out

    def rescan(self):
        folders = self._folders()
        self.folders.setText("Watching: " + "; ".join(folders) + ("; Bluetooth received files" if self.bt_since else ""))
        since = time.time() - self.window.currentData() * 3600
        files = self._opened_files() + FW.scan_folders(folders, since) + self._bluetooth_files(since)
        seen: set[str] = set()
        files = [f for f in files if not (str(f.path) in seen or seen.add(str(f.path)))]
        keys = [str(f.path) for f in files]
        if keys == [str(f.path) for f in self.files]:
            return
        checked = {self.table.item(r, 2).data(Qt.ItemDataRole.UserRole) for r in range(self.table.rowCount())
                   if self.table.item(r, 0) and self.table.item(r, 0).checkState() == Qt.CheckState.Checked}
        current = self._current_path()
        self.files = files
        with QSignalBlocker(self.table):  # itemChanged would total rows that are only half filled
            self.table.setRowCount(0)
            for gi, group in enumerate(FW.group_by_arrival(files)):
                for f in group:
                    r = self.table.rowCount()
                    self.table.insertRow(r)
                    chk = QTableWidgetItem()
                    chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                    chk.setCheckState(Qt.CheckState.Checked if str(f.path) in checked else Qt.CheckState.Unchecked)
                    self.table.setItem(r, 0, chk)
                    arr = QTableWidgetItem(datetime.fromtimestamp(f.mtime).strftime("%H:%M") + f"  (group {gi + 1})")
                    self.table.setItem(r, 1, arr)
                    name = QTableWidgetItem(("✔ " if str(f.path) in self.done else "") + f.path.name)
                    name.setData(Qt.ItemDataRole.UserRole, str(f.path))
                    name.setToolTip(str(f.path))
                    self.table.setItem(r, 2, name)
                    self.table.setItem(r, 3, QTableWidgetItem(f.kind))
                    sp = QSpinBox()
                    sp.setRange(1, 999)
                    sp.setValue(f.pages or 1)
                    if f.pages is None:
                        sp.setToolTip("Page count unknown for this type; set it before printing.")
                        sp.setStyleSheet(f"border: 1px solid {T.WARN};")
                    sp.valueChanged.connect(self._totals)
                    self.table.setCellWidget(r, 4, sp)
                    col = QCheckBox()
                    col.toggled.connect(self._totals)
                    col.toggled.connect(self._show_soon)
                    self.table.setCellWidget(r, 5, col)
                    self.table.setItem(r, 6, QTableWidgetItem(""))
            rows = [self.table.item(r, 2).data(Qt.ItemDataRole.UserRole) for r in range(self.table.rowCount())]
            if rows:
                self.table.setCurrentCell(rows.index(current) if current in rows else 0, 2)
        self._totals()
        self._show_soon()

    def _rows(self, only_checked=True):
        for r in range(self.table.rowCount()):
            if only_checked and self.table.item(r, 0).checkState() != Qt.CheckState.Checked:
                continue
            path = Path(self.table.item(r, 2).data(Qt.ItemDataRole.UserRole))
            pages = self.table.cellWidget(r, 4).value()
            colour = self.table.cellWidget(r, 5).isChecked()
            yield r, path, pages, colour

    def _price(self, pages: int, colour: bool) -> float:
        code = "colour_print" if colour else "bw_print"
        try:
            return C.unit_price(self.ctx.db, code, pages) * pages
        except C.CounterError:
            return 0.0

    def _totals(self, *_):
        total = 0.0
        with QSignalBlocker(self.table):  # writing a price must not start another total
            for r, _, pages, colour in self._rows(False):
                p = self._price(pages, colour)
                it = self.table.item(r, 6)
                if it:
                    it.setText(C.money(p))
        for _, _, pages, colour in self._rows(True):
            total += self._price(pages, colour)
        self.total.setText(f"Selected: {C.money(total)}")

    # ---------------------------------------------------------------- presets
    def _load_presets(self, keep: str | None = None):
        keep = keep or self.preset.currentData() or self.ctx.db.get("inbox_preset")
        self.preset.blockSignals(True)
        self.preset.clear()
        self.preset.addItem("As the file is (no preset)", "")
        for p in DP.presets(self.ctx.db):
            self.preset.addItem(p["name"], p["id"])
        i = self.preset.findData(keep) if keep else 0
        self.preset.setCurrentIndex(max(0, i))
        self.preset.blockSignals(False)

    def _current_preset(self) -> dict | None:
        pid = self.preset.currentData()
        return DP.get(self.ctx.db, pid) if pid else None

    def _preset_changed(self, *_):
        p = self._current_preset()
        self.ctx.db.set("inbox_preset", p["id"] if p else "")
        if p:
            for r in range(self.table.rowCount()):
                w = self.table.cellWidget(r, 5)
                if w:
                    w.setChecked(p["colour"])
        self._show_soon()

    def _edit_presets(self):
        PresetsDialog(self.ctx, self).exec()
        self._load_presets()
        self._show_soon()

    # ---------------------------------------------------------------- preview
    def _current_path(self) -> str | None:
        it = self.table.item(self.table.currentRow(), 2) if self.table.currentRow() >= 0 else None
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _show_soon(self, *_):
        self.showing.start(80)   # a preset can change many rows at once

    def _show(self):
        path = self._current_path()
        if not path:
            self.preview.clear()
            return
        colour = self.table.cellWidget(self.table.currentRow(), 5).isChecked()
        self.preview.show_file(path, self._current_preset(), DP.header(self.ctx.db), colour, on_paper=True)

    def _open(self):
        r = self.table.currentRow()
        if r >= 0:
            from PySide6.QtCore import QUrl  # noqa: PLC0415
            from PySide6.QtGui import QDesktopServices  # noqa: PLC0415
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.table.item(r, 2).data(Qt.ItemDataRole.UserRole)))

    def _go(self, print_: bool):
        rows = list(self._rows(True))
        if not rows:
            T.warn(self, "Tick the files first.")
            return
        o = None
        preset = self._current_preset()
        if print_:
            dlg = PrintOptions(self.ctx, self, colour=any(c for *_, c in rows))
            if preset:
                dlg.copies.setValue(preset["copies"])
                dlg.setWindowTitle("Print: " + preset["name"])
            if any(path in self.booklets for _, path, _, _ in rows):
                if preset or len(rows) != 1:
                    T.warn(self, "Print one booklet at a time with no preset.")
                    return
                dlg.setWindowTitle("A4 booklet · short-edge duplex")
                dlg.colour.setEnabled(False)  # set on the inbox row
            if not dlg.exec():
                return
            o = dlg.opts
        errors = []
        for r, path, pages, colour in rows:
            try:
                if print_ and path in self.booklets:
                    name = o["printer"]
                    manual = o["duplex"] == "manual_flip" or not printers.can_duplex(name)
                    if not print_two_sided(self, path, name, colour, "manual_short" if manual else "auto_short", o["copies"]):
                        T.warn(self, "Booklet stopped. Check printed sides before billing.")
                        continue
                    self.ctx.db.audit("print", self.ctx.staff_id, f"booklet {path.name}")
                elif print_ and preset:
                    printers.print_with_preset(path, preset, DP.header(self.ctx.db), o["printer"],
                                               config.workspace_dir() / "_convert", colour, o["copies"])
                elif print_:
                    printers.print_any(path, o["printer"], colour, o["copies"])
                    self.ctx.db.audit("print", self.ctx.staff_id, f"inbox {path.name}")
                from ...modules import rates as R  # noqa: PLC0415
                code = R.code_for(self.ctx.db, "colour_print" if colour else "bw_print", (o or {}).get("paper", ""))
                n = pages * (o["copies"] if o else 1)
                self.ctx.add_line(code, n, f"Print: {path.name[:40]}", "inbox")
                self.done.add(str(path))
                self.table.item(r, 0).setCheckState(Qt.CheckState.Unchecked)
            except (printers.PrintError, C.CounterError, OSError) as e:
                errors.append(f"{path.name}: {e}")
        self.files = []
        self.rescan()
        if errors:
            T.warn(self, "\n".join(errors))
