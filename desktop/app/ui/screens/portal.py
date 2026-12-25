"""Portal presets: pick the portal → its checklist → drop/capture each item → px + KB → token folder."""
from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QFormLayout, QHBoxLayout, QHeaderView, QListWidget, QSpinBox,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...modules.bills import counter as C
from ...modules.portal_resize import resize as R
from ...modules.scan_pdf.pages import build_pdf, clean_page
from .. import theme as T
from ..capture import CaptureBar


class PortalScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.presets = []
        self.done: dict[int, str] = {}
        self.charged = set()
        root = QHBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        c1, l1 = T.card(title="Portal")
        c1.setFixedWidth(260)
        self.portals = QListWidget()
        self.portals.currentTextChanged.connect(self._load_presets)
        l1.addWidget(self.portals, 1)
        l1.addWidget(T.label("Limits marked 'check' are examples until Mehrzad Technologies confirms them in an "
                             "update pack. Always compare with the portal's own instructions.", "Muted", wrap=True))
        root.addWidget(c1)

        mid = QVBoxLayout()
        mid.addWidget(T.page_header("Portal upload pack", "Each item is sized to the portal's pixel and KB limit and "
                                    "named for upload. Files go to the token folder."))
        c2, l2 = T.card(title="Checklist")
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Item", "Size", "KB limit", "Status", "Note"])
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        l2.addWidget(self.table, 1)
        l2.addWidget(T.label("Select an item, then capture or import it:", "Muted"))
        self.bar = CaptureBar(ctx, sides=("item",), multi=True)
        self.bar.captured.connect(self._captured)
        l2.addWidget(self.bar)
        mid.addWidget(c2, 1)

        c3, l3 = T.card(title="Custom size")
        f = QFormLayout()
        self.cw, self.chh, self.cmin, self.cmax = QSpinBox(), QSpinBox(), QSpinBox(), QSpinBox()
        for s, v, suf in ((self.cw, 350, " px"), (self.chh, 450, " px"), (self.cmin, 10, " KB"), (self.cmax, 100, " KB")):
            s.setRange(0, 20000)
            s.setValue(v)
            s.setSuffix(suf)
        self.ctype = QComboBox()
        self.ctype.addItems(["photo", "signature", "thumb", "document"])
        row = QHBoxLayout()
        for w in (self.cw, self.chh, self.cmin, self.cmax, self.ctype):
            row.addWidget(w)
        f.addRow("W · H · min · max · kind", row)
        l3.addLayout(f)
        l3.addWidget(T.label("Choose 'Custom size' in the checklist to use these numbers. 0 px keeps that side free.",
                             "Muted", wrap=True))
        mid.addWidget(c3)
        acts = QHBoxLayout()
        self.status = T.label("", "Muted")
        acts.addWidget(self.status, 1)
        acts.addWidget(T.button("Open token folder", "primary", self._open_folder))
        mid.addLayout(acts)
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 1)
        self.pending_image = None

    def showEvent(self, e):
        cur = self.portals.currentItem().text() if self.portals.currentItem() else None
        self.portals.clear()
        names = [r["portal"] for r in self.ctx.catalog.q("SELECT DISTINCT portal FROM portal_preset ORDER BY portal")]
        self.portals.addItems(names)
        if cur in names:
            self.portals.setCurrentRow(names.index(cur))
        elif names:
            self.portals.setCurrentRow(0)
        super().showEvent(e)

    def receive(self, image=None, **_):
        """Called when another screen hands over a picture (e.g. the passport photo)."""
        self.pending_image = image
        if image is not None:
            self.status.setText("Passport photo received: select the photo item to size it.")

    def _load_presets(self, portal: str):
        self.presets = [dict(r) for r in self.ctx.catalog.q("SELECT * FROM portal_preset WHERE portal=? ORDER BY id",
                                                             (portal,))]
        self.presets.append({"id": -1, "portal": "Custom", "doc_type": "custom", "width_px": None, "height_px": None,
                             "min_kb": 0, "max_kb": 0, "format": "jpg", "verified_on": "", "note": "Uses the numbers below"})
        self.table.setRowCount(0)
        for p in self.presets:
            r = self.table.rowCount()
            self.table.insertRow(r)
            size = f"{p['width_px']} × {p['height_px']} px" if p["width_px"] else ("A4 PDF" if p["format"] == "pdf" else "free")
            kb = f"{p['min_kb']}–{p['max_kb']} KB" if p["max_kb"] else "—"
            status = self.done.get(p["id"], "Waiting")
            note = ("✔ verified " + p["verified_on"]) if p["verified_on"] else ("check · " + p["note"])
            for c, v in enumerate([("Custom size" if p["id"] == -1 else p["doc_type"].title()) + f" ({p['format']})",
                                   size, kb, status, note]):
                self.table.setItem(r, c, QTableWidgetItem(v))
        if self.presets:
            self.table.selectRow(0)
        if self.pending_image is not None:
            for i, p in enumerate(self.presets):
                if p["doc_type"] == "photo":
                    self.table.selectRow(i)
                    img, self.pending_image = self.pending_image, None
                    self._captured(img, "item", "passport desk")
                    break

    def _preset(self) -> R.Preset | None:
        r = self.table.currentRow()
        if r < 0:
            return None
        p = self.presets[r]
        if p["id"] == -1:
            return R.Preset("Custom", self.ctype.currentText(), self.cw.value() or None, self.chh.value() or None,
                            self.cmin.value(), self.cmax.value() or 10_000, "jpg")
        return R.Preset(p["portal"], p["doc_type"], p["width_px"], p["height_px"], p["min_kb"], p["max_kb"],
                        p["format"], p["background"], p["dpi"])

    def _captured(self, img, side, source):
        p = self._preset()
        if p is None:
            T.warn(self, "Select an item in the checklist first.")
            return
        try:
            folder = self.ctx.token_folder() / R.safe_name("portal", p.portal)
        except C.CounterError as e:
            T.warn(self, str(e))
            return
        name = R.safe_name(p.portal, p.doc_type)
        folder.mkdir(parents=True, exist_ok=True)
        if p.fmt == "pdf":
            out, kb = build_pdf([clean_page(img, "grey")], folder / f"{name}.pdf", p.max_kb)
            ok = p.min_kb <= kb <= p.max_kb
            msg = f"PDF {kb:.0f} KB"
        else:
            res = R.resize_to_preset(img, p)
            out = R.write(res, folder, name, p.fmt)
            ok, msg = res.ok, res.message
        self.ctx.register(out, "photo" if p.doc_type in ("photo", "signature", "thumb") else "scan")
        pid = self.presets[self.table.currentRow()]["id"]
        self.done[pid] = ("✔ " if ok else "⚠ ") + msg
        self.table.setItem(self.table.currentRow(), 3, QTableWidgetItem(self.done[pid]))
        self.status.setText(f"Saved {out.name}")
        key = (self.ctx.job_id, p.portal)
        if key not in self.charged:
            try:
                self.ctx.add_line("portal_pack", 1, f"Portal upload pack: {p.portal}", source)
                self.charged.add((self.ctx.job_id, p.portal))
            except C.CounterError:
                pass
        nxt = self.table.currentRow() + 1
        if nxt < len(self.presets) - 1:
            self.table.selectRow(nxt)

    def _open_folder(self):
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ctx.token_folder())))
        except C.CounterError as e:
            T.warn(self, str(e))
