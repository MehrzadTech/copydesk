"""Screens added in 0.6: Govt jobs, Shop today (all PCs), ID batch, Customer forms service, Stock."""
from __future__ import annotations

import shutil
import threading
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QTextBrowser,
                               QVBoxLayout, QWidget)

from ... import config
from ... import export as EX
from ... import whatsapp as WA
from ...devices import printers
from ...modules import customer_profiles as CP
from ...modules import stock as ST
from ...modules.bills import counter as C
from ...modules.cnic_copy import batch as B
from ...modules.cnic_copy.layout import preview_image
from ...sync import content as CT
from ...sync import recruitment as RC
from ...sync.cloud import K_DEVICE_KEY, CloudClient, CloudError, Offline
from .. import theme as T
from ..dialogs import print_two_sided
from ..preview import DocPreview
from ..responsive import WrapRow


class _Bridge(QObject):
    done = Signal(object, object)   # result, error


def run_bg(parent, fn, on_done):
    """Runs fn() on a worker thread and on_done(result, error) back on the screen's thread."""
    br = _Bridge(parent)
    br.done.connect(lambda r, e: (on_done(r, e), br.deleteLater()))

    def work():
        try:
            br.done.emit(fn(), None)
        except Exception as e:  # noqa: BLE001
            br.done.emit(None, e)
    threading.Thread(target=work, daemon=True).start()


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


def _row(t, values, data=None):
    r = t.rowCount()
    t.insertRow(r)
    for i, v in enumerate(values):
        it = QTableWidgetItem(str(v))
        if i == 0 and data is not None:
            it.setData(Qt.ItemDataRole.UserRole, data)
        t.setItem(r, i, it)


def _rows_of(t) -> list[list]:
    return [[(t.item(r, c).text() if t.item(r, c) else "") for c in range(t.columnCount())] for r in range(t.rowCount())]


def _headers_of(t) -> list[str]:
    return [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]


def _shop_name(db) -> str:
    s = db.shop()
    return s["name"] if s else "CopyDesk"


# ====================================================================== Govt jobs
AUTO_FORM_BYTES = 3_000_000   # larger forms are downloaded only when asked for


class JobsScreen(QWidget):
    """Jobs, results, admit cards, admissions, scholarships and notices from Mehrzad Technologies.
    The list comes from the server (no app update needed) and is kept on this PC for offline use."""

    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.client = CloudClient()
        self.jobs: list[dict] = []
        self.filled_copy = None
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("Govt jobs and forms", "SPSC, PPSC and CopyDesk · checks every 30 minutes while the app is open."), 1, 360)
        self.updating = False
        self.failures = []
        self.when = T.label("", "Muted")
        top.addWidget(self.when)
        top.addWidget(T.button("Refresh", "", self.refresh_online))
        root.addLayout(top)
        bar = WrapRow()
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search post, department, city…")
        self.q.textChanged.connect(self._fill)
        self.kind = QComboBox()
        self.kind.addItem("All types", "")
        for k, v in CT.KINDS.items():
            self.kind.addItem(v, k)
        self.kind.currentIndexChanged.connect(self._fill)
        self.prov = QComboBox()
        self.prov.addItem("All provinces", "")
        self.prov.currentIndexChanged.connect(self._fill)
        self.soon = QCheckBox("Closing in 7 days")
        self.soon.toggled.connect(self._fill)
        bar.addWidget(self.q, 1, 220)
        bar.addWidget(self.kind)
        bar.addWidget(self.prov)
        self.source = QComboBox()
        self.source.addItem("All sources", "")
        for name in (*RC.SOURCES, "CopyDesk"):
            self.source.addItem(name, name)
        self.source.currentIndexChanged.connect(self._fill)
        bar.addWidget(self.source)
        self.closed = QCheckBox("Include closed")
        self.closed.toggled.connect(self._fill)
        bar.addWidget(self.soon)
        bar.addWidget(self.closed)
        root.addLayout(bar)
        split = QSplitter()
        self.table = _table(["Source", "Post", "Last date", "Days left"], 1)
        self.table.setWordWrap(False)
        self.table.itemSelectionChanged.connect(self._show)
        split.addWidget(self.table)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 0, 0, 0)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(False)
        rl.addWidget(self.detail, 1)
        self.files = QListWidget()
        self.files.setMaximumHeight(86)
        rl.addWidget(T.label("Forms and adverts", "Muted"))
        rl.addWidget(self.files)
        b1 = WrapRow()
        b1.addWidget(T.button("Open", "", self._open_file))
        self.edit_btn = T.button("Fill / edit copy", "primary", self._edit_file)
        self.edit_btn.setEnabled(False)
        b1.addWidget(self.edit_btn)
        b1.addWidget(T.button("Print…", "", self._to_inbox, "Check pages and price in the Print inbox"))
        b1.addWidget(T.button("Download…", "", self._save_as))
        rl.addLayout(b1)
        b2 = WrapRow()
        b2.addWidget(T.button("Checklist", "", self._checklist, "Documents, photo sizes, attested copies and fee for this post"))
        b2.addWidget(T.button("Official page", "ghost", self._official))
        b2.addWidget(T.button("Copy for WhatsApp", "ghost", self._copy_text, "Copies the post's details to send to a customer"))
        b2.addWidget(T.button("Send on WhatsApp…", "ghost", self._send_wa))
        rl.addLayout(b2)
        rl.addWidget(T.label("Always check the official advert before applying; the department's notice is final.", "Muted", wrap=True))
        split.addWidget(right)
        self.preview = DocPreview("Pick a form to see it here", 360)
        pw = QWidget()
        pl = QVBoxLayout(pw)
        pl.setContentsMargins(8, 0, 0, 0)
        pl.addWidget(T.label("Preview", "H2"))
        pl.addWidget(self.preview, 1)
        split.addWidget(pw)
        split.setSizes([540, 400, 340])
        self.files.currentItemChanged.connect(lambda *_: self._show_form())
        self.fetch = QTimer(self)
        self.fetch.setSingleShot(True)
        self.fetch.timeout.connect(self._fetch_form)
        root.addWidget(split, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_online)
        self._load_cache()
        if config.cloud_url() == config.CLOUD_URL:
            self.timer.start(30 * 60 * 1000)
            QTimer.singleShot(6000, self._refresh_due)

    def _refresh_due(self):
        data = self.ctx.db.get(RC.CACHE, {})
        if any(not data.get(k) or (datetime.now() - datetime.fromisoformat(data[k]["at"])).total_seconds() >= 1800
               for k in RC.SOURCES):
            self.refresh_online()

    def showEvent(self, e):
        super().showEvent(e)
        self._load_cache()
        if config.cloud_url() == config.CLOUD_URL:
            self._refresh_due()

    def _load_cache(self):
        c = CT.cached(self.ctx.db)
        data = self.ctx.db.get(RC.CACHE, {})
        self.jobs = list(c.get("jobs", []))
        times = {"CopyDesk": c.get("at")}
        for source in RC.SOURCES:
            snapshot = data.get(source, {})
            times[source] = snapshot.get("at")
            self.jobs.extend(snapshot.get("jobs", []))
        today = date.today().isoformat()
        self.jobs.sort(key=lambda j: (bool(j.get("last_date") and j["last_date"] < today),
                                      j.get("kind") == "form", j.get("last_date") or "9999"))
        keep = self.prov.currentData()
        self.prov.blockSignals(True)
        self.prov.clear()
        self.prov.addItem("All provinces", "")
        provinces = set(c.get("provinces", [])) | {j.get("province") for j in self.jobs}
        for province in sorted(p for p in provinces if p and p != "All Pakistan"):
            self.prov.addItem(province, province)
        self.prov.setCurrentIndex(max(0, self.prov.findData(keep)))
        self.prov.blockSignals(False)
        stamp = max((t for t in times.values() if t), default="")
        status = "Updated " + stamp[:16].replace("T", " ") if stamp else "Not loaded yet"
        if self.failures:
            status = "Unavailable · " + ", ".join(self.failures) + " (saved list if available)"
        self.when.setText("Updating…" if self.updating else status)
        self.when.setToolTip("\n".join(f"{name} · {(at or 'Never')[:16].replace('T',' ')}" for name, at in times.items()))
        self._fill()

    def refresh_online(self):
        if self.updating:
            return
        self.updating = True
        self.when.setText("Updating…")
        previous = self.ctx.db.get(RC.CACHE, {})
        client = self.client

        def fetch():
            snapshots, failed = RC.fetch(previous)
            try:
                cloud = client.call("GET", "/v1/jobs")
            except CloudError:
                cloud = None
                failed.append("CopyDesk")
            return snapshots, failed, cloud

        def done(res, err):
            self.updating = False
            if err:
                self.failures = list(RC.SOURCES) + ["CopyDesk"]
            else:
                snapshots, self.failures, cloud = res
                self.ctx.db.set(RC.CACHE, snapshots)
                if cloud is not None:
                    CT.store_feed(self.ctx.db, cloud)
            if self.filled_copy is None:
                self._load_cache()
            else:
                self.when.setText("Refresh finished. Reopen this screen to see the list.")
        run_bg(self, fetch, done)

    def _match(self, j) -> bool:
        q = self.q.text().strip().lower()
        if self.kind.currentData() and j.get("kind") != self.kind.currentData():
            return False
        p = self.prov.currentData()
        if p and j.get("province") not in (p, "All Pakistan"):
            return False
        if self.source.currentData() and self.source.currentData() != j.get("source", "CopyDesk"):
            return False
        days = (date.fromisoformat(j["last_date"]) - date.today()).days if j.get("last_date") else None
        if days is not None and days < 0 and not self.closed.isChecked():
            return False
        if self.soon.isChecked() and (days is None or not 0 <= days <= 7 or j.get("kind") in ("result", "notice", "admit_card")):
            return False
        if q:
            hay = " ".join(str(j.get(k) or "") for k in ("title", "department", "test_body", "province", "district", "qualification", "source", "how_to_apply")).lower()
            return q in hay
        return True

    def _fill(self):
        selected = (self._job() or {}).get("id")
        self.table.blockSignals(True)
        self.table.setCurrentCell(-1, -1)
        self.table.setRowCount(0)
        today = date.today()
        index = -1
        for j in self.jobs:
            if not self._match(j):
                continue
            days = ""
            if j.get("last_date"):
                left = (date.fromisoformat(j["last_date"]) - today).days
                days = "Closed" if left < 0 else str(left) if left else "Today"
            title = ("NEW · " if j.get("is_new") else "") + j.get("title", "")
            _row(self.table, [j.get("source", "CopyDesk"), title, j.get("last_date") or "", days], j)
            self.table.item(self.table.rowCount() - 1, 1).setToolTip(title)
            if j.get("id") == selected:
                index = self.table.rowCount() - 1
        self.table.blockSignals(False)
        self.detail.setPlainText("Pick a post to see its details." if self.table.rowCount() else
                                 "No matches. Try another filter or include closed posts.")
        self.files.clear()
        if index >= 0:
            self.table.selectRow(index)

    def _job(self) -> dict | None:
        item = self.table.item(self.table.currentRow(), 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _show(self):
        j = self._job()
        self.files.clear()
        if not j:
            return
        esc = lambda s: (str(s or "")).replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>")  # noqa: E731
        rows = [("Type", CT.KINDS.get(j.get("kind"))), ("Department", j.get("department")), ("Test by", j.get("test_body")),
                ("Where", ", ".join(x for x in (j.get("district"), j.get("province")) if x)), ("Posts", j.get("posts")),
                ("Last date", j.get("last_date")), ("Who can apply", j.get("qualification")), ("Age", j.get("age_limit")),
                ("Fee", j.get("fee")), ("How to apply", j.get("how_to_apply"))]
        html = f"<h3>{esc(j.get('title'))}</h3><table cellpadding=3>" + "".join(
            f"<tr><td style='color:#667'>{k}</td><td>{esc(v)}</td></tr>" for k, v in rows if v) + "</table>"
        if j.get("last_date") and j["last_date"] < date.today().isoformat():
            html = "<b>Closed · for reference only</b>" + html
        if not j.get("files"):
            html += "<p>No form attached. Check the official page.</p>"
        self.detail.setHtml(html)
        for f in j.get("files", []):
            it = QListWidgetItem(self._form_name(f))
            it.setData(Qt.ItemDataRole.UserRole, f)
            self.files.addItem(it)
        if self.files.count():
            self.files.setCurrentRow(0)

    @staticmethod
    def _form_name(f: dict) -> str:
        size = f" ({max(1, f['size'] // 1024)} KB)" if f.get("size") else ""
        return (f"{f.get('label', 'Form')}: {f.get('name')}{size}"
                + ("  ✓ on this PC" if CT.ready(f) else ""))

    def _show_form(self):
        """The picked form: at once when it is on this PC, else after a short wait so that moving through
        the list doesn't download every form."""
        self.fetch.stop()
        self.filled_copy = None
        self.edit_btn.setEnabled(False)
        it = self.files.currentItem()
        if not it:
            self.preview.clear()
            return
        f = it.data(Qt.ItemDataRole.UserRole)
        copy = it.data(Qt.ItemDataRole.UserRole + 1)
        if copy:
            self.filled_copy = Path(copy)
            self.preview.show_file(self.filled_copy)
            return
        self.edit_btn.setEnabled(f.get("label") != "Advert" and CT.local_file(f).suffix.lower() in (".docx", ".pdf"))
        if CT.ready(f):
            self.preview.show_file(CT.local_file(f))
        elif f.get("official_pdf") or f.get("size", 0) > AUTO_FORM_BYTES:
            self.preview.clear("Choose Open to preview, or Download to save a copy.")
        else:
            self.preview.clear("Downloading the form…")
            self.fetch.start(700)

    def _fetch_form(self):
        it = self.files.currentItem()
        if not it:
            return
        f = it.data(Qt.ItemDataRole.UserRole)

        def done(path, err):
            now = self.files.currentItem()
            if now is None or now.data(Qt.ItemDataRole.UserRole) != f:
                return
            if err:
                self.preview.clear("The form could not be downloaded. Check the internet and try again.")
                return
            now.setText(self._form_name(f))
            self.preview.show_file(path)
        run_bg(self, lambda: CT.download(self.client, f), done)

    def _with_file(self, then):
        it = self.files.currentItem()
        if not it:
            T.warn(self, "This post has no form file. Use Official page.")
            return
        f = it.data(Qt.ItemDataRole.UserRole)
        if self.filled_copy:
            if self.filled_copy.exists():
                then(self.filled_copy)
            else:
                T.warn(self, "The filled copy is no longer available.")
            return
        if CT.ready(f):
            then(CT.local_file(f))
            return
        self.fetch.stop()
        self.preview.clear("Downloading…")

        def done(path, err):
            now = self.files.currentItem()
            if not now or now.data(Qt.ItemDataRole.UserRole) != f or not self.isVisible():
                return
            if err:
                self.preview.clear("Download failed. Check the official page.")
                T.warn(self, "The form could not be downloaded. Check the internet and try again." if isinstance(err, OSError) else str(err))
                return
            now.setText(self._form_name(f))
            then(path)
        run_bg(self, lambda: CT.download(self.client, f), done)

    def _open_file(self):
        self._with_file(self.preview.show_file)

    def _edit_file(self):
        def edit(path):
            try:
                from .templates_screen import DocEditor
                from ...modules.templates import FillOptions
                from ..job_form import JobFormDialog
                original = self._job()["id"]
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                if path.suffix.lower() == ".pdf":
                    editor = JobFormDialog(path, self)
                    if not editor.exec():
                        return
                    dest = self.ctx.token_folder() / f"Filled form {stamp}.pdf"
                    dest.write_bytes(editor.result_pdf)
                    self.ctx.register(dest, "form")
                else:
                    dest = self.ctx.token_folder() / f"Job form {stamp}.docx"
                    shutil.copyfile(path, dest)
                    if not DocEditor(self.ctx, dest, FillOptions(), self).exec():
                        return
                    dest = dest.with_name(dest.stem + " (edited).docx")
                if (self._job() or {}).get("id") == original:
                    item = QListWidgetItem(dest.name)
                    item.setData(Qt.ItemDataRole.UserRole + 1, str(dest))
                    self.files.addItem(item)
                    self.files.setCurrentItem(item)
                if T.ask(self, f"Saved {dest.name} in the token folder. Open this filled copy in Print inbox?"):
                    self.go("print_inbox", path=dest)
            except Exception as e:
                T.warn(self, f"Could not edit this form. {e}")
        self._with_file(edit)

    def _to_inbox(self):
        self._with_file(lambda path: self.go("print_inbox", path=path))

    def _save_as(self):
        def save(p: Path):
            out, _ = QFileDialog.getSaveFileName(self, "Save form as", str(Path.home() / "Documents" / p.name.split("_", 1)[-1]))
            if out:
                try:
                    shutil.copyfile(p, out)
                except OSError as e:
                    T.warn(self, f"Cannot save this file. {e}")
        self._with_file(save)

    def _checklist(self):
        j = self._job()
        if j and j.get("last_date") and j["last_date"] < date.today().isoformat():
            T.info(self, "This advert has closed. Its checklist is no longer available.")
        elif j and j.get("kind") in ("job", "admission", "scholarship"):
            self.go("checklists", advert=f"ad:{j['id']}")
        elif j:
            T.info(self, "Only jobs, admissions and scholarships have a checklist.")

    def _official(self):
        j = self._job()
        if j and QUrl(j.get("official_url") or "").scheme() in ("http", "https"):
            QDesktopServices.openUrl(QUrl(j["official_url"]))
        elif j:
            T.info(self, "This post has no official link.")

    def _copy_text(self):
        j = self._job()
        if j:
            QGuiApplication.clipboard().setText(CT.share_text(j))
            self.when.setText("Copied. Paste it in WhatsApp.")

    def _send_wa(self):
        j = self._job()
        if not j:
            return
        num = _ask_number(self, "Send this post on WhatsApp")
        if num is not None:
            WA.open_chat(num, CT.share_text(j))


def _ask_number(parent, title: str) -> str | None:
    d = QDialog(parent)
    d.setWindowTitle(title)
    f = QFormLayout(d)
    e = QLineEdit()
    e.setPlaceholderText("0300 1234567")
    f.addRow("WhatsApp number", e)
    bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    bb.accepted.connect(d.accept)
    bb.rejected.connect(d.reject)
    f.addRow(bb)
    if not d.exec():
        return None
    n = WA.norm_number(e.text())
    if not n:
        T.warn(parent, "Type a mobile number like 0300 1234567.")
        return None
    return n


# ====================================================================== Shop today (all PCs)
class ShopTodayScreen(QWidget):
    """Every job of the shop today from all its PCs, through the CopyDesk cloud."""

    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.client = CloudClient()
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("Shop today (all PCs)", "Jobs and money from every PC of this shop. Each PC sends its "
                                    "jobs every few minutes when online; scans and ID images never leave the PC."), 1, 420)
        self.when = T.label("", "Muted")
        top.addWidget(self.when)
        top.addWidget(T.button("Refresh", "", self.refresh))
        top.addWidget(T.button("Save as…", "", self._export))
        root.addLayout(top)
        self.pcs = _table(["PC", "Tokens", "Billed", "Cash", "Digital", "New udhaar", "Pages", "Last update"], 0)
        self.pcs.setMaximumHeight(190)
        root.addWidget(self.pcs)
        self.tokens = _table(["Time", "PC", "Token", "Services", "Pages", "Total", "Paid", "Paid by", "Status"], 3)
        root.addWidget(self.tokens, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, e):
        self.refresh()
        self.timer.start(60_000)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def refresh(self):
        key = self.ctx.db.get(K_DEVICE_KEY)
        if not key:
            self.when.setText("This PC isn't linked to the cloud yet (it links at its licence check-in).")
            return
        self.when.setText("Updating…")
        # send this PC's own jobs first so they show at once
        self.ctx.start_cloud_sync()

        def done(d, err):
            if err:
                self.when.setText("Offline: other PCs' jobs show when the internet is back." if isinstance(err, Offline) else str(err))
                return
            self.pcs.setRowCount(0)
            for p in d.get("pcs", []):
                _row(self.pcs, [p["name"] + ("  (this PC)" if p.get("this_pc") else ""), p["jobs"], C.money(p["billed"]), C.money(p["cash_in"]),
                                C.money(p["digital_in"]), C.money(p["new_udhaar"]), p.get("pages", 0), (p.get("updated_at") or "")[11:16]])
            self.tokens.setRowCount(0)
            for t in d.get("tokens", []):
                _row(self.tokens, [t["time"], t["pc_name"] or "?", t["token_no"], t["services"], t.get("pages", 0), C.money(t["total"]),
                                   C.money(t["paid"]), {"cash": "Cash", "digital": "Digital", "udhaar": "Udhaar", "mixed": "Mixed"}.get(t.get("pay"), ""),
                                   t["status"]])
            self.when.setText(f"Updated {datetime.now():%H:%M}")
        run_bg(self, lambda: self.client.shop_day(key, date.today().isoformat()), done)

    def _export(self):
        if self.tokens.rowCount() == 0:
            T.warn(self, "Nothing to save yet.")
            return
        EX.ask_and_save_table(self, f"{_shop_name(self.ctx.db)}: all PCs {date.today()}", _headers_of(self.tokens), _rows_of(self.tokens),
                              default_name=f"shop-today-{date.today()}.xlsx")


# ====================================================================== ID batch
class IdBatchScreen(QWidget):
    """Several customers' ID cards at once (phone batch, or several cards in one scan), each with its copies."""

    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.batch = B.IdBatch()
        self._filling = False
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("ID batch", "Many customers at once: on the phone choose ID batch and scan each "
                                    "customer's front and back, or put several cards on the scanner glass. Each card is cut to "
                                    "true size with the background removed; each customer gets a token and their copies."), 1, 420)
        top.addWidget(T.button("Open scan or photos…", "", self._open_scan, "One scan with several cards, or photos of cards"))
        root.addLayout(top)
        self.table = _table(["#", "Customer", "Front", "Back", "Copies", "Status"], 1)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        body = WrapRow(spacing=14, fill=True)
        body.addWidget(self.table, 1, 560)
        pc, pl = T.card(title="Preview", sub="A4 at print scale")
        self.preview = DocPreview("Pick a customer to see their cards on the page", 360)
        pl.addWidget(self.preview, 1)
        body.addWidget(pc, 0, 330)
        root.addLayout(body, 1)
        row = WrapRow()
        row.addWidget(T.label("Copies for the selected customer", "Muted"))
        self.copies = QSpinBox()
        self.copies.setRange(1, 50)
        self.copies.valueChanged.connect(self._set_copies)
        row.addWidget(self.copies)
        self.mode = QComboBox()
        self.mode.addItem("Front and back on one side", "same_page")
        self.mode.addItem("Double-sided (back behind front)", "duplex")
        self.mode.currentIndexChanged.connect(lambda _: self._show())
        row.addWidget(self.mode)
        row.addStretch(1)
        row.addWidget(T.button("Remove", "ghost", self._remove))
        row.addWidget(T.button("Preview", "", self._preview))
        row.addWidget(T.button("Make tokens and print all", "primary", self._print_all))
        root.addLayout(row)
        self.status = T.label("", "Muted", wrap=True)
        root.addWidget(self.status)
        self.shown = None   # the customer in the preview
        self.table.itemSelectionChanged.connect(self._picked)

    def receive_photo(self, path: str, side: str, device: str, batch: str, no: int, copies: int, name: str):
        try:
            c = self.batch.add_photo(Path(path), side, batch, no, copies, name)
        except Exception as e:  # noqa: BLE001
            self.status.setText(f"A photo could not be read: {e}")
            return
        self.status.setText(f"{c.label}: {side} received from {device}.")
        self._fill(c)

    def _picked(self):
        c = self._cur()
        if c:
            self.copies.setValue(c.copies)
        if self._filling:
            return
        self._show()

    def _show(self):
        """The selected customer's sheets, exactly as they print."""
        c = self._cur()
        if not c or not c.ready:
            self.shown = None
            self.preview.clear("Waiting for the front" if c else None)
            return
        prof = self.ctx.db.printer_profile(self.ctx.db.get("default_printer") or "")
        lay = B.sheets(c, self._sides(prof), prof["offset_x_mm"], prof["offset_y_mm"])
        page = self.preview.index if self.shown is c else 0
        self.shown = c
        front, back = c.front_img, c.back_img
        self.preview.show_pages(len(lay.pages), lambda i: preview_image(lay, front, back, i, 6.0), page)

    def _fill(self, pick=None):
        """pick: the customer to select, else the same one as before."""
        pick = pick or self._cur()
        self._filling = True
        self.table.setRowCount(0)
        for c in self.batch.list():
            st = "Printed" if c.printed else ("Ready" if c.ready else "Waiting for the front")
            if c.ready and not c.found:
                st += " (edges not found: check the preview)"
            _row(self.table, [c.no, c.label, "✓" if c.front_img is not None else "", "✓" if c.back_img is not None else "", c.copies, st], c)
        rows = [self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) for r in range(self.table.rowCount())]
        if rows:
            self.table.selectRow(next((r for r, c in enumerate(rows) if c is pick), 0))
        self._filling = False
        self._show()

    def _cur(self):
        r = self.table.currentRow()
        return self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) if r >= 0 else None

    def _set_copies(self, v):
        c = self._cur()
        if c and c.copies != v:
            c.copies = v
            self._fill()

    def _remove(self):
        c = self._cur()
        if c:
            self.batch.remove(c)
            self._fill()

    def _open_scan(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Open scan or photos of cards", str(Path.home()), "Pictures (*.jpg *.jpeg *.png *.bmp *.tif *.tiff)")
        n = 0
        for p in paths:
            try:
                n += len(self.batch.add_scan(Path(p), self.copies.value()))
            except Exception as e:  # noqa: BLE001
                T.warn(self, f"{Path(p).name}: {e}")
        self.status.setText(f"Found {n} card(s)." if n else "No cards found. Put the cards apart on a dark sheet and scan again.")
        self._fill()

    def _render(self, c) -> Path:
        out_dir = self.ctx.token_folder() if self.ctx.job_id else config.workspace_dir() / "id-batch"
        prof = self.ctx.db.printer_profile(self.ctx.db.get("default_printer") or "")
        mode = self._sides(prof)
        return B.render(c, Path(out_dir), mode, "", prof["offset_x_mm"], prof["offset_y_mm"])

    def _sides(self, prof) -> str:
        """One side, or two sides the way the shop's printer does them."""
        if self.mode.currentData() == "same_page":
            return "same_page"
        name = prof["printer_name"]
        return prof["duplex_mode"] if not name or printers.can_duplex(name) else "manual_flip"

    def _preview(self):
        c = self._cur()
        if not c or not c.ready:
            T.warn(self, "Pick a customer whose card has arrived.")
            return
        self.preview.bigger()

    def _print_all(self):
        todo = [c for c in self.batch.list() if c.ready and not c.printed]
        if not todo:
            T.warn(self, "No cards waiting to print.")
            return
        printer = self.ctx.db.get("default_printer") or ""
        done = 0
        for c in todo:
            try:
                job = C.new_job(self.ctx.db, self.ctx.staff_id)
                C.add_item(self.ctx.db, job, "id_copy", c.copies, f"ID card copy × {c.copies} ({c.label})", source="batch")
                c.job_id = job
                self.ctx.set_job(job)
                pdf = self._render(c)
                self.ctx.register(pdf, "id_scan")
                mode = self._sides(self.ctx.db.printer_profile(printer))
                if mode == "same_page" or c.back_img is None:
                    printers.print_pdf(pdf, printer, False, "none", 1, count=c.copies)
                elif not print_two_sided(self, pdf, printer, False, mode, count=c.copies):
                    T.warn(self, f"{c.label}: stopped before the second side. The PDF is saved in the token folder.")
                    break
                c.printed = True
                done += 1
            except printers.PrintError as e:
                T.warn(self, f"{c.label}: {e}\nThe PDF is saved in the token folder.")
                break
            except C.CounterError as e:
                T.warn(self, str(e))
                break
        self.ctx.jobs_updated.emit()
        self.status.setText(f"Printed {done} customer(s); each has its own token on the Counter.")
        self._fill()


# ====================================================================== Customer forms service
class CustomerFormsScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.addWidget(T.page_header("Customer forms service", "Keep a regular customer's details, with their OK, to fill "
                                     "NADRA, domicile, character certificate, admission and job forms faster. Kept on this PC "
                                     "only (not in the cloud, not on other PCs), deleted after 90 days unused."))
        self.off = T.label("", "Muted", wrap=True)
        root.addWidget(self.off)
        bar = WrapRow()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, mobile or CNIC")
        self.search.textChanged.connect(self.refresh)
        bar.addWidget(self.search, 1, 220)
        bar.addWidget(T.button("＋  New customer", "primary", lambda: self._edit(None)))
        bar.addWidget(T.button("Edit", "", lambda: self._edit(self._cur())))
        bar.addWidget(T.button("Delete", "danger", self._delete))
        root.addLayout(bar)
        split = QSplitter()
        self.table = _table(["Name", "Father / husband", "CNIC", "Mobile", "Last used"], 0)
        self.table.itemSelectionChanged.connect(self._show)
        split.addWidget(self.table)
        right = QWidget()
        self.form = QFormLayout(right)
        self.copy_btns = {}
        for k, label in CP.FIELDS:
            row = QHBoxLayout()
            v = QLabel("")
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            b = T.button("Copy", "ghost", lambda _=False, key=k: self._copy(key), "Copy, then paste it into the online form")
            row.addWidget(v, 1)
            row.addWidget(b)
            self.copy_btns[k] = v
            self.form.addRow(label, row)
        split.addWidget(right)
        split.setSizes([560, 460])
        root.addWidget(split, 1)
        self._rows = {}

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def refresh(self):
        on = CP.enabled(self.ctx.db)
        self.off.setText("" if on else "This service is off. The owner can switch it on in Settings > Shop > Customer forms service.")
        self.table.setRowCount(0)
        if not on:
            return
        for r in CP.search(self.ctx.db, self.search.text()):
            _row(self.table, [r["name"], r["father_name"], CP.masked(r["cnic"]), r["phone"], r["last_used"][:10]], r["id"])
            self._rows[r["id"]] = r

    def _cur(self):
        r = self.table.currentRow()
        return self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) if r >= 0 else None

    def _show(self):
        pid = self._cur()
        r = self._rows.get(pid)
        for k, _ in CP.FIELDS:
            self.copy_btns[k].setText((CP.masked(r[k]) if k == "cnic" else r[k]) if r else "")

    def _copy(self, key):
        pid = self._cur()
        r = self._rows.get(pid)
        if r:
            QGuiApplication.clipboard().setText(r[key] or "")
            CP.touch(self.ctx.db, pid)

    def _edit(self, pid):
        if not CP.enabled(self.ctx.db):
            T.warn(self, "The owner can switch this service on in Settings > Shop.")
            return
        r = self._rows.get(pid) if pid else None
        d = QDialog(self)
        d.setWindowTitle("Customer details")
        f = QFormLayout(d)
        edits = {}
        for k, label in CP.FIELDS:
            e = QLineEdit(r[k] if r else "")
            if k == "cnic":
                e.setPlaceholderText("12345-1234567-1")
            if k == "dob":
                e.setPlaceholderText("dd-mm-yyyy")
            edits[k] = e
            f.addRow(label, e)
        ok = QCheckBox("The customer agreed to keep these details on this PC for their forms")
        f.addRow(ok)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if not d.exec():
            return
        try:
            CP.save(self.ctx.db, {k: e.text() for k, e in edits.items()}, ok.isChecked(), self.ctx.staff_id, pid)
        except CP.ProfileError as e:
            T.warn(self, str(e))
        self.refresh()

    def _delete(self):
        pid = self._cur()
        if pid and T.ask(self, "Delete this customer's saved details from this PC?"):
            CP.delete(self.ctx.db, pid, self.ctx.staff_id)
            self.refresh()


# ====================================================================== Stock
class StockScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        top = WrapRow()
        top.addWidget(T.page_header("Stock", "Count what you have after buying (for example 4 reams). CopyDesk counts down "
                                    "from the jobs billed and warns when an item runs low; the owner's phone sees it too."), 1, 420)
        top.addWidget(T.button("Save as…", "", self._export))
        root.addLayout(top)
        self.table = _table(["Item", "Left", "Used since count", "Counted", "Warn at", "Status"], 0)
        root.addWidget(self.table, 1)
        row = WrapRow()
        row.addWidget(T.button("Count now…", "primary", self._count))
        row.addWidget(T.button("Edit item…", "", lambda: self._edit(self._cur())))
        row.addWidget(T.button("Add item…", "", lambda: self._edit(None)))
        row.addStretch(1)
        root.addLayout(row)

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def refresh(self):
        self.table.setRowCount(0)
        for x in ST.lines(self.ctx.db, active_only=False):
            active = bool(self.ctx.db.val("SELECT active FROM stock_item WHERE id=?", (x.id,), 0))
            status = "Not counted yet" if not active else ("⚠ Low: buy more" if x.low else "OK")
            _row(self.table, [x.name, x.left_text() if active else "—", f"{x.used:.1f} {x.unit}", f"{x.counted:g} {x.unit} on {x.counted_at[:10]}",
                              f"{x.alert_at:g} {x.unit}", status], x)

    def _cur(self):
        r = self.table.currentRow()
        return self.table.item(r, 0).data(Qt.ItemDataRole.UserRole) if r >= 0 else None

    def _count(self):
        x = self._cur()
        if not x:
            T.warn(self, "Pick an item first.")
            return
        d = QDialog(self)
        d.setWindowTitle(f"Count {x.name}")
        f = QFormLayout(d)
        q = QDoubleSpinBox()
        q.setRange(0, 100000)
        q.setDecimals(1)
        q.setValue(max(0.0, round(x.left, 1)))
        f.addRow(f"How many {x.unit} are there now?", q)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if d.exec():
            ST.count(self.ctx.db, x.id, q.value())
            self.refresh()

    def _edit(self, x):
        d = QDialog(self)
        d.setWindowTitle("Stock item")
        f = QFormLayout(d)
        name = QLineEdit(x.name if x else "")
        unit = QLineEdit(x.unit if x else "pack")
        per = QDoubleSpinBox()
        per.setRange(1, 100000)
        per.setValue(x.per_unit if x else 100)
        uses = QLineEdit(",".join(x.uses) if x else "")
        uses.setToolTip("Rate-list codes that use this item, for example bw_copy,bw_print")
        alert = QDoubleSpinBox()
        alert.setRange(0, 1000)
        alert.setDecimals(1)
        alert.setValue(x.alert_at if x else 1)
        f.addRow("Name", name)
        f.addRow("Unit", unit)
        f.addRow("Pages or pieces in one unit", per)
        f.addRow("Used by (rate-list codes)", uses)
        f.addRow("Warn when left is at most", alert)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if d.exec():
            try:
                ST.save(self.ctx.db, x.id if x else None, name.text(), unit.text(), per.value(), uses.text(), alert.value())
            except ValueError as e:
                T.warn(self, str(e))
            self.refresh()

    def _export(self):
        EX.ask_and_save_table(self, f"{_shop_name(self.ctx.db)}: stock {date.today()}", _headers_of(self.table), _rows_of(self.table),
                              default_name=f"stock-{date.today()}.xlsx")
