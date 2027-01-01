"""Job checklists (what to bring for each advert) and Official links (real addresses, with a warning for customers)."""
from __future__ import annotations

import base64
import copy
import html
import io
from datetime import date

import qrcode
from PySide6.QtCore import QDate, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ... import i18n
from ... import whatsapp as WA
from ...devices import printers
from ...modules import job_checklist as J
from ...modules import rates
from ...modules.bills import counter as C
from ...modules.forms.render_qt import pick_font
from .. import theme as T
from ..capture import qr_pixmap
from ..dialogs import PrintOptions
from ..preview import DocPreview, html_pdf
from ..responsive import WrapRow
from .extra import _ask_number, _shop_name, _table

K_SLIP_LANG = "slip_language"
DATA = Qt.ItemDataRole.UserRole


def _language_box(db, changed) -> QComboBox:
    """Language of what the customer gets; the same choice on both screens."""
    box = QComboBox()
    for code, name in i18n.LANGUAGES:
        box.addItem(name, code)
    _set_language(box, db)
    box.currentIndexChanged.connect(lambda: (db.set(K_SLIP_LANG, box.currentData()), changed()))
    return box


def _set_language(box: QComboBox, db) -> None:
    box.blockSignals(True)
    box.setCurrentIndex(max(0, box.findData(db.get(K_SLIP_LANG) or (i18n.current() if i18n.current() != "en" else "ur"))))
    box.blockSignals(False)


def _ltr(text: str) -> str:
    """Keeps numbers and English in their own order inside an Urdu or Sindhi line."""
    return f"\u2066{text}\u2069"


def _font(lang: str) -> str:
    """Naskh for Urdu too: in a PDF the Nastaliq font puts some dots in the wrong place, and its lines are very tall."""
    return pick_font("sd" if lang in i18n.RTL else "en")


class _Page(QWidget):
    """Shared by both screens: a page for the customer, its printing, copying and WhatsApp."""

    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go

    def _print_page(self, page, name: str, label: str):
        """page() gives the PDF; asked for after the token is open, because its number is on the page."""
        if not page():
            return
        dlg = PrintOptions(self.ctx, self, colour=False)
        if not dlg.exec():
            return
        o = dlg.opts
        try:
            out = self.ctx.token_folder() / f"{name}.pdf"
            out.write_bytes(page())
            self.ctx.register(out, "form")
            printers.print_pdf(out, o["printer"], o["colour"], "none", o["copies"])
            if self.bill.isChecked():
                base = "colour_print" if o["colour"] else "bw_print"
                self.ctx.add_line(rates.code_for(self.ctx.db, base, o["paper"]), o["copies"] * self.preview.src.count, label)
        except (C.CounterError, printers.PrintError) as e:
            T.warn(self, str(e))

    def _copy(self, text: str | None):
        if text:
            QGuiApplication.clipboard().setText(text)
            T.info(self, "Copied. Paste it in WhatsApp.")

    def _whatsapp(self, text: str | None):
        num = _ask_number(self, "Send on WhatsApp") if text else None
        if num is not None:
            WA.open_chat(num, text)


# ====================================================================== Job checklists
class ChecklistsScreen(_Page):
    def __init__(self, ctx, go):
        super().__init__(ctx, go)
        self.lists: list[J.Checklist] = []
        self.now: J.Checklist | None = None
        self.ticking = False                # a tick may open a token; the table must not be redrawn meanwhile
        self.want = ""                      # list to open, asked for by another screen
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        c1, l1 = T.card(title="Adverts")
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search post, department…")
        self.q.textChanged.connect(self._fill)
        l1.addWidget(self.q)
        self.ads = QListWidget()
        self.ads.setWordWrap(True)
        self.ads.currentItemChanged.connect(lambda *_: self._pick())
        l1.addWidget(self.ads, 1)
        l1.addWidget(T.button("Add an advert", "", self._add, "For an advert that is not in Govt jobs"))
        root.addWidget(c1, 0, 260)

        mid = QVBoxLayout()
        mid.addWidget(T.page_header("Job checklists", "What the customer must bring for each advert: documents, photo sizes, "
                                    "attested copies and the fee."))
        c2, l2 = T.card()
        self.title = T.label("", "H2", wrap=True)
        l2.addWidget(self.title)
        self.facts = T.label("", wrap=True)
        l2.addWidget(self.facts)
        self.checked = T.label("", "Muted", wrap=True)
        self.checked.setOpenExternalLinks(True)
        l2.addWidget(self.checked)
        self.table = _table(["Document", "Copies", "Attested", "When"])
        self.table.setMinimumHeight(230)
        self.table.itemChanged.connect(self._ticked)
        self.table.currentCellChanged.connect(lambda *_: self._buttons())
        self.table.cellDoubleClicked.connect(lambda *_: self._make())
        l2.addWidget(self.table, 1)
        acts = WrapRow()
        self.b_make = T.button("Make this item", "primary", self._make)
        self.b_edit = T.button("Change the list", "", self._edit)
        self.b_reset = T.button("Back to the built-in list", "ghost", self._remove)
        self.b_ad = T.button("Official page", "ghost", self._open_ad)
        for b in (self.b_make, self.b_edit, self.b_reset, self.b_ad):
            acts.addWidget(b)
        l2.addLayout(acts)
        mid.addWidget(c2, 1)
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 1, 520)

        c3, l3 = T.card(title="For the customer")
        self.lang = _language_box(ctx.db, self._show_slip)
        l3.addWidget(self.lang)
        self.preview = DocPreview("Pick an advert to see its list here", 300)
        l3.addWidget(self.preview, 1)
        self.bill = QCheckBox("Add the print to the bill")
        self.bill.setChecked(True)
        l3.addWidget(self.bill)
        row = WrapRow()
        row.addWidget(T.button("Print", "primary", lambda: self._print_page(lambda: self.slip, "job-checklist", "Job checklist")))
        row.addWidget(T.button("Copy for WhatsApp", "ghost", lambda: self._copy(self._text())))
        row.addWidget(T.button("Send on WhatsApp…", "ghost", lambda: self._whatsapp(self._text())))
        l3.addLayout(row)
        root.addWidget(c3, 0, 320)
        self.slip: bytes | None = None
        ctx.job_changed.connect(lambda _: self._show() if self.isVisible() and not self.ticking else None)

    def receive(self, advert: str = "", **_):
        self.want = advert

    def showEvent(self, e):
        _set_language(self.lang, self.ctx.db)
        self._load(self.want)
        if self.want and self.now is None:
            self.title.setText("Advert unavailable. Select a checklist from the list.")
        self.want = ""
        super().showEvent(e)

    def _load(self, key: str = ""):
        key = key or (self.now.key if self.now else "")
        self.lists = [*J.own(self.ctx.db, self.ctx.catalog), *(J.for_ad(self.ctx.db, self.ctx.catalog, a) for a in J.adverts(self.ctx.db))]
        if self.want:
            self.q.clear()
        self._fill(key=key)

    def _fill(self, *_, key: str = ""):
        key = key or (self.now.key if self.now else "")
        q = self.q.text().strip().lower()
        self.ads.blockSignals(True)
        self.ads.clear()
        rows = [(c, f"{T._tr('Last date')}: {c.last_date}" if c.last_date else "") for c in self.lists]
        # the usual list of each body, for a customer who asks before there is an advert
        rows += [(c, T._tr("Usual list")) for c in J.usual(self.ctx.catalog)]
        room = QRect(0, 0, self.ads.viewport().width() - 24, 2000)
        for c, under in rows:
            if q not in self._hay(c):
                continue
            it = QListWidgetItem(c.title + (f"\n{under}" if under else ""))
            it.setData(DATA, c)
            high = self.ads.fontMetrics().boundingRect(room, Qt.TextFlag.TextWordWrap, it.text()).height()
            it.setSizeHint(QSize(60, high + 18))    # Urdu lines are taller than Qt expects and would be cut
            self.ads.addItem(it)
            if c.key == key:
                self.ads.setCurrentItem(it)
        if self.ads.currentRow() < 0 and self.ads.count() and not self.want:
            self.ads.setCurrentRow(0)
        self.ads.blockSignals(False)
        self._pick()

    @staticmethod
    def _hay(c: J.Checklist) -> str:
        return f"{c.title} {c.department} {c.body}".lower()

    def _pick(self):
        it = self.ads.currentItem()
        self.now = it.data(DATA) if it else None
        self._show()

    def _done(self) -> set[str]:
        return J.ticks(self.ctx.db, self.ctx.job_id, self.now.key) if self.now and self.ctx.job_id else set()

    def _show(self):
        c = self.now
        done = self._done()
        row = self.table.currentRow()
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for i in c.items if c else []:
            r = self.table.rowCount()
            self.table.insertRow(r)
            name = QTableWidgetItem(T._tr(i["name"]))
            name.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
            name.setCheckState(Qt.CheckState.Checked if i["name"] in done else Qt.CheckState.Unchecked)
            name.setToolTip(T._tr(i["name"]))
            self.table.setItem(r, 0, name)
            for col, v in enumerate((str(i["copies"]), T._tr("Yes") if i["attested"] else "–", T._tr(i["when"])), 1):
                self.table.setItem(r, col, QTableWidgetItem(v))
        self.table.blockSignals(False)
        if self.table.rowCount():
            self.table.setCurrentCell(row if 0 <= row < self.table.rowCount() else 0, 0)
        self.title.setText(c.title if c else "")
        self.facts.setText(self._facts(c) if c else "")
        self.checked.setText(self._source(c) if c else "")
        self._buttons()
        self._show_slip()

    def _facts(self, c: J.Checklist) -> str:
        tr, e = T._tr, html.escape
        out = [e(c.department)] if c.department else []
        if c.last_date:
            left = (date.fromisoformat(c.last_date) - date.today()).days
            out.append(f"{tr('Last date')}: {_ltr(c.last_date)} ({tr('Days left')}: {left})")
        out.append(f"{tr('Fee')}: {tr(J.FEES[c.fee_type])}" + (f" ({_ltr(e(c.fee_note))})" if c.fee_note else ""))
        for p in J.sizes(self.ctx.catalog, c.portal):
            out.append(f"{tr(p['doc_type'].title())}: {_ltr(J.size_text(p))}" + ("" if p["verified_on"] else f" ⚠ {tr('compare with the portal')}"))
        d = "rtl" if i18n.is_rtl() else "ltr"
        return "".join(f"<p dir='{d}' style='margin:1px 0'>{x}</p>" for x in out)

    def _source(self, c: J.Checklist) -> str:
        tr = T._tr
        if c.edited:
            said = tr("Changed by your shop.")
        elif c.verified_on:
            said = f"✔ {tr('Read from the official rules on')} {c.verified_on}."
        else:
            said = f"⚠ {tr('Usual list, not confirmed by the department. Compare it with the advert.')}"
        return said + (f" <a href='{c.source_url}'>{tr('Official rules')}</a>" if c.source_url else "")

    def _item(self) -> dict | None:
        r = self.table.currentRow()
        return self.now.items[r] if self.now and 0 <= r < len(self.now.items) else None

    def _buttons(self):
        i, c = self._item(), self.now
        tool = i.get("tool") if i else ""
        self.b_make.setEnabled(bool(tool))
        self.b_make.setText(f"{T._tr('Make this item')}: {T._tr(J.TOOL_NAMES[tool])}" if tool else "Make this item")
        real = bool(c) and not c.key.startswith("body:")
        self.b_edit.setText("Change the list" if real or not c else "Use for a new advert")
        self.b_edit.setEnabled(bool(c))
        self.b_reset.setVisible(real and c.edited)
        self.b_reset.setText("Delete this advert" if real and c.key.startswith("own:") else "Back to the built-in list")
        self.b_ad.setVisible(bool(c and c.ad_url))

    def _ticked(self, cell):
        if cell.column() or not self.now:
            return
        name, on = self.now.items[cell.row()]["name"], cell.checkState() == Qt.CheckState.Checked
        self.ticking = True
        try:
            job = self.ctx.ensure_job()
        except C.CounterError as e:
            T.warn(self, str(e))
            QTimer.singleShot(0, self._show)   # takes the tick off again
            return
        finally:
            self.ticking = False
        J.tick(self.ctx.db, job, self.now.key, name, on)
        self._show_slip()

    # ---- the customer's copy
    def _show_slip(self):
        c = self.now
        if not c:
            self.slip = None
            self.preview.clear()
            return
        lang, token = self.lang.currentData(), 0
        if self.ctx.job_id:
            token = C.job(self.ctx.db, self.ctx.job_id)["token_no"]
        self.slip = html_pdf(J.slip_html(c, lang, _font(lang), self._done(), _shop_name(self.ctx.db), token), margins_mm=(16, 14, 16, 14))
        self.preview.show_pdf(self.slip)

    def _text(self) -> str | None:
        return J.share_text(self.now, self.lang.currentData(), self._done(), _shop_name(self.ctx.db)) if self.now else None

    # ---- actions
    def _make(self):
        i = self._item()
        if not i or not i.get("tool"):
            return
        if i["tool"] == "portal" and self.now.portal:
            self.go("portal", portal=self.now.portal, doc_type=i.get("doc_type", ""))
        else:
            self.go(i["tool"])

    def _add(self):
        self._open_editor(J.new_own(self.ctx.db, self.ctx.catalog))

    def _edit(self):
        c = self.now
        if c:
            self._open_editor(J.new_own(self.ctx.db, self.ctx.catalog, body=c.body) if c.key.startswith("body:") else c)

    def _open_editor(self, c: J.Checklist):
        d = ChecklistDialog(self.ctx, c, self)
        if d.exec():
            self.q.clear()
            self._load(c.key)

    def _remove(self):
        c = self.now
        if not c:
            return
        q = "Delete this advert and its list?" if c.key.startswith("own:") else "Remove your changes and go back to the built-in list?"
        if T.ask(self, q):
            J.remove(self.ctx.db, c.key)
            self._load()

    def _open_ad(self):
        if self.now and self.now.ad_url:
            QDesktopServices.openUrl(QUrl(self.now.ad_url))


class ChecklistDialog(QDialog):
    """Adds an advert, or changes the documents of one. Saves into the given checklist."""

    def __init__(self, ctx, c: J.Checklist, parent=None):
        super().__init__(parent)
        self.ctx, self.c = ctx, c
        own = c.key.startswith("own:")
        self.setWindowTitle("Job checklist")
        self.resize(780, 640)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(c.title)
        self.name.setPlaceholderText("Junior Clerk, Education Department")
        self.dept = QLineEdit(c.department)
        self.body = QComboBox()
        for b in J.bodies(ctx.catalog):
            self.body.addItem(T._tr(b), b)
        self.body.setCurrentIndex(max(0, self.body.findData(c.body)))
        self.has_date = QCheckBox("Last date")
        self.has_date.setChecked(bool(c.last_date))
        self.last = QDateEdit(QDate.fromString(c.last_date, "yyyy-MM-dd") if c.last_date else QDate.currentDate().addDays(15))
        self.last.setCalendarPopup(True)
        self.last.setDisplayFormat("dd MMM yyyy")
        self.last.setEnabled(bool(c.last_date))
        self.has_date.toggled.connect(self.last.setEnabled)
        self.url = QLineEdit(c.ad_url)
        self.url.setPlaceholderText("https://")
        self.fee = QComboBox()
        for k, v in J.FEES.items():
            self.fee.addItem(T._tr(v), k)
        self.fee.setCurrentIndex(max(0, self.fee.findData(c.fee_type)))
        self.fee_note = QLineEdit(c.fee_note)
        self.fee_note.setPlaceholderText("Amount or note, for example Rs 600")
        form.addRow("Post", self.name)
        form.addRow("Department", self.dept)
        form.addRow("Applications go to", self.body)
        form.addRow(self.has_date, self.last)
        form.addRow("Official page", self.url)
        form.addRow("Fee", self.fee)
        form.addRow("", self.fee_note)
        for w in (self.name, self.dept, self.body, self.has_date, self.url):   # the rest of these come from Govt jobs
            w.setEnabled(own)
        self.last.setEnabled(own and bool(c.last_date))
        lay.addLayout(form)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Document", "Copies", "Attested", "When"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, wide in ((1, 90), (2, 100), (3, 225)):
            self.table.setColumnWidth(col, wide)
        self.table.verticalHeader().setDefaultSectionSize(50)
        self._put(c.items)
        self.body.currentIndexChanged.connect(self._body_changed)
        lay.addWidget(self.table, 1)
        row = WrapRow()
        row.addWidget(T.button("Add a document", "", lambda: self._row(J.hub_item(""), focus=True)))
        row.addWidget(T.button("Remove the picked document", "ghost", lambda: self.table.removeRow(self.table.currentRow())))
        lay.addLayout(row)
        self.err = QLabel("")
        self.err.setStyleSheet(f"color: {T.BAD};")
        lay.addWidget(self.err)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _put(self, items):
        self.table.setRowCount(0)
        for i in items:
            self._row(i)

    def _body_changed(self):
        c = J.start(self.ctx.catalog, self.c.key, "", self.body.currentData())
        self.fee.setCurrentIndex(self.fee.findData(c.fee_type))
        self._put(c.items)

    def _row(self, i: dict, focus: bool = False):
        r = self.table.rowCount()
        self.table.insertRow(r)
        shown = QTableWidgetItem(T._tr(i["name"]))
        shown.setData(DATA, copy.deepcopy(i))
        self.table.setItem(r, 0, shown)
        n = QSpinBox()
        n.setRange(1, 20)
        n.setValue(i["copies"])
        att = QCheckBox("Yes")
        att.setChecked(i["attested"])
        when = QComboBox()
        for w in J.WHEN:
            when.addItem(T._tr(w), w)
        when.setCurrentIndex(max(0, when.findData(i["when"])))
        for col, w in enumerate((n, att, when), 1):
            self.table.setCellWidget(r, col, w)
        if focus:
            self.table.setCurrentCell(r, 0)
            self.table.editItem(shown)

    def items(self) -> list[dict]:
        out = []
        for r in range(self.table.rowCount()):
            cell = self.table.item(r, 0)
            i = dict(cell.data(DATA))
            if cell.text() != T._tr(i["name"]):     # keep the English key of a name that was not retyped
                i["name"] = cell.text()
            i.update(copies=self.table.cellWidget(r, 1).value(), attested=self.table.cellWidget(r, 2).isChecked(),
                     when=self.table.cellWidget(r, 3).currentData())
            out.append(i)
        return out

    def _save(self):
        c = copy.deepcopy(self.c)
        url = self.url.text().strip()
        if url and "://" not in url:
            url = "https://" + url
        if c.key.startswith("own:"):
            c.title, c.department, c.body, c.ad_url = self.name.text(), self.dept.text(), self.body.currentData(), url
            c.last_date = self.last.date().toString("yyyy-MM-dd") if self.has_date.isChecked() else ""
        c.fee_type, c.fee_note, c.items = self.fee.currentData(), self.fee_note.text(), self.items()
        if url and not url.lower().startswith(("https://", "http://")):
            self.err.setText("The official page must be a web address.")
            return
        try:
            J.save(self.ctx.db, c)
        except ValueError as e:
            self.err.setText(str(e))
            return
        self.accept()


# ====================================================================== Official links
class LinksScreen(_Page):
    def __init__(self, ctx, go):
        super().__init__(ctx, go)
        self.now: dict | None = None
        self.page: bytes | None = None
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)
        mid = QVBoxLayout()
        mid.addWidget(T.page_header("Official links", "The real addresses of government websites. Open them from here, not from a search, "
                                    "because fake websites copy them."))
        bar = WrapRow()
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search: NADRA, passport, BISP, FPSC…")
        self.q.textChanged.connect(self._fill)
        self.cat = QComboBox()
        self.cat.currentIndexChanged.connect(self._fill)
        bar.addWidget(self.q, 1, 220)
        bar.addWidget(self.cat)
        mid.addLayout(bar)
        self.table = _table(["Website", "Address", "Fee"])
        self.table.setMinimumHeight(260)
        self.table.itemSelectionChanged.connect(self._show)
        self.table.cellDoubleClicked.connect(lambda *_: self._open())
        mid.addWidget(self.table, 1)
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 1, 540)

        c1, l1 = T.card()
        self.name = T.label("", "H2", wrap=True)
        l1.addWidget(self.name)
        self.url = T.label("", wrap=True)
        self.url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l1.addWidget(self.url)
        self.warn = T.label("", wrap=True)
        self.warn.setStyleSheet(f"background: {T.tint(T.WARN)}; color: {T.TEXT}; border-radius: 8px; padding: 10px; font-weight: 600;")
        l1.addWidget(self.warn)
        self.note = T.label("", wrap=True)
        l1.addWidget(self.note)
        self.seen = T.label("", "Muted", wrap=True)
        l1.addWidget(self.seen)
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l1.addWidget(self.qr)
        l1.addWidget(T.label("The customer can scan this with a phone.", "Muted", wrap=True))
        l1.addWidget(T.button("Open website", "primary", self._open))
        l1.addStretch(1)
        root.addWidget(c1, 0, 300)

        c2, l2 = T.card(title="Notice for the customer")
        self.lang = _language_box(ctx.db, self._notice)
        l2.addWidget(self.lang)
        self.preview = DocPreview("Pick a website to see its notice here", 300)
        l2.addWidget(self.preview, 1)
        self.bill = QCheckBox("Add the print to the bill")
        l2.addWidget(self.bill)
        row = WrapRow()
        row.addWidget(T.button("Print", "primary", lambda: self._print_page(lambda: self.page, "official-link", "Official link notice")))
        row.addWidget(T.button("Copy for WhatsApp", "ghost", lambda: self._copy(self._text())))
        row.addWidget(T.button("Send on WhatsApp…", "ghost", lambda: self._whatsapp(self._text())))
        l2.addLayout(row)
        root.addWidget(c2, 0, 300)

    def showEvent(self, e):
        _set_language(self.lang, self.ctx.db)
        keep = self.cat.currentData()
        self.cat.blockSignals(True)
        self.cat.clear()
        self.cat.addItem(T._tr("All websites"), "")
        for c in J.categories(self.ctx.catalog):
            self.cat.addItem(T._tr(c), c)
        self.cat.setCurrentIndex(max(0, self.cat.findData(keep)))
        self.cat.blockSignals(False)
        self._fill()
        super().showEvent(e)

    def _fill(self, *_):
        keep = self.now["url"] if self.now else ""
        rows = J.links(self.ctx.catalog, self.q.text(), self.cat.currentData() or "")
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for r, x in enumerate(rows):
            self.table.insertRow(r)
            for col, v in enumerate((T._tr(x["label"]), _ltr(x["url"].removeprefix("https://")), T._tr(J.CHARGES[x["charge"]]))):
                self.table.setItem(r, col, QTableWidgetItem(v))
            self.table.item(r, 0).setData(DATA, x)
        if rows:
            self.table.setCurrentCell(next((i for i, x in enumerate(rows) if x["url"] == keep), 0), 0)
        self.table.blockSignals(False)
        self._show()

    def _show(self):
        r = self.table.currentRow()
        x = self.now = self.table.item(r, 0).data(DATA) if r >= 0 and self.table.rowCount() else None
        self.name.setText(x["label"] if x else "")
        self.url.setText(x["url"] if x else "")
        self.warn.setText("⚠  " + T._tr(J.warning(x)) if x else "")
        self.warn.setVisible(bool(x))
        self.note.setText(x["free_service_note"] if x else "")
        self.note.setVisible(bool(x and x["free_service_note"]))
        self.seen.setText("" if not x else f"✔ {T._tr('Address checked on')} {x['verified_on']}" if x["verified_on"]
                          else "Known official address, but it could not be opened for checking. Open it once before you give it to a customer.")
        if x:
            self.qr.setPixmap(qr_pixmap(x["url"], 150))
        else:
            self.qr.clear()
        self._notice()

    def _notice(self):
        x = self.now
        if not x:
            self.page = None
            self.preview.clear()
            return
        buf = io.BytesIO()
        qrcode.make(x["url"], box_size=10, border=2).save(buf, format="PNG")
        lang = self.lang.currentData()
        qr = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        for scale in (1, 0.85, 0.7, 0.6):    # the notice must stay on one page in every language
            self.page = html_pdf(J.notice_html(x, lang, _font(lang), qr, _shop_name(self.ctx.db), scale))
            self.preview.show_pdf(self.page)
            if self.preview.src is None or self.preview.src.count == 1:
                break

    def _text(self) -> str | None:
        return J.link_text(self.now, self.lang.currentData()) if self.now else None

    def _open(self):
        if self.now:
            QDesktopServices.openUrl(QUrl(self.now["url"]))
