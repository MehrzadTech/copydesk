"""Customers and orders (schools, offices, regulars; bulk orders; reprint in one tap), the page count
check, the optional photocopy-machine buttons and the optional expenses and profit page."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout,
                               QHBoxLayout, QLineEdit, QSpinBox, QVBoxLayout, QWidget)

from ...modules.bills import counter as C
from ...storage import archive
from .. import theme as T
from ...i18n import tr
from ..preview import DocPreview
from ..responsive import AutoGrid, WrapRow, shrinkable
from .extra import _row, _rows_of, _table

KINDS = [("", "All customers"), ("regular", "Regular customers"), ("school", "Schools and colleges"), ("office", "Offices and courts")]
K_COPIER = "copier_buttons"
K_EXPENSES = "expenses_on"
EXPENSE_CATS = ["Rent", "Electricity", "Paper", "Toner / ink", "Salaries", "Repairs", "Internet / phone", "Other"]


def _open(path: Path):
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", str(path)])


class CustomersScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("Customers and orders", "Regulars, schools, colleges and offices. Every job a customer "
                                    "had, its files and bills; print a job again in one tap."), 1, 420)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name or phone")
        self.search.textChanged.connect(self.refresh)
        self.kind = QComboBox()
        for k, v in KINDS:
            self.kind.addItem(v, k)
        self.kind.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.search, 0, 190)
        top.addWidget(self.kind)
        top.addWidget(T.button("New customer", "", self._new))
        top.addWidget(T.button("New bulk order", "primary", self._bulk, "School or office order with pickup date and advance"))
        root.addLayout(top)
        body = WrapRow(spacing=14, fill=True)
        c1, l1 = T.card(title="Customers")
        self.cust = _table(["Name", "Kind", "Phone", "Jobs", "Balance"])
        self.cust.itemSelectionChanged.connect(self._jobs)
        l1.addWidget(self.cust, 1)
        body.addWidget(c1, 3, 320)
        c2, l2 = T.card(title="Jobs")
        self.jobs = _table(["Date", "Token", "Work", "Total", "Paid", "Pickup", "Files"], 2)
        self.jobs.itemSelectionChanged.connect(self._files)
        l2.addWidget(self.jobs, 1)
        r2 = WrapRow()
        r2.addWidget(T.button("Repeat this job", "", self._repeat, "New token for the same work and customer"))
        r2.addWidget(T.button("Open token", "ghost", self._open_token))
        r2.addWidget(T.button("Save list…", "ghost", self._export, "Excel, Word or PDF"))
        r2.addStretch(1)
        l2.addLayout(r2)
        body.addWidget(c2, 4, 400)
        c3, l3 = T.card(title="Files of the job")
        self.files = _table(["File", "Kept until"], 0)
        self.files.itemSelectionChanged.connect(self._show)
        l3.addWidget(shrinkable(self.files, 90), 1)
        self.preview = DocPreview("Pick a job to see its files here", 260)
        l3.addWidget(self.preview, 3)
        r3 = QGridLayout()
        for i, (text, slot) in enumerate((("Print again", self._reprint), ("Open", self._open_file), ("Open folder", self._open_folder),
                                         ("Keep / stop keeping", self._keep), ("Delete files", self._delete))):
            b = T.button(text, "primary" if i == 0 else "", slot)
            b.setMinimumHeight(42)
            r3.addWidget(b, i // 2, i % 2)
        l3.addLayout(r3)
        body.addWidget(c3, 3, 280)
        root.addLayout(body, 1)

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def _sel(self, t):
        r = t.currentRow()
        it = t.item(r, 0) if r >= 0 else None
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def refresh(self):
        db = self.ctx.db
        keep = self._sel(self.cust)
        self.cust.setRowCount(0)
        q = f"%{self.search.text().strip()}%"
        k = self.kind.currentData()
        for r in db.q("SELECT c.*, (SELECT COUNT(*) FROM job j WHERE j.customer_id=c.id AND j.status<>'cancelled') AS jobs, "
                      "COALESCE((SELECT SUM(CASE type WHEN 'payment' THEN -amount ELSE amount END) FROM ledger_entry l WHERE l.customer_id=c.id),0) AS bal "
                      "FROM customer c WHERE (c.display_name LIKE ? OR c.phone LIKE ?) AND (?='' OR c.kind=?) ORDER BY c.display_name", (q, q, k, k)):
            kind = {"school": "School / college", "office": "Office / court"}.get(r["kind"], r["kind"].title())
            _row(self.cust, [r["display_name"], kind, r["phone"], str(r["jobs"]), C.money(r["bal"])], r["id"])
        if keep:
            for i in range(self.cust.rowCount()):
                if self.cust.item(i, 0).data(Qt.ItemDataRole.UserRole) == keep:
                    self.cust.selectRow(i)

    def _jobs(self):
        db = self.ctx.db
        cid = self._sel(self.cust)
        self.jobs.setRowCount(0)
        self.files.setRowCount(0)
        if not cid:
            return
        for j in db.q("SELECT * FROM job WHERE customer_id=? AND status<>'cancelled' ORDER BY day DESC, token_no DESC LIMIT 300", (cid,)):
            work = ", ".join(f"{it['label']} ×{it['qty']:g}" for it in C.items(db, j["id"]))[:80]
            n = len(archive.files(db, j["id"]))
            _row(self.jobs, [j["day"], str(j["token_no"]), work, C.money(j["total"]), C.money(j["paid"]),
                             j["pickup_date"] if "pickup_date" in j.keys() else "", f"{n}{' kept' if j['keep'] else ''}"], j["id"])

    def _files(self):
        jid = self._sel(self.jobs)
        self.files.setRowCount(0)
        if not jid:
            return
        for f in archive.files(self.ctx.db, jid):
            _row(self.files, [Path(f["path"]).name, "kept" if not f["delete_after"] else f["delete_after"][:16]], f["path"])
        if self.files.rowCount():
            self.files.selectRow(0)

    def _show(self):
        p = self._sel(self.files)
        if p:
            self.preview.show_file(p)
        else:
            self.preview.clear("This job has no files." if self._sel(self.jobs) else None)

    def _file(self) -> Path | None:
        p = self._sel(self.files)
        if not p:
            T.warn(self, "Pick a file first.")
            return None
        return Path(p)

    def _reprint(self):
        p = self._file()
        if not p:
            return
        from ...devices import printers  # noqa: PLC0415
        from ..dialogs import PrintOptions  # noqa: PLC0415
        dlg = PrintOptions(self.ctx, self, colour=False)
        if not dlg.exec():
            return
        o = dlg.opts
        try:
            n = printers.print_any(p, o["printer"], o["colour"], o["copies"])
        except printers.PrintError as e:
            T.warn(self, str(e))
            return
        from ...modules import rates as R  # noqa: PLC0415
        jid = self._sel(self.jobs)
        cid = self._sel(self.cust)
        self.ctx.add_line(R.code_for(self.ctx.db, "colour_print" if o["colour"] else "bw_print", o.get("paper", "")),
                          max(1, int(n or 1)) * o["copies"], f"Reprint: {p.name[:40]}", "reprint")
        if cid and self.ctx.job_id:
            C.set_customer(self.ctx.db, self.ctx.job_id, cid)
        self.ctx.db.audit("print", self.ctx.staff_id, f"reprint from job {jid}")
        T.info(self, "Printed and added to the open token.")

    def _open_file(self):
        p = self._file()
        if p:
            _open(p)

    def _open_folder(self):
        p = self._file()
        if p:
            _open(p.parent)

    def _keep(self):
        jid = self._sel(self.jobs)
        if not jid:
            T.warn(self, "Pick a job first.")
            return
        on = not bool(self.ctx.db.val("SELECT keep FROM job WHERE id=?", (jid,), 0))
        archive.keep(self.ctx.db, jid, on)
        T.info(self, "Kept for the customer. ID card copies are still deleted on time." if on else "Back to the shop's normal rule.")
        self._jobs()

    def _delete(self):
        jid = self._sel(self.jobs)
        if jid and T.ask(self, "Delete this job's files from the PC now?"):
            n = archive.delete_now(self.ctx.db, jid, self.ctx.staff_id)
            T.info(self, f"{n} file(s) deleted.")
            self._jobs()

    def _repeat(self):
        jid = self._sel(self.jobs)
        if not jid:
            T.warn(self, "Pick a job first.")
            return
        db = self.ctx.db
        old = C.job(db, jid)
        new = C.new_job(db, self.ctx.staff_id, customer_id=old["customer_id"])
        for it in C.items(db, jid):
            C.add_item(db, new, it["service_code"], it["qty"], it["label"], source="repeat")
        self.ctx.set_job(new) if hasattr(self.ctx, "set_job") else None
        self.ctx.jobs_updated.emit()
        T.info(self, f"New token {C.job(db, new)['token_no']} with the same work. Print the files with Print again.")

    def _open_token(self):
        jid = self._sel(self.jobs)
        if jid and hasattr(self.ctx, "set_job"):
            self.ctx.set_job(jid)
            self.go("counter")

    def _export(self):
        from ... import export as X  # noqa: PLC0415
        name = self.cust.item(self.cust.currentRow(), 0).text() if self.cust.currentRow() >= 0 else "Customer"
        X.ask_and_save_table(self, f"Jobs of {name}", ["Date", "Token", "Work", "Total", "Paid", "Pickup", "Files"], _rows_of(self.jobs),
                             self.ctx.db.shop()["name"], f"Jobs {name}")

    def _new(self):
        from ..dialogs import CustomerPicker  # noqa: PLC0415
        CustomerPicker(self.ctx, self, "New customer").exec()
        self.refresh()

    def _bulk(self):
        cid = self._sel(self.cust)
        if not cid:
            T.warn(self, "Pick the school, office or customer first (or add them with New customer).")
            return
        d = BulkOrderDialog(self.ctx, cid, self)
        if d.exec():
            self.refresh()
            self._jobs()


class BulkOrderDialog(QDialog):
    """A big order: several lines, a pickup date, a note and an advance."""

    def __init__(self, ctx, customer_id: int, parent=None):
        super().__init__(parent)
        self.ctx, self.cid = ctx, customer_id
        db = ctx.db
        c = db.one("SELECT * FROM customer WHERE id=?", (customer_id,))
        self.setWindowTitle(f"Bulk order · {c['display_name']}")
        self.setMinimumWidth(560)
        f = QFormLayout(self)
        self.lines = []
        prices = db.q("SELECT service_code, label_en, unit_price FROM price_item WHERE active=1 ORDER BY label_en")
        for i in range(6):
            h = QHBoxLayout()
            s = QComboBox()
            s.addItem("—", None)
            for r in prices:
                s.addItem(f"{r['label_en']} ({C.money(r['unit_price'])})", r["service_code"])
            q = QSpinBox()
            q.setRange(0, 100000)
            h.addWidget(s, 1)
            h.addWidget(q)
            f.addRow(f"Item {i + 1}", h)
            self.lines.append((s, q))
        self.pickup = QDateEdit(QDate.currentDate().addDays(1))
        self.pickup.setCalendarPopup(True)
        self.pickup.setDisplayFormat("dd-MM-yyyy")
        self.note = QLineEdit()
        self.note.setPlaceholderText("For example: 300 result cards, class 9 and 10")
        self.adv = QDoubleSpinBox()
        self.adv.setRange(0, 10_000_000)
        self.adv.setDecimals(0)
        self.adv.setPrefix("Rs ")
        self.method = QComboBox()
        for k, v in C.METHOD_NAMES.items():
            self.method.addItem(v, k)
        f.addRow("Pickup date", self.pickup)
        f.addRow("Note", self.note)
        f.addRow("Advance received", self.adv)
        f.addRow("Paid by", self.method)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        ok = bb.addButton("Make the order", QDialogButtonBox.ButtonRole.AcceptRole)
        ok.clicked.connect(self._make)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _make(self):
        db = self.ctx.db
        rows = [(s.currentData(), q.value()) for s, q in self.lines if s.currentData() and q.value() > 0]
        if not rows:
            T.warn(self, "Add at least one item with a quantity.")
            return
        try:
            jid = C.new_job(db, self.ctx.staff_id, customer_id=self.cid)
            for code, qty in rows:
                C.add_item(db, jid, code, qty)
            db.exec("UPDATE job SET pickup_date=?, order_note=?, note=? WHERE id=?",
                    (self.pickup.date().toString("yyyy-MM-dd"), self.note.text().strip()[:200], self.note.text().strip()[:200], jid))
            archive.keep(db, jid, True)
            if self.adv.value() > 0:
                C.take_payment(db, jid, self.adv.value(), self.method.currentData(), self.ctx.staff_id)
        except C.CounterError as e:
            T.warn(self, str(e))
            return
        j = C.job(db, jid)
        self.ctx.jobs_updated.emit()
        T.info(self.parent() or self, f"Order made: token {j['token_no']}, total {C.money(j['total'])}, advance {C.money(j['paid'])}, "
                                      f"pickup {self.pickup.date().toString('dd-MM-yyyy')}.")
        self.accept()


# ---------------------------------------------------------------- page count check

class PageCountDialog(QDialog):
    """Pages printed (counted by the PC, or a printer's own counter) against the pages billed."""

    def __init__(self, ctx, parent=None, day: str | None = None):
        super().__init__(parent)
        from ...devices import page_meter, printers  # noqa: PLC0415
        from ...modules import print_check as PC  # noqa: PLC0415
        self.ctx, self.PC, self.day = ctx, PC, day or date.today().isoformat()
        self.setWindowTitle("Page count check")
        self.setMinimumWidth(680)
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("CopyDesk counts what this PC prints from any program while it is open. For a photocopier, type its own page counter when you open and when you close.", "Muted", wrap=True))
        self.seen = PC.queue(ctx.db, self.day)
        typed = [r["printer"] for r in ctx.db.q("SELECT printer FROM printer_count WHERE day=?", (self.day,))]
        # the photocopier always has a row: it is the one the PC can't count
        names = list(dict.fromkeys([*self.seen, *typed, *[n for n in printers.printer_names() if page_meter.is_paper(n)][:5],
                                    "Photocopier / printer 1"]))
        self.rows = []
        g = QGridLayout()
        for c, h in enumerate(("Printer", "Counted by the PC", "Start of day", "End of day", "Printed")):
            g.addWidget(T.label(h, "H2"), 0, c)
        for i, n in enumerate(names, 1):
            r = ctx.db.one("SELECT * FROM printer_count WHERE day=? AND printer=?", (self.day, n))
            s, e = QSpinBox(), QSpinBox()
            for w, v in ((s, r["start_count"] if r else None), (e, r["end_count"] if r else None)):
                w.setRange(0, 99_999_999)
                w.setValue(int(v or 0))
                w.valueChanged.connect(self._sum)
            out = T.label("")
            g.addWidget(T.label(n), i, 0)
            g.addWidget(T.label(str(self.seen[n]) if n in self.seen else "–"), i, 1)
            g.addWidget(s, i, 2)
            g.addWidget(e, i, 3)
            g.addWidget(out, i, 4)
            self.rows.append((n, s, e, out))
        lay.addLayout(g)
        self.separate = QCheckBox("Photocopies are made on a machine this PC can't count")
        self.separate.setChecked(bool(ctx.db.get(PC.K_SEPARATE, True)))
        self.separate.toggled.connect(self._sum)
        lay.addWidget(self.separate)
        self.result = T.label("", "H2", wrap=True)
        lay.addWidget(self.result)
        self.note = T.label("", "Muted", wrap=True)
        lay.addWidget(self.note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        sv = bb.addButton("Save", QDialogButtonBox.ButtonRole.AcceptRole)
        sv.clicked.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._sum()

    def _sum(self, *_):
        total, typed = 0, False
        for n, s, e, out in self.rows:
            by_counter = bool(s.value()) and e.value() >= s.value()
            typed |= by_counter
            pages = e.value() - s.value() if by_counter else self.seen.get(n)
            out.setText("" if pages is None else str(pages))
            total += pages or 0
        billed, left_out = self.PC.billed(self.ctx.db, self.day, typed or not self.separate.isChecked())
        self.note.setText(tr("Photocopies billed but not compared:") + f" {left_out}" if left_out else "")
        chk = self.PC.Check(total, billed, left_out)
        msg = f"{tr('Pages printed')}: {total} · {tr('Pages billed')}: {billed}\n"
        if chk.missed:
            msg += f"{tr('Printed without a bill')}: {chk.missed}"
        else:
            msg += tr("Everything printed is billed.") if total else tr("Nothing counted yet today.")
        self.result.setStyleSheet(f"color: {T.WARN if chk.missed else T.OK};" if total else "")
        self.result.setText(msg)

    def _save(self):
        from ...storage.db import now_iso  # noqa: PLC0415
        for n, s, e, _ in self.rows:
            if s.value() or e.value() or self.ctx.db.one("SELECT 1 FROM printer_count WHERE day=? AND printer=?", (self.day, n)):
                self.ctx.db.exec("INSERT INTO printer_count(day, printer, start_count, end_count, staff_id, updated_at) VALUES(?,?,?,?,?,?) "
                                 "ON CONFLICT(day, printer) DO UPDATE SET start_count=excluded.start_count, end_count=excluded.end_count, "
                                 "staff_id=excluded.staff_id, updated_at=excluded.updated_at",
                                 (self.day, n, s.value() or None, e.value() or None, self.ctx.staff_id, now_iso()))
        self.ctx.db.set(self.PC.K_SEPARATE, self.separate.isChecked())
        self.ctx.db.audit("page_count", self.ctx.staff_id, self.result.text()[:120])
        T.info(self.parent() or self, "Counters saved.")
        self.accept()


# ---------------------------------------------------------------- photocopy machine buttons

class CopierCard(QWidget):
    """Big buttons for copies made on a photocopier that isn't connected to the PC."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        from ...modules import rates as R  # noqa: PLC0415
        self.ctx, self.R = ctx, R
        card, lay = T.card(title="Photocopy machine", sub="Copies made on the copier: tap to bill them")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)
        top = QHBoxLayout()
        self.base = QComboBox()
        self.base.addItem("B&W copy", "bw_copy")
        self.base.addItem("Colour copy", "colour_print")
        self.paper = QComboBox()
        self.base.currentIndexChanged.connect(self._papers)
        top.addWidget(self.base)
        top.addWidget(self.paper, 1)
        lay.addLayout(top)
        g = AutoGrid(cell=60, spacing=6)
        for n in (1, 2, 5, 10, 20, 50, 100):
            b = T.button(f"+{n}", "", lambda _=False, n=n: self._add(n))
            b.setMinimumHeight(48)
            g.addWidget(b)
        lay.addLayout(g)
        self._papers()

    def _papers(self):
        self.paper.clear()
        for p in self.R.papers_for(self.ctx.db, self.base.currentData()):
            code = self.R.code_for(self.ctx.db, self.base.currentData(), p["code"])
            try:
                price = C.money(C.unit_price(self.ctx.db, code, 1))
            except C.CounterError:
                price = ""
            self.paper.addItem(f"{p['name']}  {price}", p["code"])

    def _add(self, n):
        if self.ctx.jobs_locked:
            T.warn(self, self.ctx.status.message)
            return
        code = self.R.code_for(self.ctx.db, self.base.currentData(), self.paper.currentData() or "")
        try:
            self.ctx.add_line(code, n, None, "copier")
        except C.CounterError as e:
            T.warn(self, str(e))


# ---------------------------------------------------------------- expenses and profit (optional, Main PC)

class ExpensesScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx = ctx
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("Expenses and profit", "Rent, electricity, paper, toner and salaries against the work billed. "
                                    "Only on this PC; the owner turns it on in Settings > Shop."), 1, 420)
        self.month = QDateEdit(QDate.currentDate())
        self.month.setDisplayFormat("MMMM yyyy")
        self.month.dateChanged.connect(self.refresh)
        top.addWidget(self.month)
        root.addLayout(top)
        body = WrapRow(spacing=14, fill=True)
        c1, l1 = T.card(title="Add an expense")
        f = QFormLayout()
        self.day = QDateEdit(QDate.currentDate())
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("dd-MM-yyyy")
        self.cat = QComboBox()
        self.cat.addItems(EXPENSE_CATS)
        self.cat.setEditable(True)
        self.amt = QDoubleSpinBox()
        self.amt.setRange(0, 100_000_000)
        self.amt.setDecimals(0)
        self.amt.setPrefix("Rs ")
        self.note = QLineEdit()
        f.addRow("Date", self.day)
        f.addRow("For", self.cat)
        f.addRow("Amount", self.amt)
        f.addRow("Note", self.note)
        l1.addLayout(f)
        l1.addWidget(T.button("Add expense", "primary", self._add))
        l1.addStretch(1)
        body.addWidget(c1, 0, 340)
        c2, l2 = T.card(title="This month")
        self.sum = T.label("", "H2", wrap=True)
        l2.addWidget(self.sum)
        self.t = _table(["Date", "For", "Amount", "Note"], 3)
        l2.addWidget(self.t, 1)
        r = WrapRow()
        r.addWidget(T.button("Delete selected", "ghost", self._delete))
        r.addStretch(1)
        r.addWidget(T.button("Save…", "ghost", self._export, "Excel, Word or PDF"))
        l2.addLayout(r)
        body.addWidget(c2, 1, 380)
        root.addLayout(body, 1)

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def _range(self):
        d = self.month.date()
        start = date(d.year(), d.month(), 1)
        end = date(d.year() + (d.month() == 12), d.month() % 12 + 1, 1)
        return start.isoformat(), end.isoformat()

    def refresh(self):
        db = self.ctx.db
        a, b = self._range()
        self.t.setRowCount(0)
        spent = 0.0
        for r in db.q("SELECT * FROM expense WHERE day>=? AND day<? ORDER BY day", (a, b)):
            _row(self.t, [r["day"], r["category"], C.money(r["amount"]), r["note"]], r["id"])
            spent += float(r["amount"])
        billed = float(db.val("SELECT COALESCE(SUM(total),0) FROM job WHERE day>=? AND day<? AND status<>'cancelled'", (a, b), 0) or 0)
        got = float(db.val("SELECT COALESCE(SUM(amount),0) FROM payment WHERE created_at>=? AND created_at<?", (a, b), 0) or 0)
        profit = billed - spent
        self.sum.setText(f"Work billed {C.money(billed)}  ·  money received {C.money(got)}  ·  expenses {C.money(spent)}  ·  "
                         f"profit {C.money(profit)}")
        self.sum.setStyleSheet(f"color: {T.OK if profit >= 0 else T.BAD};")

    def _add(self):
        from ...storage.db import now_iso  # noqa: PLC0415
        if self.amt.value() <= 0:
            T.warn(self, "Enter the amount.")
            return
        self.ctx.db.exec("INSERT INTO expense(day, category, amount, note, staff_id, created_at) VALUES(?,?,?,?,?,?)",
                         (self.day.date().toString("yyyy-MM-dd"), self.cat.currentText().strip()[:40] or "Other", self.amt.value(),
                          self.note.text().strip()[:120], self.ctx.staff_id, now_iso()))
        self.amt.setValue(0)
        self.note.clear()
        self.refresh()

    def _delete(self):
        r = self.t.currentRow()
        if r >= 0 and T.ask(self, "Delete this expense?"):
            self.ctx.db.exec("DELETE FROM expense WHERE id=?", (self.t.item(r, 0).data(Qt.ItemDataRole.UserRole),))
            self.refresh()

    def _export(self):
        from ... import export as X  # noqa: PLC0415
        X.ask_and_save_table(self, "Expenses", ["Date", "For", "Amount", "Note"], _rows_of(self.t), self.sum.text(),
                             f"Expenses {self.month.date().toString('yyyy-MM')}")
