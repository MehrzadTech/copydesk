"""Small dialogs used across screens: PIN pad, owner PIN, payment, customer picker, print."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QRadioButton, QSpinBox, QVBoxLayout, QWidget)

from ..i18n import tr
from ..modules.bills import counter as C
from . import theme as T


class PinPad(QWidget):
    submitted = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # digits stay 1 2 3 in Urdu and Sindhi too
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.setMaxLength(6)
        self.edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.edit.setStyleSheet("font-size: 24px; letter-spacing: 8px; padding: 10px;")
        self.edit.returnPressed.connect(lambda: self.submitted.emit(self.edit.text()))
        lay.addWidget(self.edit)
        grid = QGridLayout()
        keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "OK"]
        for i, k in enumerate(keys):
            b = QPushButton(k)
            b.setMinimumSize(80, 58)
            b.setStyleSheet("font-size: 22px; font-weight: 600;")
            if k == "OK":
                b.setProperty("kind", "primary")
                b.clicked.connect(lambda: self.submitted.emit(self.edit.text()))
            elif k == "⌫":
                b.clicked.connect(lambda: self.edit.setText(self.edit.text()[:-1]))
            else:
                b.clicked.connect(lambda _=False, k=k: self.edit.setText(self.edit.text() + k))
            grid.addWidget(b, i // 3, i % 3)
        lay.addLayout(grid)

    def clear(self):
        self.edit.clear()
        self.edit.setFocus()


class OwnerPinDialog(QDialog):
    def __init__(self, ctx, reason: str, parent=None):
        super().__init__(parent)
        self.ctx, self.owner = ctx, None
        self.setWindowTitle("Owner PIN")
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Owner PIN needed", "H2"))
        lay.addWidget(T.label(reason, "Muted", wrap=True))
        self.err = T.label("", wrap=True)
        self.err.setStyleSheet(f"color: {T.BAD};")
        self.pad = PinPad()
        self.pad.submitted.connect(self._check)
        lay.addWidget(self.pad)
        lay.addWidget(self.err)
        self.tries = 0

    def _check(self, pin: str):
        r = self.ctx.db.verify_owner_pin(pin)
        if r:
            self.owner = r
            self.ctx.db.audit("owner_pin", r["id"], "approved")
            self.accept()
        else:
            self.tries += 1
            self.err.setText("That PIN is not right." + (" Ask the owner." if self.tries >= 3 else ""))
            self.pad.clear()
            if self.tries >= 5:
                self.ctx.db.audit("owner_pin", self.ctx.staff_id, "5 wrong PINs")
                self.reject()


class CustomerPicker(QDialog):
    """Search regulars, schools and offices, or add a new one. No CNIC field, by design."""

    def __init__(self, ctx, parent=None, title="Choose customer"):
        super().__init__(parent)
        self.ctx, self.customer_id = ctx, None
        self.setWindowTitle(title)
        self.resize(460, 480)
        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name or phone")
        self.search.textChanged.connect(self._load)
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self._pick())
        lay.addWidget(self.list, 1)
        box, bl = T.card(title="New customer")
        f = QFormLayout()
        self.name = QLineEdit()
        self.phone = QLineEdit()
        self.kind = QComboBox()
        self.kind.addItems(["regular", "school", "office"])
        self.limit = QDoubleSpinBox()
        self.limit.setRange(0, 10_000_000)
        self.limit.setPrefix("Rs ")
        self.limit.setSpecialValueText("No limit")
        f.addRow("Name", self.name)
        f.addRow("Phone (optional)", self.phone)
        f.addRow("Kind", self.kind)
        f.addRow("Credit limit", self.limit)
        bl.addLayout(f)
        bl.addWidget(T.button("Add and choose", "primary", self._add))
        lay.addWidget(box)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        ok = bb.addButton("Choose", QDialogButtonBox.ButtonRole.AcceptRole)
        ok.clicked.connect(self._pick)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._load()

    def _load(self):
        self.list.clear()
        for r in C.customers_with_balance(self.ctx.db, self.search.text().strip()):
            it = QListWidgetItem(f"{r['display_name']}  ·  {r['kind']}  ·  balance {C.money(r['balance'])}")
            it.setData(Qt.ItemDataRole.UserRole, r["id"])
            self.list.addItem(it)

    def _pick(self):
        it = self.list.currentItem()
        if it:
            self.customer_id = it.data(Qt.ItemDataRole.UserRole)
            self.accept()

    def _add(self):
        try:
            self.customer_id = C.add_customer(self.ctx.db, self.name.text(), self.phone.text(),
                                              self.kind.currentText(), self.limit.value())
            self.accept()
        except C.CounterError as e:
            T.warn(self, str(e))


class PaymentDialog(QDialog):
    def __init__(self, ctx, job_id: int, parent=None):
        super().__init__(parent)
        self.ctx, self.job_id = ctx, job_id
        self.setWindowTitle("Take payment")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        due = C.due(ctx.db, job_id)
        j = C.job(ctx.db, job_id)
        lay.addWidget(T.label(f"Token {j['token_no']}", "H2"))
        lay.addWidget(T.label(f"Due now: {C.money(due)}", "Big"))
        self.amount = QDoubleSpinBox()
        self.amount.setRange(0, 10_000_000)
        self.amount.setDecimals(0)
        self.amount.setPrefix("Rs ")
        self.amount.setValue(due)
        self.amount.setStyleSheet("font-size: 22px;")
        lay.addWidget(T.label("Amount received"))
        lay.addWidget(self.amount)
        row = QHBoxLayout()
        self.group = QButtonGroup(self)
        for i, m in enumerate(C.METHODS):
            rb = QRadioButton(C.METHOD_NAMES[m])
            rb.setProperty("method", m)
            if i == 0:
                rb.setChecked(True)
            self.group.addButton(rb)
            row.addWidget(rb)
        lay.addLayout(row)
        self.change = T.label("", "Muted")
        lay.addWidget(self.change)
        self.amount.valueChanged.connect(self._upd)
        self.group.buttonClicked.connect(lambda _: self._upd())
        bb = QHBoxLayout()
        bb.addWidget(T.button("Put rest on udhaar…", "", self._udhaar))
        bb.addStretch(1)
        bb.addWidget(T.button("Cancel", "", self.reject))
        bb.addWidget(T.button("Record payment", "success", self._pay))
        lay.addLayout(bb)
        self._upd()

    def method(self) -> str:
        return self.group.checkedButton().property("method")

    def _upd(self):
        due = C.due(self.ctx.db, self.job_id)
        v = self.amount.value()
        if self.method() == "cash" and v > due:
            self.change.setText(f"Give back {C.money(v - due)}")
        elif v < due:
            self.change.setText(f"{C.money(due - v)} will still be due")
        else:
            self.change.setText("")

    def _pay(self):
        try:
            ch = C.take_payment(self.ctx.db, self.job_id, self.amount.value(), self.method(), self.ctx.staff_id)
            if ch:
                T.info(self, f"Give back {C.money(ch)}.")
            self.accept()
        except C.CounterError as e:
            T.warn(self, str(e))

    def _udhaar(self):
        if not self.ctx.has("ledger"):
            T.warn(self, "Udhaar needs the Counter plan.")
            return
        pick = CustomerPicker(self.ctx, self, "Udhaar to which customer?")
        if pick.exec() and pick.customer_id:
            try:
                amt = C.move_to_udhaar(self.ctx.db, self.job_id, pick.customer_id, self.ctx.staff_id)
                T.info(self, f"{C.money(amt)} added to the customer's udhaar.")
                self.accept()
            except C.CounterError as e:
                T.warn(self, str(e))


class PrintOptions(QDialog):
    """Printer, copies, colour, duplex. Values in .result_opts after accept."""

    def __init__(self, ctx, parent=None, duplex: bool = False, colour: bool = True, title: str = "Print",
                 service: str = "bw_print", ask_copies: bool = True):
        super().__init__(parent)
        from ..devices import printers  # noqa: PLC0415
        from ..modules import rates as R  # noqa: PLC0415
        self.ctx = ctx
        self.R = R
        self.service = service
        self.setWindowTitle(title)
        lay = QFormLayout(self)
        self.printer = QComboBox()
        names = printers.printer_names()
        self.printer.addItems(names or ["(no printer found)"])
        default = R.printer_for(ctx.db, colour) or (printers.default_printer() if names else "")
        if default in names:
            self.printer.setCurrentText(default)
        self.names = names
        self.can_duplex = printers.can_duplex
        self.copies = QSpinBox()
        self.copies.setRange(1, 99)
        self.colour = QCheckBox("Colour")
        self.colour.setChecked(colour)
        self.paper = QComboBox()
        self._papers()
        self.colour.toggled.connect(self._colour_changed)
        self.duplex = QComboBox()
        for k, v in (("auto_long", "Automatic, long edge"), ("auto_short", "Automatic, short edge"),
                     ("manual_flip", "Turn the paper by hand"), ("none", "Single-sided")):
            self.duplex.addItem(tr(v), k)
        self.duplex_note = T.label("", "Muted", wrap=True)
        self.two_sided = duplex
        lay.addRow("Printer", self.printer)
        if ask_copies:  # otherwise the screen has its own number of copies
            lay.addRow("Copies", self.copies)
        lay.addRow("", self.colour)
        lay.addRow("Paper", self.paper)
        if duplex:
            lay.addRow("Double-sided", self.duplex)
            lay.addRow("", self.duplex_note)
            self.printer.currentTextChanged.connect(self._printer_changed)
            self._printer_changed()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Print")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)
        self.has_printer = bool(names)

    def _printer_changed(self, *_):
        """The printer's saved way of doing two sides; by hand when it can't turn the paper itself."""
        name = self.printer.currentText() if self.names else ""
        mode = self.ctx.db.printer_profile(name)["duplex_mode"]
        by_hand = bool(name) and mode != "manual_flip" and not self.can_duplex(name)
        self.duplex.setCurrentIndex(self.duplex.findData("manual_flip" if by_hand else mode))
        self.duplex_note.setText(tr("This printer can't turn the paper by itself. Fronts print first, then you put the "
                                    "paper back for the other side.") if by_hand else "")

    def _base(self) -> str:
        if self.service in ("bw_print", "colour_print"):
            return "colour_print" if self.colour.isChecked() else "bw_print"
        return self.service

    def _papers(self):
        keep = self.paper.currentData()
        self.paper.clear()
        base = self._base()
        for p in self.R.papers_for(self.ctx.db, base):
            code = self.R.code_for(self.ctx.db, base, p["code"])
            try:
                from ..modules.bills import counter as C  # noqa: PLC0415
                price = f"  ·  {C.money(C.unit_price(self.ctx.db, code, 1))}"
            except Exception:  # noqa: BLE001
                price = ""
            self.paper.addItem(p["name"] + price, p["code"])
        i = self.paper.findData(keep)
        self.paper.setCurrentIndex(max(0, i))

    def _colour_changed(self, on: bool):
        want = self.R.printer_for(self.ctx.db, on)
        if want in self.names:
            self.printer.setCurrentText(want)
        self._papers()

    @property
    def opts(self) -> dict:
        name = self.printer.currentText() if self.has_printer else None
        prof = self.ctx.db.printer_profile(name or "")
        mode = self.duplex.currentData() if self.two_sided else prof["duplex_mode"]
        return {"printer": name, "copies": self.copies.value(), "colour": self.colour.isChecked(),
                "duplex": mode, "offset_x": prof["offset_x_mm"], "offset_y": prof["offset_y_mm"],
                "paper": self.paper.currentData() or ""}


def print_two_sided(parent, pdf, printer, colour: bool, mode: str, copies: int = 1,
                    pages: list[int] | None = None, count: int | None = None) -> bool:
    """Print a PDF whose pages go front, back, front, back. Without automatic duplex, each sheet's first
    side is printed, the operator turns the paper, and the second side follows. False if stopped halfway.
    count: pages of the whole job that need a bill (default all)."""
    from ..devices import printers  # noqa: PLC0415
    if mode not in ("manual_flip", "manual_short"):
        printers.print_pdf(pdf, printer, colour, mode, copies, pages=pages, count=count)
        return True
    if pages is None:
        from pypdf import PdfReader  # noqa: PLC0415
        pages = list(range(len(PdfReader(str(pdf)).pages)))
    for i in range(0, len(pages), 2):
        printers.print_pdf(pdf, printer, colour, "none", copies, pages=[pages[i]], count=None if count is None else count if i == 0 else 0)
        if i + 1 < len(pages):
            edge = "SHORT" if mode == "manual_short" else "LONG"
            if not T.ask(parent, f"The first side is printing. When it has finished, turn the paper over along its {edge} "
                                 "edge and put it back in the tray.\n\nPrint the second side now?"):
                return False
            printers.print_pdf(pdf, printer, colour, "none", copies, pages=[pages[i + 1]], count=None if count is None else 0)
    return True


def text_prompt(parent, title: str, label: str, value: str = "") -> str | None:
    d = QDialog(parent)
    d.setWindowTitle(title)
    lay = QVBoxLayout(d)
    lay.addWidget(QLabel(label))
    e = QLineEdit(value)
    lay.addWidget(e)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    bb.accepted.connect(d.accept)
    bb.rejected.connect(d.reject)
    lay.addWidget(bb)
    return e.text() if d.exec() else None


class FeedbackDialog(QDialog):
    """A note (and, if the user ticks it, a picture of the CopyDesk window) to Mehrzad Technologies."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QFormLayout, QLineEdit, QPlainTextEdit  # noqa: PLC0415
        self.ctx, self.win = ctx, parent
        self.setWindowTitle("Send feedback to Mehrzad Technologies")
        self.setMinimumWidth(480)
        f = QFormLayout(self)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("What went wrong, or what should CopyDesk do better?")
        f.addRow("Your note", self.text)
        self.contact = QLineEdit()
        self.contact.setPlaceholderText("WhatsApp number, if you want a reply")
        f.addRow("Contact", self.contact)
        self.shot = QCheckBox("Add a picture of the CopyDesk window")
        f.addRow(self.shot)
        f.addRow(T.label("Check first that no customer's ID card or document is on the screen.", "Muted", wrap=True))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        send = bb.addButton("Send", QDialogButtonBox.ButtonRole.AcceptRole)
        send.clicked.connect(self._send)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        f.addRow(T.label("Or WhatsApp 0333 6366291 · copydesk@mehrzad.pk", "Muted"))

    def _send(self):
        from PySide6.QtCore import QBuffer, QIODevice  # noqa: PLC0415

        from .. import support  # noqa: PLC0415
        msg = self.text.toPlainText().strip()
        if not msg:
            T.warn(self, "Type a few words first.")
            return
        jpeg = None
        if self.shot.isChecked() and self.win is not None:
            pm = self.win.grab()
            if pm.width() > 1600:
                pm = pm.scaledToWidth(1600)
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            pm.save(buf, "JPG", 70)
            jpeg = bytes(buf.data())
        try:
            out = support.send_feedback(msg, self.contact.text(), jpeg, self.ctx.db.get("cloud_device_key"))
        except OSError:
            T.warn(self, "No internet just now. Your note wasn't sent; try again later, or WhatsApp 0333 6366291.")
            return
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"The note wasn't sent: {e}")
            return
        T.info(self, out)
        self.accept()
