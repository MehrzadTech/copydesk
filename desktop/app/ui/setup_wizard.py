"""First-run setup: pre-check → machine code → activation → shop → owner and staff → folders and backup."""
from __future__ import annotations

import ctypes
import os
import platform
import shutil
import struct
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPlainTextEdit, QStackedWidget, QVBoxLayout, QWidget)

from .. import config
from ..devices import printers, scanner
from ..licence import licence as LIC
from ..storage import backup as B
from ..storage.db import valid_pin_format
from . import theme as T

STEPS = ["Pre-check", "Machine code", "Activate", "Shop", "Owner and staff", "Folders and backup"]


def ram_gb() -> float | None:
    if sys.platform.startswith("win"):
        class MEM(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MEM()
        m.dwLength = ctypes.sizeof(MEM)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):  # type: ignore[attr-defined]
            return m.ullTotalPhys / 1024 ** 3
        return None
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except (ValueError, OSError, AttributeError):
        return None


def precheck() -> list[tuple[str, bool, str]]:
    out = []
    win = sys.platform.startswith("win")
    rel = platform.release()
    out.append(("Windows 10 or 11", win and rel in ("10", "11"), f"{platform.system()} {rel}"))
    out.append(("64-bit", struct.calcsize("P") == 8, f"{struct.calcsize('P') * 8}-bit"))
    r = ram_gb()
    out.append(("4 GB RAM or more", bool(r and r >= 3.8), f"{r:.1f} GB" if r else "unknown"))
    free = shutil.disk_usage(config.data_dir()).free / 1024 ** 3
    out.append(("2 GB free disk", free >= 2, f"{free:.1f} GB free"))
    pn = printers.printer_names()
    out.append(("Printer installed", bool(pn), ", ".join(pn[:3]) or "none found"))
    sc = scanner.list_scanners()
    out.append(("Scanner (WIA)", bool(sc), ", ".join(s.name for s in sc) or "none found: phone/webcam still work"))
    wa = config.default_watch_folders()
    out.append(("Downloads / WhatsApp folder", bool(wa), ", ".join(wa) or "not found"))
    return out


class SetupWizard(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Set up CopyDesk")
        self.resize(820, 600)
        self.setObjectName("Canvas")
        root = QHBoxLayout(self)
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(240)
        sl = QVBoxLayout(side)
        sl.addWidget(T.label("CopyDesk", "Brand"))
        sl.addWidget(T.label("Setup · Mehrzad Technologies", "BrandSub"))
        self.step_lbls = []
        for i, s in enumerate(STEPS):
            lab = QLabel(f"  {i + 1}.  {s}")
            lab.setStyleSheet("color: #AEB8D6; padding: 6px 12px;")
            sl.addWidget(lab)
            self.step_lbls.append(lab)
        sl.addStretch(1)
        root.addWidget(side)
        main = QVBoxLayout()
        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)
        nav = QHBoxLayout()
        self.err = T.label("", wrap=True)
        self.err.setStyleSheet(f"color: {T.BAD};")
        nav.addWidget(self.err, 1)
        self.back = T.button("Back", "", self._back)
        self.next = T.button("Next", "primary", self._next)
        nav.addWidget(self.back)
        nav.addWidget(self.next)
        main.addLayout(nav)
        root.addLayout(main, 1)
        for page in (self._p_check(), self._p_machine(), self._p_activate(), self._p_shop(), self._p_staff(),
                     self._p_folders()):
            self.stack.addWidget(page)
        self._go(0)

    # ---- pages
    def _wrap(self, title, sub):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 10)
        lay.addWidget(T.page_header(title, sub))
        return w, lay

    def _p_check(self):
        w, lay = self._wrap("Pre-check", "CopyDesk checks this PC. Items in amber can be fixed later.")
        c, cl = T.card()
        for name, ok, detail in precheck():
            row = QHBoxLayout()
            row.addWidget(T.chip("OK" if ok else "Check", T.OK if ok else T.WARN))
            row.addWidget(T.label(name))
            row.addStretch(1)
            row.addWidget(T.label(detail, "Muted"))
            cl.addLayout(row)
        lay.addWidget(c)
        lay.addStretch(1)
        return w

    def _p_machine(self):
        w, lay = self._wrap("Machine code", "Send this code on WhatsApp to Mehrzad Technologies. You get back a "
                            "licence file or a licence code.")
        c, cl = T.card()
        code = T.label(self.ctx.licence.machine, "Big")
        code.setStyleSheet("font-size: 34px; font-weight: 700; letter-spacing: 3px;")
        code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cl.addWidget(code, alignment=Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(T.button("Copy code", "", lambda: QGuiApplication.clipboard().setText(self.ctx.licence.machine)),
                     alignment=Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(T.label("The code is made from hashed hardware IDs. It contains nothing personal.", "Muted"))
        lay.addWidget(c)
        lay.addStretch(1)
        return w

    def _p_activate(self):
        w, lay = self._wrap("Activate", "Load the licence file, or paste the licence code you received.")
        c, cl = T.card()
        self.code = QPlainTextEdit()
        self.code.setPlaceholderText("CDL1-…")
        self.code.setMaximumHeight(110)
        cl.addWidget(self.code)
        row = QHBoxLayout()
        row.addWidget(T.button("Activate code", "primary", self._act_code))
        row.addWidget(T.button("Load licence file…", "", self._act_file))
        row.addStretch(1)
        cl.addLayout(row)
        self.act_state = T.label("", wrap=True)
        cl.addWidget(self.act_state)
        lay.addWidget(c)
        lay.addWidget(T.label("No licence yet? You can finish setup now: jobs stay locked until a licence is "
                              "loaded in Settings > Licence.", "Muted", wrap=True))
        lay.addStretch(1)
        self._show_licence()
        return w

    def _p_shop(self):
        w, lay = self._wrap("Shop", "Area type sets starting prices; you can edit every price later.")
        c, cl = T.card()
        f = QFormLayout()
        self.shop_name, self.city = QLineEdit(), QLineEdit()
        self.area, self.lang = QComboBox(), QComboBox()
        for k, v in (("urban", "Urban (city, volume shop)"), ("town", "Small town"), ("village", "Village point")):
            self.area.addItem(v, k)
        for k, v in (("en", "English"), ("ur", "اردو"), ("sd", "سنڌي")):
            self.lang.addItem(v, k)
        f.addRow("Shop name", self.shop_name)
        f.addRow("City / area", self.city)
        f.addRow("Area type", self.area)
        f.addRow("Forms language", self.lang)
        cl.addLayout(f)
        lay.addWidget(c)
        lay.addStretch(1)
        return w

    def _p_staff(self):
        w, lay = self._wrap("Owner and staff", "Without a PIN, anyone can sign in as that person, including the owner.")
        c, cl = T.card(title="Owner")
        f = QFormLayout()
        self.owner, self.pin1, self.pin2 = QLineEdit(), QLineEdit(), QLineEdit()
        for p in (self.pin1, self.pin2):
            p.setEchoMode(QLineEdit.EchoMode.Password)
            p.setMaxLength(6)
        f.addRow("Owner name", self.owner)
        self.pin1.setPlaceholderText("4–6 digits")
        self.pin2.setPlaceholderText("Repeat only if you set a PIN")
        f.addRow("PIN (optional)", self.pin1)
        f.addRow("PIN again", self.pin2)
        cl.addLayout(f)
        lay.addWidget(c)
        c2, cl2 = T.card(title="Operators (optional)")
        f2 = QFormLayout()
        self.op_name, self.op_pin = QLineEdit(), QLineEdit()
        self.op_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.op_pin.setMaxLength(6)
        f2.addRow("Operator name", self.op_name)
        self.op_pin.setPlaceholderText("4–6 digits")
        f2.addRow("Operator PIN (optional)", self.op_pin)
        cl2.addLayout(f2)
        self.ops = QListWidget()
        self.ops.setMaximumHeight(80)
        self._ops: list[tuple[str, str]] = []
        cl2.addWidget(T.button("Add operator", "", self._add_op))
        cl2.addWidget(self.ops)
        lay.addWidget(c2)
        lay.addStretch(1)
        return w

    def _p_folders(self):
        w, lay = self._wrap("Folders and backup", "Where customers' WhatsApp files arrive, and where backups go.")
        c, cl = T.card(title="Print inbox folders")
        self.folders = QListWidget()
        self.folders.addItems(config.default_watch_folders())
        self.folders.setMaximumHeight(90)
        cl.addWidget(self.folders)
        cl.addWidget(T.button("Add folder…", "", self._add_folder))
        lay.addWidget(c)
        c2, cl2 = T.card(title="Backup")
        row = QHBoxLayout()
        self.bdir = QLineEdit(str(config.backups_dir()))
        row.addWidget(self.bdir, 1)
        row.addWidget(T.button("Choose…", "", self._pick_bdir))
        cl2.addLayout(row)
        key = B.load_or_create_key()
        cl2.addWidget(T.label("Recovery code (write it down; a new PC needs it to restore):", "Muted"))
        rc = T.label(B.recovery_code(key))
        rc.setStyleSheet("font-family: monospace; font-size: 15px; font-weight: 600;")
        rc.setWordWrap(True)
        rc.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cl2.addWidget(rc)
        lay.addWidget(c2)
        lay.addStretch(1)
        return w

    # ---- actions
    def _show_licence(self):
        st = self.ctx.refresh_licence()
        col = T.OK if st.can_work else (T.MUTED if st.state == "none" else T.BAD)
        self.act_state.setText(("✔ " + st.plan_name + ". " if st.can_work else "") + st.message)
        self.act_state.setStyleSheet(f"color: {col};")
        if st.can_work and st.body.get("shop_name") and hasattr(self, "shop_name") and not self.shop_name.text():
            self.shop_name.setText(st.body["shop_name"])

    def _install(self, lic):
        st = self.ctx.licence.install(lic)
        if not st.can_work:
            self.act_state.setText(st.message)
            self.act_state.setStyleSheet(f"color: {T.BAD};")
            return
        self._show_licence()

    def _act_code(self):
        try:
            self._install(LIC.from_code(self.code.toPlainText()))
        except ValueError as e:
            self.act_state.setText(str(e))

    def _act_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Licence file", "", "Licence (*.mzl *.txt);;All files (*)")
        if p:
            try:
                self._install(LIC.read_file(Path(p)))
            except (ValueError, OSError) as e:
                self.act_state.setText(f"Cannot read that file: {e}")

    def _add_op(self):
        n, p = self.op_name.text().strip(), self.op_pin.text()
        if not n or not valid_pin_format(p):
            self.err.setText("Enter the operator name. Leave the PIN blank or enter 4–6 digits.")
            return
        self._ops.append((n, p))
        self.ops.addItem(n)
        self.op_name.clear()
        self.op_pin.clear()
        self.err.setText("")

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Folder to watch")
        if d:
            self.folders.addItem(d)

    def _pick_bdir(self):
        d = QFileDialog.getExistingDirectory(self, "Backup folder")
        if d:
            self.bdir.setText(d)

    # ---- navigation
    def _go(self, i):
        self.stack.setCurrentIndex(i)
        for k, lab in enumerate(self.step_lbls):
            lab.setStyleSheet("color: white; font-weight: 700; padding: 6px 12px; background: #2447A8; "
                              "border-radius: 6px;" if k == i else "color: #AEB8D6; padding: 6px 12px;")
        self.back.setEnabled(i > 0)
        self.next.setText("Finish" if i == len(STEPS) - 1 else "Next")
        self.err.setText("")

    def _back(self):
        self._go(max(0, self.stack.currentIndex() - 1))

    def _next(self):
        i = self.stack.currentIndex()
        if i == 3 and not self.shop_name.text().strip():
            self.err.setText("Type the shop name.")
            return
        if i == 4:
            if not self.owner.text().strip():
                self.err.setText("Type the owner's name.")
                return
            if self.pin1.text() != self.pin2.text() or not valid_pin_format(self.pin1.text()):
                self.err.setText("Leave both PIN boxes blank or enter the same 4–6 digits twice.")
                return
        if i < len(STEPS) - 1:
            self._go(i + 1)
            return
        self._finish()

    def _finish(self):
        db = self.ctx.db
        db.save_shop(self.shop_name.text().strip(), self.city.text().strip(), self.area.currentData(),
                     self.lang.currentData())
        db.seed_prices(self.area.currentData())
        if not db.one("SELECT 1 FROM staff WHERE role='owner' AND active=1"):
            db.add_staff(self.owner.text().strip(), "owner", self.pin1.text())
        for n, p in self._ops:
            db.add_staff(n, "operator", p)
        db.set("watch_folders", [self.folders.item(i).text() for i in range(self.folders.count())])
        db.set("backup_dir", self.bdir.text().strip())
        db.set("purge_hours", config.PURGE_DEFAULT_HOURS)
        db.audit("setup", None, "first-run setup finished")
        self.accept()
