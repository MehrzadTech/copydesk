"""Passport photo desk: face guide and checks → white background → crop to spec → sheet."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...devices import printers
from ...modules.bills import counter as C
from ...modules.cnic_copy.detect import save_image
from ...modules.passport_photo import photo as P
from .. import theme as T
from ..capture import CaptureBar
from ..dialogs import PrintOptions


class PassportScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.src = None
        self.info = None
        self.final = None
        self.nx = self.ny = 0.0
        self.zoom = 1.0
        self._spec = P.PASSPORT
        root = QHBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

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
        self.view = QLabel("No photo yet")
        self.view.setFixedSize(520, 390)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setStyleSheet(f"background: {T.BG}; border-radius: 8px; color: {T.MUTED};")
        l1.addWidget(self.view)
        self.warns = T.label("", wrap=True)
        l1.addWidget(self.warns)
        left.addWidget(c1)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        root.addWidget(lw, 1)

        c2, l2 = T.card(title="Photo")
        self.out = QLabel()
        self.out.setFixedSize(210, 270)
        self.out.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.out.setStyleSheet(f"border: 1px solid {T.LINE};")
        l2.addWidget(self.out, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.white = QComboBox()
        self.white.addItem("Keep original background", None)
        for name, col in P.BACKGROUNDS.items():
            self.white.addItem(f"{name} background", col)
        self.white.setCurrentIndex(1)
        self.white.currentIndexChanged.connect(lambda _: self._render(False))
        self.dress = QComboBox()
        for d in P.DRESSES:
            self.dress.addItem("No dress change" if d == "None" else d, d)
        self.dress.setToolTip("Draws a formal coat or waistcoat with a tie. Fine for school and job forms; "
                              "passport and visa offices may refuse an edited photo.")
        self.dress.currentIndexChanged.connect(lambda _: self._render(False))
        self.straight = QCheckBox("Straighten head")
        self.straight.setChecked(True)
        self.straight.toggled.connect(self._render)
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
        sh = QHBoxLayout()
        self.count = QComboBox()
        self.paper = QComboBox()
        self.paper.addItems(list(P.PAPERS))
        self.paper.setCurrentText("A4")
        self.paper.currentIndexChanged.connect(self._counts)
        sh.addWidget(self.count)
        sh.addWidget(self.paper)
        l2.addLayout(sh)
        acts = QHBoxLayout()
        acts.addWidget(T.button("Save sheet PDF", "", self._save_sheet))
        acts.addWidget(T.button("Print sheet", "primary", self._print))
        l2.addLayout(acts)
        more = QHBoxLayout()
        more.addWidget(T.button("Send on WhatsApp…", "", self._whatsapp, "Save the photo and open the customer's chat"))
        more.addWidget(T.button("Save as…", "ghost", self._save_as, "JPG, PDF or Word"))
        l2.addLayout(more)
        l2.addWidget(T.button("Use for a portal upload →", "ghost", self._to_portal))
        l2.addStretch(1)
        c2.setFixedWidth(330)
        root.addWidget(c2)
        self._spec_changed()

    # ------------------------------------------------------------------
    def _spec_changed(self):
        self._spec = self.spec.currentData() or P.PASSPORT
        self._counts()
        self._render()

    def _counts(self):
        keep = self.count.currentData()
        self.count.clear()
        for n in P.counts_that_fit(self._spec, P.PAPERS[self.paper.currentText()]):
            self.count.addItem(f"{n} photos", n)
        if keep is not None and self.count.findData(keep) >= 0:
            self.count.setCurrentIndex(self.count.findData(keep))

    def _overlay(self, frame):
        info = P.detect_face(frame)
        return P.guide_overlay(frame, info, self._spec)

    def _captured(self, img, side, source):
        self.src = img
        self.nx = self.ny = 0.0
        self.zoom = 1.0
        try:
            folder = self.ctx.token_folder()
            p = folder / f"photo-raw-{datetime.now():%H%M%S}.jpg"
            save_image(str(p), img)
            self.ctx.register(p, "photo")
        except C.CounterError as e:
            T.warn(self, str(e))
            return
        self._render()

    def _nudge(self, dx, dy, dz):
        if dx is None:
            self.nx = self.ny = 0.0
            self.zoom = 1.0
        else:
            self.nx += dx
            self.ny += dy
            self.zoom = max(0.6, min(1.6, self.zoom + dz))
        self._render(redetect=False)

    def _render(self, redetect: bool = True):
        if self.src is None:
            return
        img = self.src
        if redetect or self.info is None:
            self.info = P.detect_face(img)
            self._work = img
            if self.straight.isChecked() and self.info.box:
                self._work, self.info = P.straighten(img, self.info)
            self._mask = P.person_mask(self._work, self.info) if self.info.box else None
            self._bgs = {}
        col = self.white.currentData()
        if col is None or self._mask is None:
            base = self._work
        else:
            if col not in self._bgs:
                self._bgs[col] = P.replace_background(self._work, self.info, col, self._mask)
            base = self._bgs[col]
        dress = self.dress.currentData()
        if dress and dress != "None" and self.info.box:
            base = P.add_dress(base, self.info, dress, self._mask)
        self.view.setPixmap(T.bgr_to_pixmap(P.guide_overlay(self._work, self.info, self._spec), 520, 390))
        self.final = P.crop_to_spec(base, self.info, self._spec, 300, self.nx, self.ny, self.zoom)
        self.out.setPixmap(T.bgr_to_pixmap(self.final, 210, 270))
        w = self.info.warnings
        self.warns.setText("✔ Face found. Looks good." if not w else "⚠ " + "\n⚠ ".join(w))
        self.warns.setStyleSheet(f"color: {T.OK if not w else T.WARN};")
        r = P.face_ratio_in(self.final)
        self.ratio.setText(f"Head fills {r:.0%} of the height (target {self._spec.face_min:.0%}–"
                           f"{self._spec.face_max:.0%})" if r else "")

    def _sheet_pdf(self):
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return None
        out = self.ctx.token_folder() / f"photo-sheet-{datetime.now():%H%M%S}.pdf"
        P.sheet_pdf(self.final, self._spec, self.count.currentData(), out, P.PAPERS[self.paper.currentText()])
        self.ctx.register(out, "photo")
        self.ctx.add_line("passport_set", 1, f"Photo sheet {self.count.currentData()} × "
                                             f"{self._spec.width_mm:g}×{self._spec.height_mm:g} mm", "webcam")
        return out

    def _save_sheet(self):
        out = self._sheet_pdf()
        if out:
            T.info(self, f"Saved to the token folder:\n{out}")

    def _print(self):
        if self.final is None:
            T.warn(self, "Take or import a photo first.")
            return
        dlg = PrintOptions(self.ctx, self, colour=True, service="passport_set")
        if not dlg.exec():
            return
        out = self._sheet_pdf()
        o = dlg.opts
        try:
            printers.print_pdf(out, o["printer"], True, "none", o["copies"])
            self.ctx.db.audit("print", self.ctx.staff_id, "passport sheet")
        except printers.PrintError as e:
            T.warn(self, f"{e}\n\nThe sheet PDF is saved in the token folder.")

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
        path, _ = QFileDialog.getSaveFileName(self, "Save the photo", f"Photo {datetime.now():%Y-%m-%d %H%M}",
                                              "JPG picture (*.jpg);;PDF sheet (*.pdf);;Word document (*.docx)")
        if not path:
            return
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
            else:
                if not path.lower().endswith((".jpg", ".jpeg")):
                    path += ".jpg"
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
