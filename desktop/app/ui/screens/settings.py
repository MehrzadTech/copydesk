"""Settings (owner): shop, prices, staff, devices and printers, privacy, backup, licence, audit log."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QGroupBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
                               QInputDialog, QLineEdit, QListWidget, QPlainTextEdit, QSpinBox, QTableWidget,
                               QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from ... import config
from ...devices import printers, scanner
from ...licence import licence as LIC
from ...storage import backup as B
from ...storage import workspace as ws
from ...storage.db import valid_pin_format
from ...sync import cloud as CL
from ...sync import packs
from .. import theme as T
from ..responsive import PageScroll, WrapRow

AREA = [("urban", "Urban (city, volume shop)"), ("town", "Small town"), ("village", "Village point")]
from ...i18n import LANGUAGES as LANGS


class SettingsScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.addWidget(T.page_header("Settings", "Owner only. Changes are written to the audit log."))
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.tabs.addTab(PageScroll(self._shop_tab()), "Shop")
        self.tabs.addTab(PageScroll(self._prices_tab()), "Prices")
        self.tabs.addTab(PageScroll(self._staff_tab()), "Staff and PINs")
        self.tabs.addTab(PageScroll(self._devices_tab()), "Devices and printers")
        self.tabs.addTab(PageScroll(self._privacy_tab()), "Privacy")
        self.tabs.addTab(PageScroll(self._backup_tab()), "Backup")
        self.tabs.addTab(PageScroll(self._licence_tab()), "Licence and updates")
        self.tabs.addTab(PageScroll(self._audit_tab()), "Audit log")
        self.tabs.currentChanged.connect(lambda _: self.refresh())

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)

    def _audit(self, what: str):
        self.ctx.db.audit("settings_change", self.ctx.staff_id, what)

    # ------------------------------------------------------------------ shop
    def _shop_tab(self):
        w = QWidget()
        f = QFormLayout(w)
        self.s_name, self.s_city = QLineEdit(), QLineEdit()
        self.s_area, self.s_lang = QComboBox(), QComboBox()
        for k, v in AREA:
            self.s_area.addItem(v, k)
        for k, v in LANGS:
            self.s_lang.addItem(v, k)
        f.addRow("Shop name", self.s_name)
        f.addRow("City / area", self.s_city)
        f.addRow("Area type", self.s_area)
        f.addRow("Screen language", self.s_lang)
        self.s_main = T.label("", "Muted", wrap=True)
        f.addRow(self.s_main)
        self.s_copier = QCheckBox("Photocopy machine buttons on the counter (+1, +5, +10 copies)")
        self.s_exp = QCheckBox("Expenses and profit page (this PC, owner only)")
        f.addRow(self.s_copier)
        f.addRow(self.s_exp)
        row = WrapRow()
        row.addWidget(T.button("Save", "primary", self._save_shop))
        row.addWidget(T.button("Reset prices to area defaults", "", self._reset_prices))
        row.addStretch(1)
        f.addRow(row)
        f.addRow(T.label("The screen language is for this PC. CopyDesk restarts its screens in the new language.",
                         "Muted", wrap=True))
        return w

    def _save_shop(self):
        from ... import i18n  # noqa: PLC0415
        from ...modules import rates as R  # noqa: PLC0415
        db = self.ctx.db
        lang = self.s_lang.currentData()
        changed = lang != i18n.current()
        if R.is_main_pc(db):
            s = db.shop()
            db.save_shop(self.s_name.text().strip() or "My shop", self.s_city.text().strip(),
                         self.s_area.currentData(), {"ru": "ur"}.get(lang, lang) if not s else s["language"])
        db.set(i18n.K_LANG, lang)
        from .shop_tools import K_COPIER, K_EXPENSES  # noqa: PLC0415
        db.set(K_COPIER, self.s_copier.isChecked())
        db.set(K_EXPENSES, self.s_exp.isChecked() and R.is_main_pc(db))
        if hasattr(self.window(), "refresh_nav"):
            self.window().refresh_nav()
        self.ctx.jobs_updated.emit()
        self._audit("shop details")
        if changed:
            i18n.set_language(lang)
            self.ctx.language_changed.emit(lang)
        else:
            T.info(self, "Saved.")

    def _reset_prices(self):
        from ...modules import rates as R  # noqa: PLC0415
        if not R.is_main_pc(self.ctx.db):
            T.warn(self, R.main_pc_note(self.ctx.db))
            return
        if T.ask(self, "Set every price to the default for this area type?"):
            self.ctx.db.seed_prices(self.s_area.currentData(), replace=True)
            self._audit("prices reset to area defaults")
            self.refresh()

    # ------------------------------------------------------------------ prices
    def _prices_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.p_table = QTableWidget(0, 7)
        self.p_table.setHorizontalHeaderLabels(["Code", "Name", "Urdu name", "Unit", "Price (Rs)", "Bulk price",
                                                "Bulk from qty"])
        self.p_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.p_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.p_table.verticalHeader().hide()
        lay.addWidget(self.p_table, 1)
        self._p_trig = self.p_table.editTriggers()
        self.p_note = T.label("", "Muted", wrap=True)
        lay.addWidget(self.p_note)
        row = QHBoxLayout()
        self.p_btns = [T.button("Add service", "", self._add_price),
                       T.button("Add paper rate…", "", self._add_paper_rate, "A different rate for premium, legal or glossy paper"),
                       T.button("Paper types…", "ghost", self._paper_types)]
        for b in self.p_btns:
            row.addWidget(b)
        row.addWidget(T.button("Save list…", "ghost", self._export_prices, "Excel, Word or PDF rate list"))
        row.addStretch(1)
        self.p_save = T.button("Save prices", "primary", self._save_prices)
        row.addWidget(self.p_save)
        lay.addLayout(row)
        return w

    def _add_paper_rate(self):
        from ...modules import rates as R  # noqa: PLC0415
        db = self.ctx.db
        d = QDialog(self)
        d.setWindowTitle("Rate for another paper")
        f = QFormLayout(d)
        svc, pap = QComboBox(), QComboBox()
        for r in db.q("SELECT service_code, label_en FROM price_item WHERE instr(service_code, '.') = 0 AND active=1 ORDER BY label_en"):
            svc.addItem(r["label_en"], r["service_code"])
        for p in R.papers(db):
            if p["code"]:
                pap.addItem(p["name"], p["code"])
        price = QDoubleSpinBox()
        price.setRange(0, 100000)
        price.setDecimals(0)
        price.setPrefix("Rs ")
        f.addRow("Service", svc)
        f.addRow("Paper", pap)
        f.addRow("Rate per page", price)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        f.addRow(bb)
        if not d.exec() or not svc.currentData() or not pap.currentData():
            return
        base = db.one("SELECT * FROM price_item WHERE service_code=?", (svc.currentData(),))
        code = f"{base['service_code']}.{pap.currentData()}"
        db.exec("INSERT INTO price_item(service_code,label_en,label_ur,unit,unit_price) VALUES(?,?,?,?,?) "
                "ON CONFLICT(service_code) DO UPDATE SET unit_price=excluded.unit_price, active=1",
                (code, f"{base['label_en'].split(',')[0]}, {pap.currentText()}", base["label_ur"], base["unit"], price.value()))
        self._audit(f"paper rate {code}")
        self.refresh()

    def _paper_types(self):
        from ...modules import rates as R  # noqa: PLC0415
        cur = "\n".join(p["name"] for p in R.papers(self.ctx.db))
        txt, ok = QInputDialog.getMultiLineText(self, "Paper types", "One paper per line. The first line is your normal paper.", cur)
        if not ok:
            return
        rows = []
        for i, line in enumerate(x.strip() for x in txt.splitlines()):
            if not line:
                continue
            old = next((p for p in R.papers(self.ctx.db) if p["name"] == line), None)
            code = "" if i == 0 else (old["code"] if old and old["code"] else "".join(ch for ch in line.lower() if ch.isalnum())[:20])
            rows.append({"code": code, "name": line})
        R.save_papers(self.ctx.db, rows)
        self._audit("paper types")

    def _export_prices(self):
        from ... import export as X  # noqa: PLC0415
        rows = [[r["label_en"], r["unit"], f"{r['unit_price']:g}", "" if r["bulk_price"] is None else f"{r['bulk_price']:g} from {r['bulk_from_qty']}"]
                for r in self.ctx.db.q("SELECT * FROM price_item WHERE active=1 ORDER BY label_en")]
        X.ask_and_save_table(self, "Rate list", ["Service", "Per", "Rate (Rs)", "Bulk rate"], rows, self.ctx.db.shop()["name"], "Rate list")

    def _add_price(self):
        code, ok = QInputDialog.getText(self, "New service", "Short code (letters, no spaces), e.g. spiral_binding")
        code = (code or "").strip().lower().replace(" ", "_")
        if ok and code:
            self.ctx.db.exec("INSERT OR IGNORE INTO price_item(service_code,label_en,unit,unit_price) VALUES(?,?,?,?)",
                             (code, code.replace("_", " ").title(), "job", 0))
            self.refresh()

    def _save_prices(self):
        t = self.p_table
        try:
            for r in range(t.rowCount()):
                code = t.item(r, 0).text()
                vals = [t.item(r, c).text().strip() if t.item(r, c) else "" for c in range(7)]
                bulk = float(vals[5]) if vals[5] else None
                bfrom = int(float(vals[6])) if vals[6] else None
                unit = vals[3] if vals[3] in ("page", "job", "set", "card", "file") else "job"
                self.ctx.db.exec("UPDATE price_item SET label_en=?, label_ur=?, unit=?, unit_price=?, bulk_price=?, "
                                 "bulk_from_qty=? WHERE service_code=?",
                                 (vals[1], vals[2], unit, float(vals[4] or 0), bulk, bfrom, code))
        except ValueError:
            T.warn(self, "Prices must be numbers.")
            return
        self._audit("prices edited")
        T.info(self, "Prices saved.")

    # ------------------------------------------------------------------ staff
    def _staff_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.st_list = QListWidget()
        lay.addWidget(self.st_list, 1)
        row = WrapRow()
        row.addWidget(T.button("Add operator", "", lambda: self._add_staff("operator")))
        row.addWidget(T.button("Add owner", "", lambda: self._add_staff("owner")))
        row.addWidget(T.button("Change PIN", "", self._change_pin))
        row.addWidget(T.button("Switch off", "danger", self._deactivate))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(T.label("Operators run jobs, take payments and add udhaar. Owners also change prices, staff, "
                              "settings, ledger adjustments and cash close.", "Muted", wrap=True))
        return w

    def _ask_pin(self, who: str) -> str | None:
        pin, ok = QInputDialog.getText(self, "PIN", f"PIN for {who} (optional, 4–6 digits)\nLeave blank for no PIN.", QLineEdit.EchoMode.Password)
        if not ok:
            return None
        if not pin:
            return "" if T.ask(self, "Anyone can sign in as this person. Continue without a PIN?") else None
        pin2, ok = QInputDialog.getText(self, "PIN", "Type the PIN again", QLineEdit.EchoMode.Password)
        if not ok or pin != pin2:
            T.warn(self, "The two PINs do not match.")
            return None
        if not valid_pin_format(pin):
            T.warn(self, "PIN must be 4 to 6 digits.")
            return None
        return pin

    def _add_staff(self, role):
        name, ok = QInputDialog.getText(self, "Add staff", "Name")
        if ok and name.strip():
            pin = self._ask_pin(name)
            if pin is not None:
                self.ctx.db.add_staff(name.strip(), role, pin)
                self._audit(f"staff added: {name} ({role})")
                self.refresh()

    def _sel_staff(self):
        it = self.st_list.currentItem()
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _change_pin(self):
        sid = self._sel_staff()
        if sid:
            pin = self._ask_pin("this person")
            if pin is not None:
                self.ctx.db.set_pin(sid, pin)
                self._audit(f"PIN changed for staff {sid}")
                T.info(self, "PIN changed.")

    def _deactivate(self):
        sid = self._sel_staff()
        if not sid:
            return
        r = self.ctx.db.one("SELECT * FROM staff WHERE id=?", (sid,))
        owners = self.ctx.db.val("SELECT COUNT(*) FROM staff WHERE role='owner' AND active=1", (), 0)
        if r["role"] == "owner" and owners <= 1:
            T.warn(self, "Keep at least one owner.")
            return
        if T.ask(self, f"Switch off {r['name']}? They can no longer sign in."):
            self.ctx.db.exec("UPDATE staff SET active=0 WHERE id=?", (sid,))
            self._audit(f"staff switched off: {r['name']}")
            self.refresh()

    # ------------------------------------------------------------------ devices
    def _devices_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        f = QFormLayout()
        self.d_printer = QComboBox()
        self.d_ticket = QComboBox()
        self.d_bw, self.d_colour = QComboBox(), QComboBox()
        f.addRow("Default printer", self.d_printer)
        f.addRow("B&W printer", self.d_bw)
        f.addRow("Colour printer", self.d_colour)
        f.addRow("Ticket printer", self.d_ticket)
        self.d_scanner = QComboBox()
        self.d_dpi = QComboBox()
        for d in (300, 600):
            self.d_dpi.addItem(f"{d} dpi", d)
        f.addRow("Scanner", self.d_scanner)
        f.addRow("Scan resolution", self.d_dpi)
        lay.addLayout(f)
        lay.addWidget(T.label("Printer profiles (double-sided)", "H2"))
        self.pp = QTableWidget(0, 4)
        self.pp.setHorizontalHeaderLabels(["Printer", "Double-sided", "Back offset X mm", "Back offset Y mm"])
        self.pp.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.pp.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.pp.verticalHeader().hide()
        lay.addWidget(self.pp, 1)
        lay.addWidget(T.label("Print the calibration sheet from ID copy, then enter how far the back cross sits from "
                              "the front cross. Copiers without auto-duplex: choose Manual flip.", "Muted", wrap=True))
        lay.addWidget(T.label("Watched folders (print inbox)", "H2"))
        self.wf = QListWidget()
        self.wf.setMaximumHeight(130)
        lay.addWidget(self.wf)
        row = WrapRow()
        row.addWidget(T.button("Add folder", "", self._add_folder))
        row.addWidget(T.button("Remove folder", "", self._rm_folder))
        row.addStretch(1)
        row.addWidget(T.button("Save devices", "primary", self._save_devices))
        lay.addLayout(row)
        return w

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Folder to watch (e.g. WhatsApp Desktop downloads)")
        if d:
            self.wf.addItem(d)

    def _rm_folder(self):
        for it in self.wf.selectedItems():
            self.wf.takeItem(self.wf.row(it))

    def _save_devices(self):
        db = self.ctx.db
        db.set("default_printer", self.d_printer.currentText())
        db.set("ticket_printer", self.d_ticket.currentText())
        db.set("printer_roles", {"bw": self.d_bw.currentText(), "colour": self.d_colour.currentText()})
        db.set("scanner_id", self.d_scanner.currentData())
        db.set("scan_dpi", self.d_dpi.currentData())
        db.set("watch_folders", [self.wf.item(i).text() for i in range(self.wf.count())])
        for r in range(self.pp.rowCount()):
            name = self.pp.item(r, 0).text()
            mode = self.pp.cellWidget(r, 1).currentData()
            ox = self.pp.cellWidget(r, 2).value()
            oy = self.pp.cellWidget(r, 3).value()
            db.save_printer_profile(name, mode, ox, oy)
        self._audit("devices and printers")
        T.info(self, "Saved.")

    # ------------------------------------------------------------------ privacy
    def _privacy_tab(self):
        w = QWidget()
        f = QFormLayout(w)
        self.pv_hours = QSpinBox()
        self.pv_hours.setRange(config.PURGE_MIN_HOURS, config.PURGE_MAX_HOURS)
        self.pv_hours.setSuffix(" hours")
        f.addRow("Delete working copies after", self.pv_hours)
        f.addRow(T.label("CopyDesk's working copies of scans, photos and PDFs are deleted automatically after 1 to 72 hours.",
                         "Muted", wrap=True))
        self.pv_arch = QCheckBox("Keep each day's jobs in a dated folder on this PC")
        f.addRow(self.pv_arch)
        self.pv_root = QLineEdit()
        self.pv_root.setReadOnly(True)
        rr = QHBoxLayout()
        rr.addWidget(self.pv_root, 1)
        rr.addWidget(T.button("Change…", "ghost", self._pick_root))
        f.addRow("Job folders", rr)
        self.pv_id = QSpinBox()
        self.pv_id.setRange(1, 365)
        self.pv_id.setSuffix(" days")
        f.addRow("Delete ID card copies after", self.pv_id)
        self.pv_other = QSpinBox()
        self.pv_other.setRange(0, 3650)
        self.pv_other.setSuffix(" days")
        self.pv_other.setSpecialValueText("Keep until deleted")
        f.addRow("Delete other job files after", self.pv_other)
        f.addRow(T.label("A job marked Keep files (or saved with a customer) is never deleted by date. Delete files now on a "
                         "job deletes it at once, for a customer who asks. The folder is on D: (or another drive) when the PC "
                         "has one, else on the Desktop.", "Muted", wrap=True))
        self.pv_lock = QSpinBox()
        self.pv_lock.setRange(1, 60)
        self.pv_lock.setSuffix(" minutes")
        f.addRow("Lock the screen when idle for", self.pv_lock)
        row = WrapRow()
        row.addWidget(T.button("Save", "primary", self._save_privacy))
        row.addWidget(T.button("Delete all job files now", "danger", self._purge_all))
        row.addStretch(1)
        f.addRow(row)
        f.addRow(T.label("CopyDesk keeps no CNIC numbers, does no OCR of ID numbers and has no search by ID. "
                         "Every scan, print, export and deletion is logged without the content.", "Muted", wrap=True))
        return w

    def _pick_root(self):
        from ...storage import shopfiles  # noqa: PLC0415
        p = QFileDialog.getExistingDirectory(self, "Folder for job files", self.pv_root.text())
        if p:
            self.ctx.db.set(shopfiles.K_ROOT, p)
            self.pv_root.setText(str(shopfiles.root(self.ctx.db)))

    def _save_privacy(self):
        from ...storage import archive  # noqa: PLC0415
        db = self.ctx.db
        db.set(archive.K_ON, self.pv_arch.isChecked())
        db.set(archive.K_ID_DAYS, self.pv_id.value())
        db.set(archive.K_OTHER_DAYS, self.pv_other.value())
        h = ws.set_purge_hours(self.ctx.db, self.pv_hours.value())
        self.ctx.db.set("lock_minutes", self.pv_lock.value())
        self._audit(f"purge after {h} h, lock after {self.pv_lock.value()} min")
        T.info(self, "Saved.")

    def _purge_all(self):
        if T.ask(self, "Delete every scan, photo and PDF in the job workspace now?"):
            from datetime import datetime, timedelta  # noqa: PLC0415
            n = ws.purge_due(self.ctx.db, datetime.now() + timedelta(days=4))
            T.info(self, f"{n} tracked file(s) deleted.")

    # ------------------------------------------------------------------ backup
    def _backup_tab(self):
        w = QWidget()
        f = QFormLayout(w)
        self.bk_dir = QLineEdit()
        row = QHBoxLayout()
        row.addWidget(self.bk_dir, 1)
        row.addWidget(T.button("Choose…", "", self._pick_backup))
        f.addRow("Backup folder (second drive or USB)", row)
        b = WrapRow()
        b.addWidget(T.button("Save folder", "", self._save_backup_dir))
        b.addWidget(T.button("Back up now", "primary", self._backup_now))
        b.addWidget(T.button("Show recovery code", "", self._show_code))
        b.addWidget(T.button("Restore…", "danger", self._restore))
        b.addStretch(1)
        f.addRow(b)
        self.bk_list = QListWidget()
        f.addRow("Backups", self.bk_list)
        f.addRow(T.label("Backups hold the counter, ledger and settings, encrypted. ID images are never backed up. "
                         "The last 14 are kept. Write the recovery code down: a new PC needs it to restore.",
                         "Muted", wrap=True))
        return w

    def _pick_backup(self):
        d = QFileDialog.getExistingDirectory(self, "Backup folder")
        if d:
            self.bk_dir.setText(d)

    def _save_backup_dir(self):
        self.ctx.db.set("backup_dir", self.bk_dir.text().strip())
        self._audit("backup folder")
        self.refresh()

    def _bdir(self) -> Path:
        return Path(self.ctx.db.get("backup_dir") or config.backups_dir())

    def _backup_now(self):
        try:
            p = B.make_backup(Path(self.ctx.db.path), self._bdir(), B.load_or_create_key())
            self.ctx.db.audit("backup", self.ctx.staff_id, p.name)
            self.ctx.db.set("last_backup", p.name)
            T.info(self, f"Backup saved:\n{p}")
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"Backup failed: {e}")
        self.refresh()

    def _show_code(self):
        code = B.recovery_code(B.load_or_create_key())
        self.ctx.db.audit("settings_change", self.ctx.staff_id, "recovery code shown")
        T.info(self, f"Backup recovery code:\n\n{code}\n\nWrite it down and keep it away from the PC.")

    def _restore(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose a backup", str(self._bdir()), "CopyDesk backup (*.cdbk)")
        if not p:
            return
        code, ok = QInputDialog.getText(self, "Recovery code", "Type the backup recovery code")
        if not ok:
            return
        try:
            key = B.key_from_recovery_code(code)
            B.decrypt_backup(Path(p), key)
        except Exception as e:  # noqa: BLE001
            T.warn(self, str(e))
            return
        if not T.ask(self, "Replace today's counter, ledger and settings with this backup? CopyDesk will close; "
                           "start it again afterwards."):
            return
        pending = config.data_dir() / "restore.pending"
        pending.write_text(f"{p}\n{code}", encoding="utf-8")
        self.ctx.db.audit("restore", self.ctx.staff_id, Path(p).name)
        T.info(self, "Restart CopyDesk to finish the restore.")
        QGuiApplication.quit()

    # ------------------------------------------------------------------ licence
    def _licence_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.lc_state = T.label("", "H2")
        self.lc_detail = T.label("", "Muted", wrap=True)
        lay.addWidget(self.lc_state)
        lay.addWidget(self.lc_detail)
        mc = QHBoxLayout()
        self.lc_machine = T.label("", "Big")
        self.lc_machine.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        mc.addWidget(T.label("Machine code"))
        mc.addWidget(self.lc_machine)
        mc.addWidget(T.button("Copy", "ghost", lambda: QGuiApplication.clipboard().setText(self.ctx.licence.machine)))
        mc.addStretch(1)
        lay.addLayout(mc)
        self.lc_code = QPlainTextEdit()
        self.lc_code.setPlaceholderText("Paste the licence code from WhatsApp (starts with CDL1-)")
        self.lc_code.setMaximumHeight(110)
        lay.addWidget(self.lc_code)
        row = WrapRow()
        row.addWidget(T.button("Activate pasted code", "primary", self._activate_code))
        row.addWidget(T.button("Load licence file…", "", self._activate_file))
        row.addWidget(T.button("Apply update pack…", "", self._apply_pack))
        row.addStretch(1)
        lay.addLayout(row)

        act = QHBoxLayout()
        self.lc_key = QLineEdit()
        self.lc_key.setPlaceholderText("25-character activation key, e.g. ABCDE-FGHJK-MNPQR-STVWX-YZ123")
        self.lc_key.setMaxLength(40)
        act.addWidget(T.label("Activation key"))
        act.addWidget(self.lc_key, 1)
        self.lc_act_btn = T.button("Activate online", "primary", self._activate_online)
        act.addWidget(self.lc_act_btn)
        lay.addLayout(act)

        box = QGroupBox("CopyDesk cloud (only when this PC is online)")
        bl = QVBoxLayout(box)
        self.cl_totals = QCheckBox("Send today's totals and token list to the owner's phone (no customer names, "
                                   "phone numbers, scans or photos)")
        self.cl_ledger = QCheckBox("Also send customer names and udhaar balances (ledger sync). Switching this off "
                                   "deletes them from the cloud.")
        self.cl_totals.toggled.connect(self._cloud_toggle)
        self.cl_ledger.toggled.connect(self._cloud_toggle)
        bl.addWidget(self.cl_totals)
        bl.addWidget(self.cl_ledger)
        crow = QHBoxLayout()
        self.cl_status = T.label("", "Muted", wrap=True)
        crow.addWidget(self.cl_status, 1)
        self.cl_btn = T.button("Check licence and send now", "", self._cloud_now)
        crow.addWidget(self.cl_btn)
        bl.addLayout(crow)
        lay.addWidget(box)
        self.ctx.cloud_done.connect(lambda r: self._cloud_result(r, False))
        self.ctx.cloud_activated.connect(lambda r: self._cloud_result(r, True))
        lay.addStretch(1)
        lay.addWidget(T.label(f"{config.APP_NAME} {config.APP_VERSION} by {config.PUBLISHER}. "
                              f"{config.NOT_AFFILIATED} Qt is used under the LGPL v3; Noto fonts under the SIL Open "
                              f"Font License.", "Muted", wrap=True))
        return w

    def _install(self, lic: dict):
        st = self.ctx.licence.install(lic)
        if st.can_work:
            self.ctx.refresh_licence()
            T.info(self, f"Licence active: {st.plan_name}. {st.message}")
        else:
            T.warn(self, st.message)
        self.refresh()

    def _activate_online(self):
        key = self.lc_key.text().strip()
        if len(key.replace("-", "").replace(" ", "")) != 25:
            T.warn(self, "The activation key has 25 letters and numbers. Check it and try again.")
            return
        if self.ctx.start_cloud_activate(key):
            self.lc_act_btn.setEnabled(False)
            self.cl_status.setText("Activating… this needs the internet for a few seconds.")
            self._audit("licence: online activation started")

    def _cloud_now(self):
        if self.ctx.start_cloud_sync(force_checkin=True):
            self.cl_btn.setEnabled(False)
            self.cl_status.setText("Contacting the CopyDesk cloud…")

    def _cloud_toggle(self, *_):
        if getattr(self, "_loading", False):
            return
        db = self.ctx.db
        if bool(db.get(CL.K_ENABLED, True)) != self.cl_totals.isChecked():
            db.set(CL.K_ENABLED, self.cl_totals.isChecked())
            self._audit(f"cloud totals {'on' if self.cl_totals.isChecked() else 'off'}")
        if bool(db.get(CL.K_LEDGER, False)) != self.cl_ledger.isChecked():
            db.set(CL.K_LEDGER, self.cl_ledger.isChecked())
            self._audit(f"ledger sync {'on' if self.cl_ledger.isChecked() else 'off'}")
            self.ctx.start_cloud_sync()
        self.cl_ledger.setEnabled(self.cl_totals.isChecked())

    def _cloud_result(self, res, activation: bool):
        self.lc_act_btn.setEnabled(True)
        self.cl_btn.setEnabled(True)
        if activation:
            if res.ok:
                self.lc_key.clear()
                T.info(self, res.message)
            else:
                T.warn(self, res.message)
        self.refresh()

    def _cloud_text(self) -> str:
        st = self.ctx.db.get(CL.K_STATUS) or {}
        if not st:
            return "Not connected yet. CopyDesk checks the licence and sends totals every 15 minutes when online."
        return f"Last contact {st.get('at', '')}: {st.get('message', '')}"

    def _activate_code(self):
        try:
            self._install(LIC.from_code(self.lc_code.toPlainText()))
        except ValueError as e:
            T.warn(self, str(e))

    def _activate_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Licence file", "", "Licence (*.mzl *.txt);;All files (*)")
        if p:
            try:
                self._install(LIC.read_file(Path(p)))
            except (ValueError, OSError) as e:
                T.warn(self, f"Cannot read that file: {e}")

    def _apply_pack(self):
        p, _ = QFileDialog.getOpenFileName(self, "Update pack", "", "CopyDesk pack (*.mzpack)")
        if not p:
            return
        try:
            self.ctx.catalog.close()
            m = packs.apply_pack(Path(p), config.catalog_db_path())
            from ...storage.db import CatalogDB  # noqa: PLC0415
            self.ctx.catalog = CatalogDB(config.catalog_db_path(), seed=False)
            self._audit(f"update pack {m.get('pack_version')}")
            T.info(self, f"Update pack {m.get('pack_version')} applied. Restart CopyDesk to reload every screen.")
        except packs.PackError as e:
            from ...storage.db import CatalogDB  # noqa: PLC0415
            self.ctx.catalog = CatalogDB(config.catalog_db_path(), seed=False)
            T.warn(self, f"Pack refused: {e}")

    # ------------------------------------------------------------------ audit
    def _audit_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.au = QTableWidget(0, 4)
        self.au.setHorizontalHeaderLabels(["Time", "Staff", "Action", "Detail"])
        self.au.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.au.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.au.verticalHeader().hide()
        self.au.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.au)
        return w

    # ------------------------------------------------------------------ refresh
    def refresh(self):
        db = self.ctx.db
        s = db.shop()
        if s:
            self.s_name.setText(s["name"])
            self.s_city.setText(s["city"])
            self.s_area.setCurrentIndex(max(0, self.s_area.findData(s["area_type"])))
            from ... import i18n  # noqa: PLC0415
            from ...modules import rates as R  # noqa: PLC0415
            self.s_lang.setCurrentIndex(max(0, self.s_lang.findData(i18n.current())))
            main = R.is_main_pc(db)
            for wdg in (self.s_name, self.s_city, self.s_area):
                wdg.setEnabled(main)
            self.s_main.setText("" if main else R.main_pc_note(db))
            from .shop_tools import K_COPIER, K_EXPENSES  # noqa: PLC0415
            self.s_copier.setChecked(bool(db.get(K_COPIER)))
            self.s_exp.setChecked(bool(db.get(K_EXPENSES)))
            self.s_exp.setEnabled(main)
            self.s_main.setVisible(not main)
            for b in self.p_btns + [self.p_save]:
                b.setEnabled(main)
            self.p_note.setText("Rates with a paper name (like “premium”) are used when that paper is picked in the print window."
                                if main else R.main_pc_note(db))
            self.p_table.setEditTriggers(self._p_trig if main else QTableWidget.EditTrigger.NoEditTriggers)
        rows = db.q("SELECT * FROM price_item ORDER BY id")
        self.p_table.setRowCount(0)
        for r in rows:
            i = self.p_table.rowCount()
            self.p_table.insertRow(i)
            vals = [r["service_code"], r["label_en"], r["label_ur"], r["unit"], f"{r['unit_price']:g}",
                    "" if r["bulk_price"] is None else f"{r['bulk_price']:g}",
                    "" if r["bulk_from_qty"] is None else str(r["bulk_from_qty"])]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if c == 2:
                    it.setFont(T.urdu_font(12))
                self.p_table.setItem(i, c, it)
        self.st_list.clear()
        from PySide6.QtWidgets import QListWidgetItem  # noqa: PLC0415
        for r in db.staff_list(active_only=False):
            it = QListWidgetItem(f"{r['name']}  ·  {r['role']}" + ("" if r["active"] else "  ·  switched off"))
            it.setData(Qt.ItemDataRole.UserRole, r["id"])
            self.st_list.addItem(it)
        names = printers.printer_names()
        roles = db.get("printer_roles") or {}
        for combo, val in ((self.d_printer, db.get("default_printer")), (self.d_ticket, db.get("ticket_printer")),
                           (self.d_bw, roles.get("bw") or db.get("default_printer")),
                           (self.d_colour, roles.get("colour") or db.get("default_printer"))):
            combo.clear()
            combo.addItems(names)
            if val in names:
                combo.setCurrentText(val)
        self.d_scanner.clear()
        for sc in scanner.list_scanners():
            self.d_scanner.addItem(sc.name, sc.device_id)
        if self.d_scanner.count() == 0:
            self.d_scanner.addItem("No WIA scanner found (phone, webcam and file import still work)", None)
        self.d_dpi.setCurrentIndex(max(0, self.d_dpi.findData(int(db.get("scan_dpi", 300)))))
        self.pp.setRowCount(0)
        for n in names:
            prof = db.printer_profile(n)
            r = self.pp.rowCount()
            self.pp.insertRow(r)
            self.pp.setItem(r, 0, QTableWidgetItem(n))
            mode = QComboBox()
            for k, v in (("auto_long", "Automatic, long edge"), ("auto_short", "Automatic, short edge"),
                         ("manual_flip", "Manual flip")):
                mode.addItem(v, k)
            mode.setCurrentIndex(mode.findData(prof["duplex_mode"]))
            self.pp.setCellWidget(r, 1, mode)
            for c, key in ((2, "offset_x_mm"), (3, "offset_y_mm")):
                sp = QDoubleSpinBox()
                sp.setRange(-10, 10)
                sp.setSingleStep(0.5)
                sp.setValue(prof[key])
                self.pp.setCellWidget(r, c, sp)
        self.wf.clear()
        self.wf.addItems(db.get("watch_folders", []) or [])
        self.pv_hours.setValue(ws.purge_hours(db))
        from ...storage import archive, shopfiles  # noqa: PLC0415
        self.pv_arch.setChecked(archive.enabled(db))
        self.pv_root.setText(str(shopfiles.root(db)))
        self.pv_id.setValue(archive.id_days(db))
        self.pv_other.setValue(archive.other_days(db))
        self.pv_lock.setValue(int(db.get("lock_minutes", 10)))
        self.bk_dir.setText(db.get("backup_dir") or str(config.backups_dir()))
        self.bk_list.clear()
        self.bk_list.addItems([p.name for p in sorted(self._bdir().glob("copydesk-backup-*.cdbk"), reverse=True)]
                              if self._bdir().exists() else [])
        st = self.ctx.refresh_licence() if self.tabs.currentIndex() == 6 else self.ctx.status
        colour = {"valid": T.OK, "grace": T.WARN}.get(st.state, T.BAD)
        self.lc_state.setText(f"{st.plan_name if st.body else 'No licence'} · {st.state.upper()}")
        self.lc_state.setStyleSheet(f"color: {colour};")
        b = st.body or {}
        self.lc_detail.setText(st.message + (f"\nShop: {b.get('shop_name')} ({b.get('shop_id')}) · modules: "
                                             f"{', '.join(st.modules) or '—'}" if b else ""))
        self.lc_machine.setText(self.ctx.licence.machine)
        self._loading = True
        self.cl_totals.setChecked(bool(db.get(CL.K_ENABLED, True)))
        self.cl_ledger.setChecked(bool(db.get(CL.K_LEDGER, False)))
        self.cl_ledger.setEnabled(self.cl_totals.isChecked())
        self._loading = False
        self.cl_status.setText(self._cloud_text())
        if self.tabs.currentIndex() == 7:
            self.au.setRowCount(0)
            for r in db.q("SELECT a.*, s.name FROM audit_log a LEFT JOIN staff s ON s.id=a.staff_id "
                          "ORDER BY a.id DESC LIMIT 500"):
                i = self.au.rowCount()
                self.au.insertRow(i)
                for c, v in enumerate([r["at"], r["name"] or "system", r["action"], r["detail"]]):
                    self.au.setItem(i, c, QTableWidgetItem(str(v)))
