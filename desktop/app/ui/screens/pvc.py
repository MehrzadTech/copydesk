"""PVC copy for school, staff, club, business and event cards. Official cards are refused."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QSpinBox, QVBoxLayout, QWidget)

from ...devices import printers
from ...modules.bills import counter as C
from ...modules.cnic_copy import detect
from ...modules.pvc_copy import pvc
from .. import theme as T
from ..capture import CaptureBar
from ..dialogs import PrintOptions


class BlockedDialog(QDialog):
    def __init__(self, reasons: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("PVC copy not allowed")
        self.choice = None
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("This looks like an official card", "H1"))
        lay.addWidget(T.label("CNIC, NICOP, licences, passports, police, army and government cards can only be "
                              "copied on paper, never on PVC. This rule cannot be switched off.", wrap=True))
        lay.addWidget(T.label("\n".join("• " + r for r in reasons), "Muted", wrap=True))
        lay.addWidget(T.label("The attempt has been written to the audit log.", "Muted"))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(T.button("Cancel", "", self.reject))
        row.addWidget(T.button("Make a paper copy instead", "primary", self._paper))
        lay.addLayout(row)

    def _paper(self):
        self.choice = "paper"
        self.accept()


class PvcScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.turned = None  # how the front was turned upright
        self.cards = {"front": None, "back": None}
        root = QHBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)
        left = QVBoxLayout()
        left.addWidget(T.page_header("PVC card copy", "For school, staff, club, business and event cards only. "
                                     "Scan at 600 dpi on the flatbed."))
        c1, l1 = T.card(title="Card")
        self.kind = QComboBox()
        for k, v in pvc.ALLOWED_TYPES.items():
            self.kind.addItem(v, k)
        l1.addWidget(self.kind)
        sides = QHBoxLayout()
        self.b_front = T.button("Capturing: FRONT", "primary", lambda: self._side("front"))
        self.b_back = T.button("Back", "", lambda: self._side("back"))
        sides.addWidget(self.b_front)
        sides.addWidget(self.b_back)
        l1.addLayout(sides)
        self.bar = CaptureBar(ctx)
        self.bar.captured.connect(self._captured)
        l1.addWidget(self.bar)
        pics = QHBoxLayout()
        self.pic = {}
        for s in ("front", "back"):
            lab = QLabel(s.title())
            lab.setFixedSize(300, 190)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setStyleSheet(f"background: {T.BG}; border: 1px dashed #AEB8D6; border-radius: 8px;")
            self.pic[s] = lab
            pics.addWidget(lab)
        l1.addLayout(pics)
        left.addWidget(c1)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        root.addWidget(lw, 1)

        c2, l2 = T.card(title="PVC print")
        c2.setFixedWidth(300)
        self.bleed = QCheckBox("1 mm bleed")
        self.copies = QSpinBox()
        self.copies.setRange(1, 200)
        self.copies.setPrefix("Cards: ")
        l2.addWidget(self.bleed)
        l2.addWidget(self.copies)
        l2.addWidget(T.label("Card printer: front prints first. Inkjet tray: print fronts, flip the tray, then "
                             "print backs.", "Muted", wrap=True))
        l2.addWidget(T.button("Check and save PDF", "", self._save))
        l2.addWidget(T.button("Check and print", "primary", self._print))
        self.result = T.label("", "Muted", wrap=True)
        l2.addWidget(self.result)
        l2.addStretch(1)
        root.addWidget(c2)

    def _side(self, s):
        self.bar.side = s
        self.b_front.setText("Capturing: FRONT" if s == "front" else "Front")
        self.b_back.setText("Capturing: BACK" if s == "back" else "Back")

    def _captured(self, img, side, source):
        res = detect.process_card(img, "ID-1", 600, turned=self.turned if side == "back" else None)
        if side == "front":
            self.turned = res.turned
        self.cards[side] = res.image
        self.pic[side].setPixmap(T.bgr_to_pixmap(res.image, 300, 190))
        if side == "front":
            self._side("back")

    def _check(self) -> bool:
        if self.cards["front"] is None:
            T.warn(self, "Scan the front first.")
            return False
        pats = [(r["kind"], r["value"]) for r in self.ctx.catalog.q("SELECT kind, value FROM blocked_pattern")]
        imgs = [i for i in (self.cards["front"], self.cards["back"]) if i is not None]
        chk = pvc.check_official(imgs, pats)
        if chk.blocked:
            self.ctx.db.audit("pvc_block", self.ctx.staff_id, "; ".join(chk.reasons))
            d = BlockedDialog(chk.reasons, self)
            if d.exec() and d.choice == "paper":
                self.go("id_copy")
            return False
        self.result.setText("✔ No official markers found." + ("" if chk.ocr_used else
                            " (Word check is off: Tesseract OCR is not installed.)"))
        return True

    def _pdf(self):
        out = self.ctx.token_folder() / f"pvc-{datetime.now():%H%M%S}.pdf"
        pvc.pvc_pdf(self.cards["front"], self.cards["back"], out, 1.0 if self.bleed.isChecked() else 0.0)
        self.ctx.register(out, "pdf")
        self.ctx.add_line("pvc_card", self.copies.value(), f"PVC card copy ({self.kind.currentText()})", "scanner")
        return out

    def _save(self):
        try:
            if self._check():
                T.info(self, f"Saved to the token folder:\n{self._pdf()}")
        except C.CounterError as e:
            T.warn(self, str(e))

    def _print(self):
        try:
            if not self._check():
                return
            dlg = PrintOptions(self.ctx, self, colour=True, service="pvc_card")
            if not dlg.exec():
                return
            o = dlg.opts
            out = self._pdf()
            printers.print_pdf(out, o["printer"], True, "none", self.copies.value(), pages=[0])
            if self.cards["back"] is not None:
                T.info(self, "Fronts printed. Flip the cards (or the tray) and press OK for the backs.")
                printers.print_pdf(out, o["printer"], True, "none", self.copies.value(), pages=[1])
            self.ctx.db.audit("print", self.ctx.staff_id, f"pvc {self.kind.currentData()} x{self.copies.value()}")
        except (C.CounterError, printers.PrintError) as e:
            T.warn(self, str(e))
