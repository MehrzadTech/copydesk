"""Small dialogs used across screens: PIN pad, owner PIN, payment, customer picker, print."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QRadioButton, QSpinBox, QVBoxLayout, QWidget)

from ..modules.bills import counter as C
from . import theme as T


class PinPad(QWidget):
    submitted = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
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
            b.setMinimumSize(72, 52)
            b.setStyleSheet("font-size: 18px; font-weight: 600;")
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
        self.amount.setStyleSheet("font-size: 18px;")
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

    def __init__(self, ctx, parent=None, duplex: bool = False, colour: bool = True, title: str = "Print"):
        super().__init__(parent)
        from ..devices import printers  # noqa: PLC0415
        self.ctx = ctx
        self.setWindowTitle(title)
        lay = QFormLayout(self)
        self.printer = QComboBox()
        names = printers.printer_names()
        self.printer.addItems(names or ["(no printer found)"])
        default = ctx.db.get("default_printer") or (printers.default_printer() if names else "")
        if default in names:
            self.printer.setCurrentText(default)
        self.copies = QSpinBox()
        self.copies.setRange(1, 99)
        self.colour = QCheckBox("Colour")
        self.colour.setChecked(colour)
        self.duplex = QComboBox()
        self.duplex.addItems(["Use printer profile", "Single-sided"])
        self.duplex.setEnabled(duplex)
        lay.addRow("Printer", self.printer)
        lay.addRow("Copies", self.copies)
        lay.addRow("", self.colour)
        if duplex:
            lay.addRow("Double-sided", self.duplex)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Print")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addRow(bb)
        self.has_printer = bool(names)

    @property
    def opts(self) -> dict:
        name = self.printer.currentText() if self.has_printer else None
        prof = self.ctx.db.printer_profile(name or "")
        mode = prof["duplex_mode"] if self.duplex.currentIndex() == 0 else "none"
        return {"printer": name, "copies": self.copies.value(), "colour": self.colour.isChecked(),
                "duplex": mode, "offset_x": prof["offset_x_mm"], "offset_y": prof["offset_y_mm"]}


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
