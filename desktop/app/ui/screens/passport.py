"""Passport photo desk: face guide and checks → white background → crop to spec → sheet."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QVBoxLayout, QWidget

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
        self.final = None
        self._mask = None
        self._saved_line = None   # (token, photo, ticket line) of a sheet saved but not printed yet
        self.nx = self.ny = 0.0
        self.zoom = 1.0
        self._spec = P.PASSPORT
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        left = QVBoxLayout()
        left.addWidget(T.page_header("Passport photo", "Customer in front of the webcam and a white sheet, or "
                                     "import their photo. Head and shoulders, straight, no shadows."))
        c1, l1 = T.card(title="Capture")
        self.spec = QComboBox()
        for r in ctx.catalog.q("SELECT * FROM photo_spec ORDER BY id"):
            sp = P.PhotoSpec(r["name"], r["width_mm"], r["height_mm"], r["face_ratio_min"], r["face_ratio_max"],
                             tuple(int(x) for x in r["sheet_layouts"].split(",")))
            self.spec.addItem(r["name"], sp)
        for sp in P.EXTRA_SPECS:
            self.spec.addItem(sp.name, sp)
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
        for d in P.DRESSES:
            self.dress.addItem("No dress change" if d == "None" else d, d)
        self.dress.setToolTip("Draws a formal coat or waistcoat with a tie. Fine for school and job forms; "
                              "passport and visa offices may refuse an edited photo.")
        self.dress.currentIndexChanged.connect(lambda _: self._render())
        self.straight = QCheckBox("Straighten head")
        self.straight.setChecked(True)
        self.straight.toggled.connect(lambda _: self._render(redetect=True))
        l2.addWidget(self.white)
        l2.addWidget(self.dress)
        l2.addWidget(self.straight)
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
        self.count.currentIndexChanged.connect(self._show_sheet)
        sh.addWidget(self.count, 1)
        sh.addWidget(self.paper, 1)
        l3.addLayout(sh)
        self.sheet = PicLabel(250, 300, "The sheet shows here before you print it")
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
        self._spec = self.spec.currentData() or P.PASSPORT
        self._counts()
        self._render()

    def _counts(self):
        keep = self.count.currentData()
        self.count.blockSignals(True)
        self.count.clear()
        for n in P.counts_that_fit(self._spec, P.PAPERS[self.paper.currentText()]):
            self.count.addItem(f"{n} photos", n)
        if keep is not None and self.count.findData(keep) >= 0:
            self.count.setCurrentIndex(self.count.findData(keep))
        self.count.blockSignals(False)
        self._show_sheet()

    def _show_sheet(self, *_):
        """The sheet as it will print, on the chosen paper."""
        if self.final is not None:
            img = P.sheet_image(self.final, self._spec, self.count.currentData(), P.PAPERS[self.paper.currentText()], 100)
            self.sheet.setPixmap(T.bgr_to_pixmap(img, 238, 288))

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
        self.nx = self.ny = 0.0
        self.zoom = 1.0
        self._render(redetect=True)

    def _clear(self):
        self.src = self.info = self.final = self._mask = self._saved_line = None
        self.nx = self.ny = 0.0
        self.zoom = 1.0
        self.view.setText(tr("No photo yet"))
        self.out.clear()
        self.sheet.setText(tr("The sheet shows here before you print it"))
        self.warns.setText("")
        self.ratio.setText("")

    def _nudge(self, dx, dy, dz):
        if dx is None:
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
            self._work, self.info = self.src, P.detect_face(self.src)
            if self.straight.isChecked():
                self._work, self.info = P.straighten(self.src, self.info)
            self._mask = P.person_mask(self._work, self.info)
        self.view.setPixmap(T.bgr_to_pixmap(P.guide_overlay(self._work, self.info, self._spec), 520, 390))
        self.final = P.crop_to_spec(self._work, self.info, self._spec, 300, self.nx, self.ny, self.zoom, self._mask,
                                    self.white.currentData(), self.dress.currentData())
        self.out.setPixmap(T.bgr_to_pixmap(self.final, 210, 270))
        self._show_sheet()
        w = self.info.warnings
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
        P.sheet_pdf(self.final, self._spec, self.count.currentData(), out, P.PAPERS[self.paper.currentText()])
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
        save_image(str(out), self.final, 95)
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
                save_image(path, self.final, 95)
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"Could not save: {e}")
            return
        T.info(self, f"Saved:\n{path}")

    def _to_portal(self):
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return
        self.go("portal", image=self.final.copy())
