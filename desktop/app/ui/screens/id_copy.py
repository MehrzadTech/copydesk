"""ID copy: capture front and back → auto-crop to true size → duplex A4 → print / PDF / .docx."""
from __future__ import annotations

from datetime import datetime

import cv2
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QLineEdit, QSpinBox,
                               QVBoxLayout, QWidget)

from ...devices import printers
from ...i18n import tr
from ...modules.bills import counter as C
from ...modules.cnic_copy import detect, layout as L
from .. import theme as T
from ..responsive import PicLabel, ScrollColumn, WrapRow
from ..capture import CaptureBar
from ..corner_dialog import CornerDialog
from ..dialogs import PrintOptions, print_two_sided
from ..tone_picker import TonePicker

KINDS = [("auto", "Any ID card · size found automatically"),
         ("ID-1", "ID-1 card · CNIC, licence, student card (85.6 × 54 mm)"),
         ("ID-2", "ID-2 card (105 × 74 mm)"),
         ("ID-3", "ID-3 · passport data page (125 × 88 mm)"),
         ("custom", "Custom size…")]


def live_card_overlay(frame):
    out = frame.copy()
    c, score = detect.find_card_corners(frame)
    if c is not None:
        col = (76, 138, 30) if score > 0.7 else (0, 119, 199)
        cv2.polylines(out, [c.astype(int)], True, col, 4)
    return out


class SideBox(QWidget):
    def __init__(self, title: str, set_corners):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.title = T.label(title, "H2")
        self.pic = PicLabel(300, 190, "Not captured yet")
        self.pic.setStyleSheet(f"background: {T.BG}; border: 1px dashed #AEB8D6; border-radius: 8px; color: {T.MUTED};")
        self.note = T.label("", "Muted", wrap=True)
        lay.addWidget(self.title)
        lay.addWidget(self.pic)
        lay.addWidget(self.note)
        self.b_corners = T.button("Set corners by hand", "ghost", set_corners)
        self.b_corners.setEnabled(False)
        lay.addWidget(self.b_corners)
        lay.addStretch(1)


class NumberBox(QSpinBox):
    """A plain box to type a number in: a click selects what is there, so typing replaces it."""

    def __init__(self, most: int):
        super().__init__()
        self.setRange(1, most)
        self.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.setMinimumWidth(80)

    def focusInEvent(self, e):  # noqa: N802
        super().focusInEvent(e)
        QTimer.singleShot(0, self, self.selectAll)


class IdCopyScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.raw = {"front": None, "back": None}
        self.card = {"front": None, "back": None}
        self.flat = {"front": None, "back": None}
        self.kinds = {"front": None, "back": None}
        self.corners = {"front": None, "back": None}    # set by hand, in photo pixels
        self.flipped = {"front": False, "back": False}  # turned 180 degrees by the operator
        self.done_key = {"front": None, "back": None}   # what the flattened card was made from
        self.charged_for, self.charged = None, 0        # the card billed, and for how many copies
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        left = QVBoxLayout()
        left.addWidget(T.page_header("ID copy", "Scan or phone photo, front first, then back. The card is cut out by "
                                     "itself. Copies land back-to-back at true size."))
        c1, l1 = T.card(title="1. Card type")
        self.kind = QComboBox()
        for k, t in KINDS:
            self.kind.addItem(t, k)
        self.kind.currentIndexChanged.connect(self._reprocess)
        l1.addWidget(self.kind)
        cr = QHBoxLayout()
        self.cw, self.ch = QDoubleSpinBox(), QDoubleSpinBox()
        for s, v in ((self.cw, 85.6), (self.ch, 54.0)):
            s.setRange(20, 200)
            s.setSuffix(" mm")
            s.setValue(v)
            s.valueChanged.connect(self._reprocess)
            cr.addWidget(s)
        self.custom_row = QWidget()
        self.custom_row.setLayout(cr)
        self.custom_row.hide()
        l1.addWidget(self.custom_row)
        self.grey = QCheckBox("Greyscale copy")
        self.grey.toggled.connect(self._reprocess)
        l1.addWidget(self.grey)
        left.addWidget(c1)

        c2, l2 = T.card(title="2. Capture")
        sides = QHBoxLayout()
        self.b_front = T.button("Capturing: FRONT", "primary", lambda: self._set_side("front"))
        self.b_back = T.button("Back", "", lambda: self._set_side("back"))
        sides.addWidget(self.b_front)
        sides.addWidget(self.b_back)
        l2.addLayout(sides)
        self.bar = CaptureBar(ctx, webcam_overlay=live_card_overlay)
        self.bar.captured.connect(self._captured)
        l2.addWidget(self.bar)
        boxes = WrapRow(spacing=12, fill=True)
        self.box = {"front": SideBox("Front", lambda: self._set_corners("front")),
                    "back": SideBox("Back", lambda: self._set_corners("back"))}
        boxes.addWidget(self.box["front"])
        boxes.addWidget(self.box["back"])
        l2.addLayout(boxes)
        tools = WrapRow()
        tools.addWidget(T.button("Swap sides", "ghost", self._swap))
        tools.addWidget(T.button("Rotate back 180°", "ghost", lambda: self._rotate("back")))
        tools.addWidget(T.button("Rotate front 180°", "ghost", lambda: self._rotate("front")))
        tools.addStretch(1)
        tools.addWidget(T.button("Clear", "ghost", self._clear))
        l2.addLayout(tools)
        left.addWidget(c2)
        c4, l4 = T.card(title="3. Correction before printing",
                        sub="Tap the look you want; the print uses it.")
        self.tone = TonePicker(ctx, "card")
        self.tone.changed.connect(lambda *_: self._retone())
        l4.addWidget(self.tone)
        left.addWidget(c4)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(680)
        self.steps = ScrollColumn(lw)
        self.steps.setMaximumWidth(692)
        root.addWidget(self.steps, 3)

        c3, l3 = T.card(title="4. Layout preview", sub="A4 at print scale")
        opts = WrapRow()
        self.mode = QComboBox()
        self.mode.addItem("Both sides on one page", "same_page")
        self.mode.addItem("Double-sided (back behind front)", "duplex")
        self.mode.currentIndexChanged.connect(self._preview)
        self.copies = NumberBox(999)
        self.copies.valueChanged.connect(self._preview)
        number = QWidget()
        nl = QHBoxLayout(number)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.addWidget(T.label("No. of copies"))
        nl.addWidget(self.copies)
        opts.addWidget(self.mode, 1, 200)
        opts.addWidget(number)
        l3.addLayout(opts)
        st = WrapRow()
        self.stamp = QLineEdit()
        self.stamp.setPlaceholderText("Purpose stamp, e.g. bank account (optional)")
        self.stamp.editingFinished.connect(self._reprocess)
        self.marks = QCheckBox("Crop marks")
        self.marks.setChecked(True)
        st.addWidget(self.stamp, 1, 200)
        st.addWidget(self.marks)
        l3.addLayout(st)
        pv = QHBoxLayout()
        self.page_lbl = [PicLabel(230, 326), PicLabel(230, 326)]
        for lab in self.page_lbl:
            lab.setStyleSheet(f"background: white; border: 1px solid {T.LINE};")
            pv.addWidget(lab)
        l3.addLayout(pv)
        self.page_cap = T.label("", "Muted", wrap=True)
        l3.addWidget(self.page_cap)
        acts = WrapRow()
        acts.addWidget(T.button("Save PDF", "", self._save_pdf))
        acts.addWidget(T.button("Save .docx", "", self._save_docx))
        acts.addStretch(1)
        acts.addWidget(T.button("Print", "primary", self._print))
        l3.addLayout(acts)
        l3.addWidget(T.button("Printer calibration sheet…", "ghost", self._calibration))
        l3.addStretch(1)
        root.addWidget(c3, 2)
        ctx.job_changed.connect(lambda _: self._load_stamp())

    # ------------------------------------------------------------------
    def showEvent(self, e):
        self._load_stamp()
        super().showEvent(e)

    def _load_stamp(self):
        if self.ctx.job_id:
            self.stamp.setText(C.job(self.ctx.db, self.ctx.job_id)["purpose_stamp"])

    def _set_side(self, side):
        self.bar.side = side
        self.b_front.setText("Capturing: FRONT" if side == "front" else "Front")
        self.b_back.setText("Capturing: BACK" if side == "back" else "Back")
        self.b_front.setProperty("kind", "primary" if side == "front" else "")
        self.b_back.setProperty("kind", "primary" if side == "back" else "")
        for b in (self.b_front, self.b_back):
            b.style().unpolish(b)
            b.style().polish(b)

    def _captured(self, img, side, source):
        try:
            folder = self.ctx.token_folder()
        except C.CounterError as e:
            T.warn(self, str(e))
            return
        raw_path = folder / f"id-{side}-raw-{datetime.now():%H%M%S}.jpg"
        detect.save_image(str(raw_path), img)
        self.ctx.register(raw_path, "id_scan")
        self.raw[side] = img
        self.corners[side], self.flipped[side] = None, False
        self._process(side, new_picture=True)
        if side == "front":  # the back is turned upright the same way as the front
            self._process("back")
        if side == "front" and self.raw["back"] is None:
            self._set_side("back")
        self._preview()

    def _kind_arg(self):
        k = self.kind.currentData()
        self.custom_row.setVisible(k == "custom")
        return (None if k == "auto" else k), ((self.cw.value(), self.ch.value()) if k == "custom" else None)

    def _process(self, side, new_picture=False):
        img = self.raw[side]
        if img is None:
            return
        k, custom = self._kind_arg()
        front = self.kinds["front"]
        turned = front.turned if side == "back" and self.raw["front"] is not None and front else None
        if k is None and turned is not None and front.found:  # both sides of one card are the same size
            k, custom = front.kind, front.size_mm
        by_hand = self.corners[side]
        key = (id(img), k, custom, None if by_hand is None else by_hand.tobytes(), turned)
        if self.done_key[side] != key:  # finding the card takes a moment: not again for a tone or stamp change
            self.kinds[side] = detect.process_card(img, k, 300, False, custom, clean=False, corners=by_hand, turned=turned)
            self.done_key[side] = key
        res = self.kinds[side]
        self.flat[side] = cv2.rotate(res.image, cv2.ROTATE_180) if self.flipped[side] else res.image
        if side == "front" or self.flat["front"] is None:
            self.tone.set_source(self.flat[side], new_picture=new_picture)
        self._finish(side)
        box = self.box[side]
        box.b_corners.setEnabled(True)
        if res.found:
            box.note.setText(f"Edges found · {res.kind} {res.size_mm[0]:g} × {res.size_mm[1]:g} mm")
        else:
            box.note.setText(tr("Edges not found: the whole picture is used. Press Set corners by hand, or take the photo again."))

    def _finish(self, side):
        """Tone preset, greyscale and stamp on the flattened card, at full resolution."""
        if self.flat[side] is None:
            return
        img = self.tone.apply(self.flat[side])
        if self.grey.isChecked():
            img = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        out = L.apply_stamp(img, C.stamp_text(self.stamp.text()))
        self.card[side] = out
        self.box[side].pic.setPixmap(T.bgr_to_pixmap(out, 300, 190))

    def _retone(self):
        for s in ("front", "back"):
            self._finish(s)
        self._preview()

    def _reprocess(self):
        self._kind_arg()
        if self.ctx.job_id and self.stamp.text() != C.job(self.ctx.db, self.ctx.job_id)["purpose_stamp"]:
            C.set_purpose(self.ctx.db, self.ctx.job_id, self.stamp.text())
        for s in ("front", "back"):
            self._process(s)
        self._preview()

    def _set_corners(self, side):
        if self.raw[side] is None:
            return
        d = CornerDialog(self.raw[side], self.kinds[side].corners if self.kinds[side] else None, self)
        if d.exec() and d.corners is not None:
            self.corners[side] = d.corners
            self._process(side)
            if side == "front":
                self._process("back")
            self._preview()

    def _swap(self):
        for d in (self.raw, self.corners, self.flipped, self.kinds, self.card, self.flat):
            d["front"], d["back"] = d["back"], d["front"]
        self.done_key = {"front": None, "back": None}
        for s, b in self.box.items():
            if self.raw[s] is None:
                b.pic.clear()
                b.pic.setText("Not captured yet")
                b.note.setText("")
                b.b_corners.setEnabled(False)
        self._reprocess()

    def _rotate(self, side):
        if self.raw[side] is not None:
            self.flipped[side] = not self.flipped[side]
            self._process(side)
            self._preview()

    def _clear(self):
        self.raw = {"front": None, "back": None}
        self.card = {"front": None, "back": None}
        self.flat = {"front": None, "back": None}
        self.kinds = {"front": None, "back": None}
        self.corners = {"front": None, "back": None}
        self.flipped = {"front": False, "back": False}
        self.done_key = {"front": None, "back": None}
        self.tone.set_source(None)
        self.tone.reset_choice()
        for b in self.box.values():
            b.pic.clear()
            b.pic.setText("Not captured yet")
            b.note.setText("")
            b.b_corners.setEnabled(False)
        for lab in self.page_lbl:
            lab.clear()
        self.page_cap.setText("")
        self.copies.setValue(1)  # the next customer starts from one copy
        self._set_side("front")

    def _size(self):
        for s in ("front", "back"):
            if self.kinds[s]:
                return self.kinds[s].size_mm
        return (85.6, 54.0)

    def _job(self, opts=None) -> L.Job:
        prof = opts or {}
        dmode = prof.get("duplex") if prof.get("duplex") in ("auto_long", "auto_short", "manual_flip") else "auto_long"
        return L.copies_job(self.copies.value(), self._size(), self.mode.currentData(), self.card["back"] is not None,
                            dmode, prof.get("offset_x", 0.0), prof.get("offset_y", 0.0))

    def _preview(self):
        if self.card["front"] is None:
            return
        try:
            job = self._job()
        except ValueError as e:
            self.page_cap.setText(str(e))
            return
        lay = job.layout
        # Two faces of the first sheet; one-sided, the first and the last page.
        show = [0, 1] if lay.mode == "duplex" else [0] if len(lay.pages) == 1 else [0, len(lay.pages) - 1]
        for i, lab in enumerate(self.page_lbl):
            if i < len(show):
                img = L.preview_image(lay, self.card["front"], self.card["back"], show[i], 2.0)
                lab.setPixmap(T.bgr_to_pixmap(img, 230, 326))
            else:
                lab.clear()
        text = (tr("Page 1 and page 2 are the two faces of one sheet: each back lands exactly behind its front")
                if lay.mode == "duplex" else tr("Front and back side by side on one page")
                if self.card["back"] is not None else tr("Only the front so far: capture the back too"))
        if job.sheets > 1:
            text += "\n" + tr("Sheets of paper:") + f" {job.sheets}"
            if lay.mode != "duplex":
                text += " · " + tr("first and last page shown")
        self.page_cap.setText(text)

    def _ready(self) -> bool:
        if self.card["front"] is None:
            T.warn(self, "Capture the front first.")
            return False
        return True

    def _charge(self):
        """Bill this card once; when more copies are made of it later, only the extra ones are added."""
        key = (self.ctx.job_id, id(self.raw["front"]), id(self.raw["back"]))
        n = self.copies.value() - (self.charged if self.charged_for == key else 0)
        if n <= 0:
            return
        try:
            self.ctx.add_line("id_copy", n, f"ID copy ({self._size()[0]:g} mm card)",
                              "scanner" if n == self.copies.value() else "more")   # more copies: not a new job
            self.charged_for = (self.ctx.job_id, id(self.raw["front"]), id(self.raw["back"]))
            self.charged = self.copies.value()
        except C.CounterError as e:
            T.warn(self, str(e))

    def _out(self, ext):
        return self.ctx.token_folder() / f"id-copy-{datetime.now():%H%M%S}.{ext}"

    def _save_pdf(self, opts=None):
        if not self._ready():
            return None
        out = self._out("pdf")
        L.render_pdf(self._job(opts).layout, self.card["front"], self.card["back"], out, self.marks.isChecked())
        self.ctx.register(out, "pdf")
        self._charge()
        if opts is None:
            T.info(self, f"Saved to the token folder:\n{out}")
        return out

    def _save_docx(self):
        if not self._ready():
            return
        out = self._out("docx")
        L.render_docx(self._job().layout, self.card["front"], self.card["back"], out)
        self.ctx.register(out, "pdf")
        self._charge()
        T.info(self, f"Saved to the token folder:\n{out}")

    def _print(self):
        if not self._ready():
            return
        two_sided = self.mode.currentData() == "duplex" and self.card["back"] is not None
        dlg = PrintOptions(self.ctx, self, duplex=two_sided, colour=not self.grey.isChecked(), service="id_copy",
                           ask_copies=False)
        if not dlg.exec():
            return
        o = dlg.opts
        pdf = self._save_pdf(o)
        if not pdf:
            return
        try:
            count = self.copies.value()   # a copy is one page to bill, however many sides or sheets it takes
            for pages, times in self._job(o).print_runs:
                if not print_two_sided(self, pdf, o["printer"], o["colour"], o["duplex"] if two_sided else "none", times, pages, count):
                    T.warn(self, "Stopped before the second side. The PDF is saved in the token folder.")
                    return
                count = 0
            self.ctx.db.audit("print", self.ctx.staff_id, f"ID copy x{self.copies.value()} on {o['printer']}")
        except printers.PrintError as e:
            T.warn(self, f"{e}\n\nThe PDF is saved in the token folder.")

    def _calibration(self):
        dlg = PrintOptions(self.ctx, self, duplex=True, colour=False, title="Print calibration sheet", service="id_copy")
        if not dlg.exec():
            return
        o = dlg.opts
        from ... import config  # noqa: PLC0415
        out = config.data_dir() / "calibration.pdf"
        L.calibration_pdf(out, o["duplex"] if o["duplex"] in ("auto_long", "auto_short") else "auto_long")
        try:
            if not print_two_sided(self, out, o["printer"], False, o["duplex"], 1, count=0):
                return
            T.info(self, "Hold the printed sheet to the light and measure how far the back cross is from the "
                         "front cross. Enter the offsets in Settings > Devices and printers.")
        except printers.PrintError as e:
            T.warn(self, f"{e}\n\nCalibration sheet saved as {out}.")
