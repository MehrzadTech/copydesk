"""Passport photo desk: face guide and checks → light, background and dress → crop to spec → sheet."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QGridLayout, QVBoxLayout, QWidget)

from ...devices import printers
from ...i18n import tr
from ...modules import rates as R
from ...modules.bills import counter as C
from ...modules.cnic_copy.detect import save_image
from ...modules.passport_photo import photo as P
from .. import theme as T
from ..responsive import PicLabel, WrapRow
from ..capture import CaptureBar
from ..dialogs import PrintOptions


class PassportScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.src = None
        self.info = None
        self.final = None         # the finished photo
        self.photo = None         # the same with the border, when it is on
        self._person = None
        self._saved_line = None   # (token, photo, ticket line) of a sheet saved but not printed yet
        self.nx = self.ny = 0.0
        self.zoom = 1.0
        self.dress_x, self.dress_y, self.dress_size = 0.0, 0.0, 1.0
        self._spec = P.PASSPORT
        self._spec_at = 0
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        left = QVBoxLayout()
        left.addWidget(T.page_header("Passport photo", "Customer in front of the webcam and a white sheet, or "
                                     "import their photo. Head and shoulders, straight, no shadows."))
        c1, l1 = T.card(title="Capture")
        self.spec = QComboBox()
        known = []
        for r in ctx.catalog.q("SELECT * FROM photo_spec ORDER BY id"):
            known.append(P.PhotoSpec(r["name"], r["width_mm"], r["height_mm"], r["face_ratio_min"], r["face_ratio_max"],
                                     tuple(int(x) for x in r["sheet_layouts"].split(","))))
        for sp in [*known[:1], *P.PAKISTAN_SPECS, *known[1:], *P.EXTRA_SPECS]:   # passport first: it is the default
            self.spec.addItem(sp.name, sp)
        self.spec.addItem("Other size…", None)
        self.spec.currentIndexChanged.connect(self._spec_changed)
        l1.addWidget(self.spec)
        self.bar = CaptureBar(ctx, sides=("photo",), webcam_overlay=self._overlay)
        self.bar.captured.connect(self._captured)
        l1.addWidget(self.bar)
        self.view = PicLabel(520, 390, "No photo yet")
        self.view.setStyleSheet(f"background: {T.BG}; border-radius: 8px; color: {T.MUTED};")
        l1.addWidget(self.view)
        self.warns = T.label("", wrap=True)
        l1.addWidget(self.warns)
        l1.addWidget(T.button("Clear", "ghost", self._clear, "Remove this photo, ready for the next customer"))
        left.addWidget(c1)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        root.addWidget(lw, 1)

        c2, l2 = T.card(title="Photo")
        self.out = PicLabel(210, 270)
        self.out.setStyleSheet(f"border: 1px solid {T.LINE};")
        l2.addWidget(self.out, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.white = QComboBox()
        self.white.addItem("Keep original background", None)
        for name, col in P.BACKGROUNDS.items():
            self.white.addItem(f"{name} background", col)
        self.white.setCurrentIndex(1)
        self.white.currentIndexChanged.connect(lambda _: self._render())
        self.dress = QComboBox()
        self.dress.setIconSize(QSize(44, 30))
        for d in P.DRESSES:
            self.dress.addItem("No dress change" if d == "None" else d, d)
            if d != "None":
                self.dress.setItemIcon(self.dress.count() - 1, QIcon(T.bgr_to_pixmap(P.dress_thumb(d))))
        self.dress.setToolTip("Puts a real coat on the photo, under the chin. Fine for school and job forms; "
                              "passport and visa offices may refuse an edited photo.")
        self.dress.currentIndexChanged.connect(self._dress_changed)
        self.straight = QCheckBox("Straighten head")
        self.straight.setChecked(True)
        self.straight.toggled.connect(lambda _: self._render(redetect=True))
        self.light = QCheckBox("Improve light")
        self.light.setToolTip("Lifts the darker side of the face, corrects a dark photo and sharpens a little. "
                              "The colour of the skin stays the same.")
        self.light.setChecked(ctx.db.get("photo_light", "1") == "1")
        self.light.toggled.connect(lambda on: self._keep("photo_light", on))
        self.move_dress = QCheckBox("Arrows move the dress")
        self.move_dress.setToolTip("The arrows, + and - then move and resize the dress, not the photo.")
        self.move_dress.hide()
        self.official = QCheckBox("Official photo · crop only")
        self.official.setToolTip("Keeps the original face, clothes, light and background. Check the issuing authority’s rules.")
        self.official.toggled.connect(self._official_mode)
        l2.addWidget(self.official)
        l2.addWidget(self.white)
        l2.addWidget(self.dress)
        ticks = WrapRow()
        for w in (self.straight, self.light, self.move_dress):
            ticks.addWidget(w)
        l2.addLayout(ticks)
        g = QGridLayout()
        for (txt, dx, dy, dz, r, c) in (("▲", 0, -0.02, 0, 0, 1), ("◀", -0.02, 0, 0, 1, 0), ("▶", 0.02, 0, 0, 1, 2),
                                        ("▼", 0, 0.02, 0, 2, 1), ("＋", 0, 0, 0.04, 0, 3), ("－", 0, 0, -0.04, 2, 3)):
            g.addWidget(T.button(txt, "", lambda _=False, dx=dx, dy=dy, dz=dz: self._nudge(dx, dy, dz)), r, c)
        g.addWidget(T.button("Reset", "ghost", lambda: self._nudge(None, None, None)), 1, 1)
        l2.addLayout(g)
        self.ratio = T.label("", "Muted")
        l2.addWidget(self.ratio)
        l2.addStretch(1)
        root.addWidget(c2, 0, 290)

        c3, l3 = T.card(title="Print sheet")
        sh = WrapRow()
        self.count = QComboBox()
        self.paper = QComboBox()
        self.paper.addItems(list(P.PAPERS))
        self.paper.setCurrentText("A4")
        self.paper.currentIndexChanged.connect(self._counts)
        self.grid = QComboBox()
        self.grid.currentIndexChanged.connect(self._show_sheet)
        self.count.currentIndexChanged.connect(self._grids)
        sh.addWidget(self.count, 1)
        sh.addWidget(self.paper, 1)
        l3.addLayout(sh)
        l3.addWidget(self.grid)
        self.border = QCheckBox("Black border")
        self.border.setToolTip("A thin black line around every photo. The size of the photo stays the same.")
        self.border.setChecked(ctx.db.get("photo_border", "0") == "1")
        self.border.toggled.connect(lambda on: self._keep("photo_border", on))
        l3.addWidget(self.border)
        self.sheet = PicLabel(250, 220, "The sheet shows here before you print it")
        self.sheet.setWordWrap(True)
        self.sheet.setStyleSheet(f"background: {T.BG}; border-radius: 8px; color: {T.MUTED}; padding: 6px;")
        l3.addWidget(self.sheet, alignment=Qt.AlignmentFlag.AlignHCenter)
        acts = WrapRow()
        acts.addWidget(T.button("Save sheet PDF", "", self._save_sheet))
        acts.addWidget(T.button("Print sheet", "primary", self._print))
        l3.addLayout(acts)
        more = WrapRow()
        more.addWidget(T.button("Send on WhatsApp…", "", self._whatsapp, "Save the photo and open the customer's chat"))
        more.addWidget(T.button("Save as…", "ghost", self._save_as, "JPG, PDF or Word"))
        l3.addLayout(more)
        l3.addWidget(T.button("Use for a portal upload →", "ghost", self._to_portal))
        l3.addStretch(1)
        root.addWidget(c3, 0, 290)
        self._spec_changed()

    # ------------------------------------------------------------------
    def _spec_changed(self):
        spec = self.spec.currentData()
        if spec is None:
            size = self._ask_size()
            if size is None:
                self.spec.setCurrentIndex(self._spec_at)
                return
            spec = P.custom_spec(*size)
            at = self.spec.count() - 1
            self.spec.blockSignals(True)
            self.spec.insertItem(at, spec.name, spec)   # stays in the list until the app closes
            self.spec.setCurrentIndex(at)
            self.spec.blockSignals(False)
        self._spec_at = self.spec.currentIndex()
        if not self.official.isChecked() and (spec.background or self._spec.background):    # a blue form photo must not leave the next passport blue
            self.white.setCurrentIndex(self.white.findText(f"{spec.background or 'White'} background"))
        self._spec = spec
        self._counts()
        self._render()

    def _ask_size(self) -> tuple[float, float] | None:
        d = QDialog(self)
        d.setWindowTitle("Other photo size")
        f = QFormLayout(d)
        unit = QComboBox()
        unit.addItem("Millimetres", 1.0)
        unit.addItem("Inches", 25.4)
        w, h = QDoubleSpinBox(), QDoubleSpinBox()
        last = self.ctx.db.get("photo_custom") or [35, 45]

        def ranges():
            k = unit.currentData()
            for box, top, v in ((w, 190, last[0]), (h, 280, last[1])):
                box.setDecimals(0 if k == 1 else 2)
                box.setSingleStep(1 if k == 1 else 0.25)
                box.setRange(15 / k, top / k)
                box.setValue(v / k)
        unit.currentIndexChanged.connect(ranges)
        ranges()
        f.addRow("Unit", unit)
        f.addRow("Width", w)
        f.addRow("Height", h)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if not d.exec():
            return None
        size = [round(b.value() * unit.currentData(), 1) for b in (w, h)]
        self.ctx.db.set("photo_custom", size)
        return size[0], size[1]

    def _keep(self, key: str, on: bool):
        """The shop's choice stays for the next customers."""
        self.ctx.db.set(key, "1" if on else "0")
        self._render()

    def _dress_changed(self):
        self.dress_x, self.dress_y, self.dress_size = 0.0, 0.0, 1.0
        on = self.dress.currentData() != "None"
        self.move_dress.setVisible(on)
        if not on:
            self.move_dress.setChecked(False)
        self._render()

    def _counts(self):
        keep = self.count.currentData()
        fits = P.counts_that_fit(self._spec, P.PAPERS[self.paper.currentText()])
        if not fits:   # a big size does not go on small photo paper
            self.paper.setCurrentText("A4")
            return
        self.count.blockSignals(True)
        self.count.clear()
        for n in fits:
            self.count.addItem(f"{n} photos", n)
        if keep is not None and self.count.findData(keep) >= 0:
            self.count.setCurrentIndex(self.count.findData(keep))
        self.count.blockSignals(False)
        self._grids()

    def _grids(self):
        n = self.count.currentData()
        old = self.grid.currentData()
        self.grid.blockSignals(True)
        self.grid.clear()
        self.grid.addItem(tr("Auto grid"), 0)
        for cols in range(1, (n or 0) + 1):
            try:
                P.sheet_positions(n, self._spec, P.PAPERS[self.paper.currentText()], columns=cols)
            except ValueError:
                continue
            self.grid.addItem(f"{cols} columns × {(n + cols - 1) // cols} rows", cols)
        self.grid.setCurrentIndex(max(0, self.grid.findData(old)))
        self.grid.blockSignals(False)
        self._show_sheet()

    def _official_mode(self, enabled):
        controls = (self.white, self.dress, self.straight, self.light, self.border)
        if enabled:
            self._previous = (self.white.currentIndex(), self.dress.currentIndex(),
                              self.straight.isChecked(), self.light.isChecked(), self.border.isChecked())
        values = (0, 0, False, False, False) if enabled else self._previous
        for control, value in zip(controls, values):
            control.blockSignals(True)
            if isinstance(control, QComboBox):
                control.setCurrentIndex(value)
            else:
                control.setChecked(value)
            control.blockSignals(False)
            control.setEnabled(not enabled)
        self.move_dress.setChecked(False)
        self.move_dress.setVisible(self.dress.currentData() != "None")
        self._render(redetect=True)

    def _show_sheet(self, *_):
        """The sheet as it will print, on the chosen paper."""
        if self.final is not None:
            img = P.sheet_image(self.photo, self._spec, self.count.currentData(), P.PAPERS[self.paper.currentText()], 100, self.grid.currentData())
            self.sheet.setPixmap(T.bgr_to_pixmap(img, 238, 208))

    def _overlay(self, frame):
        info = P.detect_face(frame)
        return P.guide_overlay(frame, info, self._spec)

    def _captured(self, img, side, source):
        try:
            folder = self.ctx.token_folder()
            p = folder / f"photo-raw-{datetime.now():%H%M%S}.jpg"
            save_image(str(p), img)
            self.ctx.register(p, "photo")
        except C.CounterError as e:
            T.warn(self, str(e))
            return
        self.src = img
        self.nx = self.ny = self.dress_x = self.dress_y = 0.0
        self.zoom = self.dress_size = 1.0
        self._render(redetect=True)

    def _clear(self):
        self.src = self.info = self.final = self.photo = self._person = self._saved_line = None
        self.nx = self.ny = 0.0
        self.zoom = 1.0
        self.view.setText(tr("No photo yet"))
        self.out.clear()
        self.sheet.setText(tr("The sheet shows here before you print it"))
        self.warns.setText("")
        self.ratio.setText("")

    def _nudge(self, dx, dy, dz):
        if self.move_dress.isChecked():
            if dx is None:
                self.dress_x, self.dress_y, self.dress_size = 0.0, 0.0, 1.0
            else:
                self.dress_x = max(-0.4, min(0.4, self.dress_x + dx))
                self.dress_y = max(-0.4, min(0.4, self.dress_y + dy))
                self.dress_size = max(0.7, min(1.4, self.dress_size + dz))
        elif dx is None:
            self.nx = self.ny = 0.0
            self.zoom = 1.0
        else:
            self.nx += dx
            self.ny += dy
            self.zoom = max(0.6, min(1.6, self.zoom + dz))
        self._render()

    def _render(self, redetect: bool = False):
        if self.src is None:
            return
        if redetect or self.info is None:
            self._work = P.upright(self.src)
            self.info = P.detect_face(self._work)
            if self.straight.isChecked():
                self._work, self.info = P.straighten(self._work, self.info)
            self._person = P.find_person(self._work, self.info)
        self.view.setPixmap(T.bgr_to_pixmap(P.guide_overlay(self._work, self.info, self._spec), 520, 390))
        self.final = P.crop_to_spec(self._work, self.info, self._spec, 300, self.nx, self.ny, self.zoom, None if self.official.isChecked() else self._person,
                                    self.white.currentData(), self.dress.currentData(), self.light.isChecked(),
                                    self.dress_y, self.dress_size, self.dress_x)
        self.photo = P.with_border(self.final) if self.border.isChecked() else self.final
        self.out.setPixmap(T.bgr_to_pixmap(self.photo, 210, 270))
        self._show_sheet()
        w = self.info.warnings
        if self.light.isChecked():
            w = [P.SHADE_FIXED if x == P.SHADE else x for x in w]
        self.warns.setText("✔ Face found. Looks good." if not w else "⚠ " + "\n⚠ ".join(w))
        self.warns.setStyleSheet(f"color: {T.OK if not w else T.WARN};")
        r = P.head_ratio(self.info, self._spec, self.zoom)
        self.ratio.setText(f"Head fills {r:.0%} of the height (target {self._spec.face_min:.0%}–"
                           f"{self._spec.face_max:.0%})" if r else "")
        good = r is None or self._spec.face_min <= round(r, 2) <= self._spec.face_max
        self.ratio.setStyleSheet("" if good else f"color: {T.WARN};")

    def _sheet_pdf(self):
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return None
        out = self.ctx.token_folder() / f"photo-sheet-{datetime.now():%H%M%S}.pdf"
        P.sheet_pdf(self.photo, self._spec, self.count.currentData(), out, P.PAPERS[self.paper.currentText()], self.grid.currentData())
        self.ctx.register(out, "photo")
        return out

    def _charge(self, sheets: int = 0, paper: str = ""):
        """Saving puts one sheet on the ticket, once per photo. Printing puts every sheet printed there, in
        place of the saved one."""
        now = (self.ctx.job_id, id(self.src))
        saved = self._saved_line if self._saved_line and self._saved_line[:2] == now else None
        if saved and not sheets:
            return
        if saved:
            C.remove_item(self.ctx.db, saved[2])
        line = self.ctx.add_line(R.code_for(self.ctx.db, "passport_set", paper), sheets or 1,
                                 f"Photo sheet {self.count.currentData()} × {self._spec.width_mm:g}×"
                                 f"{self._spec.height_mm:g} mm", "webcam")
        self._saved_line = None if sheets else (*now, line)

    def _save_sheet(self):
        try:
            out = self._sheet_pdf()
            if out:
                self._charge()
                T.info(self, f"Saved to the token folder:\n{out}")
        except C.CounterError as e:
            T.warn(self, str(e))

    def _print(self):
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return
        dlg = PrintOptions(self.ctx, self, colour=True, service="passport_set")
        if not dlg.exec():
            return
        o = dlg.opts
        try:
            out = self._sheet_pdf()
            try:
                printers.print_pdf(out, o["printer"], o["colour"], "none", o["copies"])
            except printers.PrintError as e:
                self._charge()   # the sheet is saved: printing it again does not bill it twice
                T.warn(self, f"{e}\n\nThe sheet PDF is saved in the token folder.")
                return
            self._charge(o["copies"], o["paper"])
            self.ctx.db.audit("print", self.ctx.staff_id, f"passport sheet x{o['copies']}")
        except C.CounterError as e:
            T.warn(self, str(e))

    def _photo_file(self, suffix=".jpg"):
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return None
        out = self.ctx.token_folder() / f"photo-{datetime.now():%H%M%S}{suffix}"
        save_image(str(out), self.photo, 95)
        self.ctx.register(out, "photo")
        return out

    def _whatsapp(self):
        from ... import whatsapp as WA  # noqa: PLC0415
        from .extra import _ask_number  # noqa: PLC0415
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return
        num = _ask_number(self, "Send the photo on WhatsApp")
        if not num:
            return
        out = self._photo_file()
        if not out:
            return
        WA.copy_file(out)
        WA.open_chat(num, "Your photo from " + (self.ctx.db.shop()["name"] if self.ctx.db.shop() else "the shop"))
        self.ctx.db.audit("whatsapp", self.ctx.staff_id, "passport photo sent")
        T.info(self, "WhatsApp is opening the customer's chat.\n\nThe photo is copied: click in the message box, "
                     "press Ctrl+V, then Send.\n\nThe photo is also saved in the token folder:\n" + str(out))

    def _save_as(self):
        from PySide6.QtWidgets import QFileDialog  # noqa: PLC0415

        from ... import export as X  # noqa: PLC0415
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return
        path, kind = QFileDialog.getSaveFileName(self, "Save the photo", f"Photo {datetime.now():%Y-%m-%d %H%M}",
                                              "JPG picture (*.jpg);;PDF sheet (*.pdf);;Word document (*.docx)")
        if not path:
            return
        if not path.lower().endswith((".jpg", ".jpeg", ".pdf", ".docx")):   # the name was typed without an ending
            path += ".pdf" if "PDF" in kind else ".docx" if "Word" in kind else ".jpg"
        try:
            if path.lower().endswith(".pdf") or path.lower().endswith(".docx"):
                pdf = self._sheet_pdf()
                if not pdf:
                    return
                if path.lower().endswith(".docx"):
                    X.pdf_to_docx(pdf, path)
                else:
                    import shutil  # noqa: PLC0415
                    shutil.copyfile(pdf, path)
                self._charge()
            else:
                save_image(path, self.photo, 95)
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"Could not save: {e}")
            return
        T.info(self, f"Saved:\n{path}")

    def _to_portal(self):
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return
        self.go("portal", image=self.final.copy())
