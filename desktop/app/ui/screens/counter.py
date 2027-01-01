"""Counter (home): token queue | module tiles and today's cash | job ticket."""
from __future__ import annotations

import textwrap
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QHBoxLayout, QHeaderView, QLineEdit,
                               QListWidget, QListWidgetItem, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ...modules.bills import counter as C
from ...modules.bills import reports
from ...storage import workspace as ws
from .. import icons
from .. import theme as T
from ..preview import DocPreview
from ..responsive import AutoGrid, ScrollColumn, WrapRow, shrinkable
from ..dialogs import CustomerPicker, PaymentDialog, text_prompt

TILES = [
    ("id_copy", "ID copy", "Front + back, true size"),
    ("passport", "Passport photo", "White background, sheets"),
    ("portal", "Portal presets", "Pixel and KB limits"),
    ("scan_pdf", "Scan to PDF", "Clean pages, merge"),
    ("print_inbox", "Print inbox", "WhatsApp, USB files"),
    ("forms", "Forms", "Applications, affidavits"),
    ("pvc", "PVC copy", "School, staff, club cards"),
    ("urdu", "Urdu typing", "Phonetic keyboard"),
]


class CounterScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        # ---- queue
        qcard, ql = T.card(title="Today's tokens")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search token or name")
        self.search.textChanged.connect(self.refresh)
        ql.addWidget(self.search)
        self.queue = QListWidget()
        self.queue.itemClicked.connect(self._pick_job)
        self.queue.setWordWrap(True)
        self.queue.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        ql.addWidget(shrinkable(self.queue, 160), 1)
        self.new_btn = T.button("＋  New token", "primary", self._new_token)
        ql.addWidget(self.new_btn)
        root.addWidget(qcard, 0, 240)

        # ---- middle
        mid = QVBoxLayout()
        mid.addWidget(T.page_header("Counter", "Pick a job. It is added to the active token's ticket."))
        grid = AutoGrid(cell=190, most=4, spacing=10)
        self.tiles = {}
        for key, title, sub in TILES:
            b = T.button(f"{title}\n{sub}", "tile", lambda _=False, k=key: self.go(k))
            b.setText("\n".join("  " + x for x in b.text().split("\n")))
            b.setIcon(icons.icon(key, T.PRI, 24))
            b.setIconSize(QSize(24, 24))
            b.setMinimumHeight(68)
            grid.addWidget(b)
            self.tiles[key] = b
        mid.addLayout(grid)
        qcard2, ql2 = T.card(title="Quick rates", sub="Set the quantity on the ticket, then tap")
        self.quick = AutoGrid(cell=130, most=6, spacing=6)
        ql2.addLayout(self.quick)
        mid.addWidget(qcard2)
        from .shop_tools import CopierCard  # noqa: PLC0415
        self.copier = CopierCard(ctx)
        self.copier.hide()
        mid.addWidget(self.copier)
        self.fcard, fl = T.card(title="Files of this token")
        self.files = QListWidget()
        self.files.setFixedHeight(110)
        self.files.currentItemChanged.connect(self._show_file)
        fl.addWidget(self.files)
        self.preview = DocPreview("Pick a file to see it here", 300)
        fl.addWidget(self.preview)
        self.fcard.hide()
        mid.addWidget(self.fcard)
        ccard, cl = T.card(title="Today")
        row = AutoGrid(cell=100, most=4)
        self.k_tokens = T.label("0", "Big")
        self.k_cash = T.label("Rs 0", "Big")
        self.k_digital = T.label("Rs 0", "Big")
        self.k_udhaar = T.label("Rs 0", "Big")
        for cap, w in (("Tokens", self.k_tokens), ("Cash in", self.k_cash), ("Digital", self.k_digital),
                       ("New udhaar", self.k_udhaar)):
            cw = QWidget()
            col = QVBoxLayout(cw)
            col.setContentsMargins(0, 0, 0, 0)
            col.addWidget(T.label(cap, "Muted"))
            col.addWidget(w)
            row.addWidget(cw)
        cl.addLayout(row)
        mid.addWidget(ccard)
        mid.addStretch(1)
        mw = QWidget()
        mw.setLayout(mid)
        self.middle = ScrollColumn(mw)
        root.addWidget(self.middle, 1, 420)

        # ---- ticket
        tcard, tl = T.card()
        head = QHBoxLayout()
        self.t_title = T.label("No active token", "H2")
        self.t_status = T.chip("—", T.MUTED)
        head.addWidget(self.t_title)
        head.addStretch(1)
        head.addWidget(self.t_status)
        tl.addLayout(head)
        self.t_cust = T.label("", "Muted")
        who = WrapRow()
        who.addWidget(self.t_cust)
        who.addStretch(1)
        who.addWidget(T.button("Customer…", "ghost", self._customer))
        who.addWidget(T.button("Stamp…", "ghost", self._stamp))
        tl.addLayout(who)
        self.items = QTableWidget(0, 4)
        self.items.setHorizontalHeaderLabels(["Item", "Qty", "Rate", "Amount"])
        for i in (1, 2, 3):
            self.items.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.items.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.items.verticalHeader().hide()
        self.items.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.items.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tl.addWidget(shrinkable(self.items), 1)
        self.svc = QComboBox()
        self.svc.setMinimumWidth(120)
        tl.addWidget(self.svc)
        self.qty = QDoubleSpinBox()
        self.qty.setRange(1, 10000)
        self.qty.setDecimals(0)
        self.qty.setFixedWidth(100)
        add = WrapRow()
        add.addWidget(self.qty)
        add.addWidget(T.button("Add", "", self._add_item))
        add.addStretch(1)
        add.addWidget(T.button("Remove line", "ghost", self._remove))
        tl.addLayout(add)
        self.t_total = T.label("", "H2")
        self.t_due = T.label("", "Muted")
        sums = WrapRow()
        sums.addWidget(self.t_total)
        sums.addStretch(1)
        sums.addWidget(self.t_due)
        tl.addLayout(sums)
        b1 = WrapRow()
        b1.addWidget(T.button("Take payment", "success", self._pay), 2)
        b1.addWidget(T.button("Ready", "", lambda: self._status("ready")), 1)
        b1.addWidget(T.button("Delivered", "", lambda: self._status("delivered")), 1)
        tl.addLayout(b1)
        self.keep_btn = T.button("Keep files", "", self._keep, "The customer will need this again: the job's files are not deleted by date (ID card copies still are)")
        acts = [T.button("WhatsApp bill", "", self._wa_receipt, "Send the bill to the customer's WhatsApp"),
                T.button("Save customer", "", self._to_customers, "Save the customer with this job, to find it later by name or phone"),
                self.keep_btn,
                T.button("Print ticket", "ghost", self._ticket),
                T.button("Delete files now", "ghost", self._purge, "When the customer asks: delete this job's scans and files from the PC"),
                T.button("Cancel token", "danger", self._cancel)]
        b2 = AutoGrid(cell=110, most=3, spacing=6)
        for btn in acts:
            btn.setMinimumHeight(42)
            b2.addWidget(btn)
        tl.addLayout(b2)
        root.addWidget(tcard, 0, 400)

        ctx.jobs_updated.connect(self.refresh)
        ctx.job_changed.connect(lambda _: self.refresh())
        ctx.licence_changed.connect(self.refresh)

    # ------------------------------------------------------------------
    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    QUICK_ORDER = ["bw_copy", "colour_print", "id_copy", "bw_print", "lamination", "binding", "passport_set", "form_print",
                   "scan_pdf", "pvc_card", "photo_digital", "form_typing"]

    def _fill_quick(self):
        while self.quick.count():
            w = self.quick.takeAt(0).widget()
            if w:
                w.deleteLater()
        rows = {r["service_code"]: r for r in self.ctx.db.q("SELECT * FROM price_item WHERE active=1")}
        codes = [c for c in self.QUICK_ORDER if c in rows] + sorted(c for c in rows if c not in self.QUICK_ORDER)
        for code in codes[:12]:
            r = rows[code]
            from ... import i18n  # noqa: PLC0415
            name = i18n.label_of(r)
            b = T.button("\n".join(textwrap.wrap(name, 20)[:2]) + f"\n{C.money(r['unit_price'])}", "", lambda _=False, c=code: self._quick_add(c), name)
            b.setMinimumHeight(56)
            self.quick.addWidget(b)

    def _quick_add(self, code):
        if self.ctx.jobs_locked:
            T.warn(self, self.ctx.status.message)
            return
        qty = self.qty.value()
        self._guard(lambda: self.ctx.add_line(code, qty))
        self.qty.setValue(1)

    def _wa_receipt(self):
        from ... import whatsapp as WA  # noqa: PLC0415
        from .extra import _ask_number  # noqa: PLC0415
        jid = self.ctx.job_id
        if not jid:
            T.warn(self, "Pick a token first.")
            return
        db = self.ctx.db
        j = C.job(db, jid)
        num = None
        if j["customer_id"]:
            num = WA.norm_number(db.val("SELECT phone FROM customer WHERE id=?", (j["customer_id"],), "") or "")
        if not num:
            num = _ask_number(self, "Send the receipt on WhatsApp")
        if not num:
            return
        lines = [(it["label"], float(it["qty"]), float(it["line_total"])) for it in C.items(db, jid)]
        shop = db.shop()["name"] if db.shop() else "CopyDesk"
        WA.open_chat(num, WA.receipt_text(shop, j["token_no"], lines, float(j["total"]), float(j["paid"])))
        db.audit("whatsapp", self.ctx.staff_id, f"receipt token {j['token_no']}")

    def refresh(self):
        db = self.ctx.db
        self._fill_quick()
        from .shop_tools import K_COPIER  # noqa: PLC0415
        self.copier.setVisible(bool(db.get(K_COPIER)))
        self.svc.clear()
        for r in db.q("SELECT * FROM price_item WHERE active=1 ORDER BY label_en"):
            self.svc.addItem(f"{r['label_en']}  ({C.money(r['unit_price'])}/{r['unit']})", r["service_code"])
        for key, b in self.tiles.items():
            mod = {"pvc": "pvc_copy", "print_inbox": "print_inbox", "forms": "forms", "urdu": "urdu"}.get(key, key)
            b.setEnabled(self.ctx.has(mod))
        self.new_btn.setEnabled(not self.ctx.jobs_locked)
        # queue
        s = self.search.text().strip().lower()
        self.queue.clear()
        for j in C.jobs_for_day(db):
            name = j["customer_name"] or "Walk-in"
            text = f"#{j['token_no']:>3}   {name}   ·   {C.money(j['total'])}   ·   {j['status']}"
            if s and s not in text.lower():
                continue
            it = QListWidgetItem(text)
            it.setData(Qt.ItemDataRole.UserRole, j["id"])
            it.setForeground(QColor(T.STATUS_COL.get(j["status"], T.TEXT)))
            if j["id"] == self.ctx.job_id:
                it.setBackground(QColor(T.PRI_LIGHT))
            self.queue.addItem(it)
        sm = C.day_summary(db)
        self.k_tokens.setText(str(sm.jobs))
        self.k_cash.setText(C.money(sm.cash_in))
        self.k_digital.setText(C.money(sm.digital_in))
        self.k_udhaar.setText(C.money(sm.new_udhaar))
        self._show_ticket()

    def _fill_files(self):
        """Scans, photos and PDFs made for the open token, newest first."""
        jid, seen = self.ctx.job_id, []
        if jid:
            from ...storage import archive  # noqa: PLC0415
            rows = [r["path"] for r in self.ctx.db.q("SELECT path FROM job_file WHERE job_id=? AND purged_at IS NULL ORDER BY id DESC", (jid,))
                    if Path(r["path"]).is_file()]
            seen = list(dict.fromkeys(rows or [r["path"] for r in reversed(archive.files(self.ctx.db, jid))]))
        self.fcard.setVisible(bool(seen))
        if seen == [self.files.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.files.count())]:
            return
        self.files.clear()
        for p in seen:
            it = QListWidgetItem(Path(p).name)
            it.setData(Qt.ItemDataRole.UserRole, p)
            self.files.addItem(it)
        if seen:
            self.files.setCurrentRow(0)

    def _show_file(self, it, _was=None):
        if it is None:
            self.preview.clear()
        else:
            self.preview.show_file(it.data(Qt.ItemDataRole.UserRole))

    def _show_ticket(self):
        jid = self.ctx.job_id
        self._fill_files()
        self.items.setRowCount(0)
        if not jid:
            self.t_title.setText("No active token")
            self.t_status.setText("—")
            self.t_cust.setText("Pick a token or start any job to open one.")
            self.t_total.setText("")
            self.t_due.setText("")
            return
        db = self.ctx.db
        j = C.job(db, jid)
        self.t_title.setText(f"Token {j['token_no']}")
        col = T.STATUS_COL.get(j["status"], T.MUTED)
        self.t_status.setText(j["status"].title())
        self.t_status.setStyleSheet(f"background: {T.tint(col)}; color: {col}; border-radius: 9px; padding: 2px 9px; "
                                    f"font-size: {T.SMALL_PX}px; font-weight: 600;")
        stamp = f"  ·  stamp: {j['purpose_stamp']}" if j["purpose_stamp"] else ""
        self.t_cust.setText(f"{j['customer_name'] or 'Walk-in'}  ·  opened {j['created_at'][11:16]}{stamp}")
        for it in C.items(db, jid):
            r = self.items.rowCount()
            self.items.insertRow(r)
            for c, v in enumerate([it["label"], f"{it['qty']:g}", f"{it['unit_price']:g}", f"{it['line_total']:,.0f}"]):
                cell = QTableWidgetItem(v)
                cell.setData(Qt.ItemDataRole.UserRole, it["id"])
                self.items.setItem(r, c, cell)
        ud = C.udhaar_for_job(db, jid)
        self.t_total.setText(f"Total {C.money(j['total'])}")
        self.t_due.setText(f"Paid {C.money(j['paid'])}" + (f"  ·  udhaar {C.money(ud)}" if ud else "")
                           + f"  ·  due {C.money(C.due(db, jid))}"
                           + (f"  ·  pickup {j['pickup_date']}" if "pickup_date" in j.keys() and j["pickup_date"] else ""))
        kept = "keep" in j.keys() and j["keep"]
        self.keep_btn.setText("✓ Files kept" if kept else "Keep files")

    # ------------------------------------------------------------------ actions
    def _guard(self, fn, *a):
        try:
            fn(*a)
        except C.CounterError as e:
            T.warn(self, str(e))
        self.ctx.jobs_updated.emit()

    def _new_token(self):
        def mk():
            jid = C.new_job(self.ctx.db, self.ctx.staff_id)
            self.ctx.set_job(jid)
        if self.ctx.jobs_locked:
            T.warn(self, self.ctx.status.message)
            return
        self._guard(mk)

    def _pick_job(self, it):
        self.ctx.set_job(it.data(Qt.ItemDataRole.UserRole))

    def _add_item(self):
        code = self.svc.currentData()
        if code:
            self._guard(lambda: self.ctx.add_line(code, self.qty.value()))

    def _remove(self):
        it = self.items.currentItem()
        if it:
            self._guard(C.remove_item, self.ctx.db, it.data(Qt.ItemDataRole.UserRole))

    def _need_job(self) -> int:
        if not self.ctx.job_id:
            T.warn(self, "Pick a token first.")
        return self.ctx.job_id

    def _customer(self):
        if not self._need_job():
            return
        d = CustomerPicker(self.ctx, self)
        if d.exec() and d.customer_id:
            self._guard(C.set_customer, self.ctx.db, self.ctx.job_id, d.customer_id)

    def _stamp(self):
        if not self._need_job():
            return
        j = C.job(self.ctx.db, self.ctx.job_id)
        v = text_prompt(self, "Purpose stamp", "Printed across ID copies as 'For … only, date'. Leave empty for none.",
                        j["purpose_stamp"])
        if v is not None:
            self._guard(C.set_purpose, self.ctx.db, self.ctx.job_id, v)

    def _pay(self):
        if self._need_job():
            if C.due(self.ctx.db, self.ctx.job_id) <= 0:
                T.info(self, "Nothing is due on this token.")
                return
            PaymentDialog(self.ctx, self.ctx.job_id, self).exec()
            self.ctx.jobs_updated.emit()

    def _status(self, st):
        if self._need_job():
            self._guard(C.set_status, self.ctx.db, self.ctx.job_id, st)

    def _cancel(self):
        if self._need_job() and T.ask(self, "Cancel this token? Its files are deleted now."):
            def do():
                C.cancel_job(self.ctx.db, self.ctx.job_id)
                ws.purge_now_for_job(self.ctx.db, self.ctx.job_id, self.ctx.staff_id)
            self._guard(do)

    def _keep(self):
        from ...storage import archive  # noqa: PLC0415
        if not self._need_job():
            return
        on = not bool(self.ctx.db.val("SELECT keep FROM job WHERE id=?", (self.ctx.job_id,), 0))
        archive.keep(self.ctx.db, self.ctx.job_id, on)
        T.info(self, "Files kept for the customer; they won't be deleted by date. ID card copies still are." if on else "Files go back to the shop's normal rule.")
        self._show_ticket()

    def _to_customers(self):
        from ...storage import archive  # noqa: PLC0415
        if not self._need_job():
            return
        d = CustomerPicker(self.ctx, self)
        if d.exec() and d.customer_id:
            self._guard(C.set_customer, self.ctx.db, self.ctx.job_id, d.customer_id)
            archive.keep(self.ctx.db, self.ctx.job_id, True)
            T.info(self, "Saved in the customer list with this job; its files are kept, except ID card copies. Find it in Customers and orders.")

    def _purge(self):
        if self._need_job() and T.ask(self, "Delete this token's scans and files from the PC now?"):
            n = ws.purge_now_for_job(self.ctx.db, self.ctx.job_id, self.ctx.staff_id)
            T.info(self, f"{n} file(s) deleted.")
            self._fill_files()

    def _ticket(self):
        if not self._need_job():
            return
        folder = ws.job_folder(self.ctx.db, self.ctx.job_id)
        out = reports.ticket_pdf(self.ctx.db, self.ctx.job_id, folder / "ticket.pdf", ws.purge_hours(self.ctx.db))
        from ...devices import printers  # noqa: PLC0415
        try:
            printers.print_pdf(out, self.ctx.db.get("ticket_printer") or self.ctx.db.get("default_printer"),
                               colour=False, count=0)
            self.ctx.db.audit("print", self.ctx.staff_id, f"ticket token {C.job(self.ctx.db, self.ctx.job_id)['token_no']}")
        except printers.PrintError as e:
            T.warn(self, f"{e}\n\nThe ticket was saved as {out}.")
