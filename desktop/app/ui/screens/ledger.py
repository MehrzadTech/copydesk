"""Ledger (udhaar register) and Cash close."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHeaderView, QLineEdit, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ... import config
from ...modules.bills import counter as C
from ...modules.bills import reports
from ...storage import backup as B
from .. import theme as T
from ..preview import show_pdf_file
from ..responsive import WrapRow
from ..dialogs import CustomerPicker


def _table(headers, stretch=0):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    for i in range(len(headers)):
        t.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
    t.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    t.verticalHeader().hide()
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    return t


def _set_row(t, values, data=None):
    r = t.rowCount()
    t.insertRow(r)
    for c, v in enumerate(values):
        it = QTableWidgetItem(str(v))
        if data is not None:
            it.setData(Qt.ItemDataRole.UserRole, data)
        if c > 0 and isinstance(v, str) and v.startswith("Rs"):
            it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        t.setItem(r, c, it)


class AmountDialog(QDialog):
    def __init__(self, title, parent=None, with_method=True, allow_negative=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        f = QFormLayout(self)
        self.amount = QDoubleSpinBox()
        self.amount.setRange(-10_000_000 if allow_negative else 0, 10_000_000)
        self.amount.setDecimals(0)
        self.amount.setPrefix("Rs ")
        f.addRow("Amount", self.amount)
        self.method = QComboBox()
        for m in C.METHODS:
            self.method.addItem(C.METHOD_NAMES[m], m)
        if with_method:
            f.addRow("Method", self.method)
        self.note = QLineEdit()
        f.addRow("Note", self.note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)


class LedgerScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx = ctx
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("Ledger (udhaar)", "Regulars, schools and offices who pay later. Operators can "
                                    "add udhaar and payments; only the owner can adjust."), 1, 420)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name or phone")
        self.search.textChanged.connect(self.refresh)
        top.addWidget(self.search, 0, 220)
        root.addLayout(top)
        body = WrapRow(spacing=14, fill=True)
        c1, l1 = T.card(title="Customers")
        self.cust = _table(["Name", "Kind", "Phone", "Balance", "Last entry"])
        self.cust.itemSelectionChanged.connect(self._entries)
        l1.addWidget(self.cust, 1)
        b = WrapRow()
        b.addWidget(T.button("New customer", "", self._new))
        b.addWidget(T.button("WhatsApp reminder", "", self._remind, "Polite Urdu reminder of the amount due"))
        b.addWidget(T.button("Save list…", "ghost", self._export, "Excel, Word or PDF"))
        b.addStretch(1)
        self.total = T.label("", "H2")
        b.addWidget(self.total)
        l1.addLayout(b)
        body.addWidget(c1, 3, 400)
        c2, l2 = T.card(title="Entries")
        self.ent = _table(["Date", "Type", "Details", "Amount", "Balance"], 2)
        l2.addWidget(self.ent, 1)
        a = WrapRow()
        a.addWidget(T.button("Receive payment", "success", self._pay))
        a.addWidget(T.button("Add udhaar", "", self._credit))
        a.addWidget(T.button("Adjust (owner)", "", self._adjust))
        l2.addLayout(a)
        s = WrapRow()
        self.d1, self.d2 = QDateEdit(), QDateEdit()
        for d in (self.d1, self.d2):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd-MM-yyyy")
        self.d1.setDate(QDate.currentDate().addMonths(-1))
        self.d2.setDate(QDate.currentDate())
        s.addWidget(T.label("Statement"))
        s.addWidget(self.d1)
        s.addWidget(self.d2)
        s.addWidget(T.button("Make PDF", "primary", self._statement))
        l2.addLayout(s)
        body.addWidget(c2, 4, 420)
        root.addLayout(body, 1)

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def _cid(self):
        r = self.cust.currentRow()
        return self.cust.item(r, 0).data(Qt.ItemDataRole.UserRole) if r >= 0 else None

    def refresh(self):
        keep = self._cid()
        self.cust.setRowCount(0)
        tot = 0.0
        for r in C.customers_with_balance(self.ctx.db, self.search.text().strip()):
            tot += float(r["balance"])
            _set_row(self.cust, [r["display_name"], r["kind"], r["phone"], C.money(r["balance"]),
                                 (r["last_at"] or "")[:10]], r["id"])
            if r["id"] == keep:
                self.cust.selectRow(self.cust.rowCount() - 1)
        self.total.setText(f"Total udhaar {C.money(tot)}")
        self._entries()

    def _entries(self):
        self.ent.setRowCount(0)
        cid = self._cid()
        if not cid:
            return
        _, rows, _ = C.statement(self.ctx.db, cid)
        for e in reversed(rows):
            det = e["note"] or ""
            if e["type"] == "payment":
                det = f"{C.METHOD_NAMES.get(e['method'], e['method'])} {det}".strip()
            amt = -float(e["amount"]) if e["type"] == "payment" else float(e["amount"])
            _set_row(self.ent, [e["created_at"][:16], e["type"], det, C.money(amt), C.money(e["running"])])

    def _remind(self):
        from ... import whatsapp as WA  # noqa: PLC0415
        from .extra import _ask_number  # noqa: PLC0415
        cid = self._need()
        if not cid:
            return
        db = self.ctx.db
        r = db.one("SELECT name, phone FROM customer WHERE id=?", (cid,))
        bal = C.balance(db, cid)
        if bal <= 0:
            T.info(self, f"{r['name']} owes nothing.")
            return
        num = WA.norm_number(r["phone"] or "") or _ask_number(self, f"WhatsApp number for {r['name']}")
        if not num:
            return
        shop = db.shop()["name"] if db.shop() else "CopyDesk"
        WA.open_chat(num, WA.udhaar_text(shop, r["name"], bal))
        db.audit("whatsapp", self.ctx.staff_id, f"udhaar reminder customer {cid}")

    def _export(self):
        from ... import export as X  # noqa: PLC0415
        rows = [[self.cust.item(i, c).text() if self.cust.item(i, c) else "" for c in range(self.cust.columnCount())]
                for i in range(self.cust.rowCount())]
        X.ask_and_save_table(self, "Udhaar ledger", ["Name", "Kind", "Phone", "Balance", "Last entry"], rows,
                             f"{self.ctx.db.shop()['name']} · {date.today():%d-%m-%Y}", "Udhaar ledger")

    def _new(self):
        d = CustomerPicker(self.ctx, self, "New customer")
        d.exec()
        self.refresh()

    def _need(self):
        cid = self._cid()
        if not cid:
            T.warn(self, "Pick a customer first.")
        return cid

    def _pay(self):
        cid = self._need()
        if cid:
            d = AmountDialog("Receive payment", self)
            d.amount.setValue(max(0.0, C.balance(self.ctx.db, cid)))
            if d.exec():
                try:
                    C.ledger_payment(self.ctx.db, cid, d.amount.value(), d.method.currentData(), self.ctx.staff_id,
                                     d.note.text())
                except C.CounterError as e:
                    T.warn(self, str(e))
                self.refresh()

    def _credit(self):
        cid = self._need()
        if cid:
            d = AmountDialog("Add udhaar", self, with_method=False)
            if d.exec():
                try:
                    C.ledger_credit(self.ctx.db, cid, d.amount.value(), self.ctx.staff_id, d.note.text())
                except C.CounterError as e:
                    T.warn(self, str(e))
                self.refresh()

    def _adjust(self):
        cid = self._need()
        if not cid:
            return
        owner = self.ctx.owner_ok(self, "Adjusting a balance changes past records.")
        if owner is None:
            return
        d = AmountDialog("Adjust balance (+ raises, − lowers)", self, with_method=False, allow_negative=True)
        if d.exec():
            try:
                C.ledger_adjustment(self.ctx.db, cid, d.amount.value(), owner, d.note.text())
            except C.CounterError as e:
                T.warn(self, str(e))
            self.refresh()

    def _statement(self):
        cid = self._need()
        if not cid:
            return
        folder = config.data_dir() / "statements"
        folder.mkdir(exist_ok=True)
        name = self.cust.item(self.cust.currentRow(), 0).text()
        out = folder / f"statement-{''.join(ch for ch in name if ch.isalnum())[:20]}-{date.today()}.pdf"
        reports.statement_pdf(self.ctx.db, cid, out, self.d1.date().toString("yyyy-MM-dd"),
                              self.d2.date().toString("yyyy-MM-dd"))
        self.ctx.db.audit("export", self.ctx.staff_id, f"statement {name}")
        show_pdf_file(self, out, "Statement")


class CashCloseScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx = ctx
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)
        left = QVBoxLayout()
        left.addWidget(T.page_header("Cash close", "Count the drawer at day end. Closing needs the owner PIN and "
                                     "starts a backup."))
        c1, l1 = T.card(title="Today")
        self.t = _table(["", "Amount"])
        self.t.setMinimumHeight(360)
        l1.addWidget(self.t)
        row = WrapRow()
        row.addWidget(T.button("Cash paid out…", "", self._cash_out))
        row.addWidget(T.button("Set opening cash (owner)…", "ghost", self._opening))
        row.addStretch(1)
        row.addWidget(T.button("Page count check…", "", self._page_count, "Pages printed against pages billed"))
        row.addWidget(T.button("Day report on WhatsApp", "", self._wa_report, "Today's totals to the owner's phone"))
        row.addWidget(T.button("Save…", "ghost", self._export, "Excel, Word or PDF"))
        l1.addLayout(row)
        left.addWidget(c1)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        root.addWidget(lw, 1)
        c2, l2 = T.card(title="Close the day")
        self.expected = T.label("", "Big")
        l2.addWidget(T.label("Expected in drawer", "Muted"))
        l2.addWidget(self.expected)
        self.counted = QDoubleSpinBox()
        self.counted.setRange(0, 100_000_000)
        self.counted.setDecimals(0)
        self.counted.setPrefix("Rs ")
        self.counted.setStyleSheet("font-size: 22px;")
        self.counted.valueChanged.connect(self._diff)
        l2.addWidget(T.label("Counted cash"))
        l2.addWidget(self.counted)
        self.diff = T.label("", "H2")
        l2.addWidget(self.diff)
        self.close_btn = T.button("Close day", "primary", self._close)
        l2.addWidget(self.close_btn)
        self.closed_note = T.label("", "Muted", wrap=True)
        l2.addWidget(self.closed_note)
        l2.addWidget(T.label("Past closes", "H2"))
        self.hist = _table(["Day", "Expected", "Counted"])
        l2.addWidget(self.hist, 1)
        root.addWidget(c2, 0, 330)

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def refresh(self):
        s = C.day_summary(self.ctx.db)
        self.s = s
        self.t.setRowCount(0)
        rows = [("Tokens", f"{s.jobs} ({s.delivered} delivered)"), ("Work billed", C.money(s.billed)),
                ("Opening cash", C.money(s.opening)), ("Cash received", C.money(s.cash_in)),
                ("Cash paid out", C.money(s.cash_out)), ("Digital payments", C.money(s.digital_in))]
        rows += [(f"    {C.METHOD_NAMES.get(m, m)}", C.money(v)) for m, v in sorted(s.digital_by_method.items())]
        rows += [("New udhaar given", C.money(s.new_udhaar)), ("Udhaar received", C.money(s.udhaar_received))]
        from ...modules import print_check as PC  # noqa: PLC0415
        chk = PC.for_day(self.ctx.db)
        if chk:
            rows += [("Pages printed", str(chk.printed)), ("Pages billed", str(chk.billed)), ("Printed without a bill", str(chk.missed))]
        for r in rows:
            _set_row(self.t, list(r))
        self.expected.setText(C.money(s.expected))
        self.close_btn.setEnabled(not s.closed)
        self.closed_note.setText(f"Today is closed. Counted {C.money(s.counted)}." if s.closed else "")
        if not s.closed and self.counted.value() == 0:
            self.counted.setValue(s.expected)
        self._diff()
        self.hist.setRowCount(0)
        if self.ctx.is_owner:
            for r in self.ctx.db.q("SELECT * FROM cash_day WHERE closed_at IS NOT NULL ORDER BY day DESC LIMIT 30"):
                _set_row(self.hist, [r["day"], C.money(r["expected"]), C.money(r["counted"])])
        else:
            _set_row(self.hist, ["Owner only", "", ""])

    def _page_count(self):
        from .shop_tools import PageCountDialog  # noqa: PLC0415
        PageCountDialog(self.ctx, self).exec()

    def _report_text(self):
        from ... import whatsapp as WA  # noqa: PLC0415
        from ...modules import print_check as PC  # noqa: PLC0415
        from ...modules import stock as ST  # noqa: PLC0415
        db = self.ctx.db
        day = date.today().isoformat()
        return WA.day_report_text(db.shop()["name"], date.today().strftime("%d-%m-%Y"), self.s, ST.pages_on(db, day), ST.low(db),
                                  PC.for_day(db, day))

    def _wa_report(self):
        from ... import whatsapp as WA  # noqa: PLC0415
        from .extra import _ask_number  # noqa: PLC0415
        db = self.ctx.db
        num = WA.norm_number(db.get("owner_whatsapp") or "")
        if not num:
            num = _ask_number(self, "Owner's WhatsApp number (saved for next time)")
            if not num:
                return
            db.set("owner_whatsapp", num)
        WA.open_chat(num, self._report_text())

    def _export(self):
        from ... import export as X  # noqa: PLC0415
        rows = [[self.t.item(i, 0).text().strip(), self.t.item(i, 1).text()] for i in range(self.t.rowCount())]
        X.ask_and_save_table(self, "Day report", ["", "Amount"], rows, f"{self.ctx.db.shop()['name']} · {date.today():%d-%m-%Y}",
                             f"Day report {date.today():%Y-%m-%d}")

    def _diff(self):
        d = self.counted.value() - self.s.expected
        col = T.OK if abs(d) < 1 else T.BAD
        self.diff.setText("Matches" if abs(d) < 1 else (f"Short by {C.money(-d)}" if d < 0 else f"Extra {C.money(d)}"))
        self.diff.setStyleSheet(f"color: {col};")

    def _cash_out(self):
        d = AmountDialog("Cash paid out (expense)", self, with_method=False)
        if d.exec():
            try:
                C.add_cash_out(self.ctx.db, d.amount.value(), d.note.text(), self.ctx.staff_id)
            except C.CounterError as e:
                T.warn(self, str(e))
            self.refresh()

    def _opening(self):
        owner = self.ctx.owner_ok(self, "Opening cash is used when there is no earlier close.")
        if owner is None:
            return
        d = AmountDialog("Opening cash", self, with_method=False)
        d.amount.setValue(float(self.ctx.db.get("opening_cash", 0) or 0))
        if d.exec():
            self.ctx.db.set("opening_cash", d.amount.value())
            self.ctx.db.audit("settings_change", owner, f"opening cash {d.amount.value()}")
            self.refresh()

    def _close(self):
        owner = self.ctx.owner_ok(self, "Closing the day needs the owner.")
        if owner is None:
            return
        try:
            s = C.close_day(self.ctx.db, self.counted.value(), owner)
        except C.CounterError as e:
            T.warn(self, str(e))
            return
        folder = config.data_dir() / "cash-close"
        folder.mkdir(exist_ok=True)
        name = self.ctx.db.one("SELECT name FROM staff WHERE id=?", (owner,))["name"]
        out = reports.cash_close_pdf(self.ctx.db, s, folder / f"cash-close-{s.day}.pdf", name)
        msg = f"Day closed. Summary: {out}"
        try:
            dest = self.ctx.db.get("backup_dir") or str(config.backups_dir())
            from pathlib import Path  # noqa: PLC0415
            b = B.make_backup(self.ctx.db.path and Path(self.ctx.db.path), Path(dest), B.load_or_create_key())
            self.ctx.db.audit("backup", owner, b.name)
            msg += f"\nBackup saved: {b}"
        except Exception as e:  # noqa: BLE001
            msg += f"\nBackup failed: {e}. Check the backup drive in Settings."
        T.info(self, msg)
        show_pdf_file(self, out, "Cash close")
        self.refresh()
