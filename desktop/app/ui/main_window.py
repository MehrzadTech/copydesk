"""Main window: PIN sign-in, home grid, top bar with Back, licence banner, stacked screens, purge and idle-lock timers."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QDialog, QSlider
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import config, i18n
from ..modules import savings
from ..modules.bills import counter as C
from ..storage import backup as B
from ..storage import workspace as ws
from . import icons
from . import theme as T
from .dialogs import PinPad
from .home import HomeScreen
from .phone_notice import PhoneNotice
from .responsive import PageScroll, PageStack, WrapRow, fit_window
from .screens.bulk_cards import BulkCardsScreen
from .screens.cards import CardsScreen
from .screens.counter import CounterScreen
from .screens.forms_screen import FormsScreen, UrduPadScreen
from .screens.id_copy import IdCopyScreen
from .screens.job_tools import ChecklistsScreen, LinksScreen
from .screens.ledger import CashCloseScreen, LedgerScreen
from .screens.passport import PassportScreen
from .screens.portal import PortalScreen
from .screens.print_inbox import PrintInboxScreen
from .screens.pdf_tools import PdfToolsScreen
from .screens.pvc import PvcScreen
from .screens.savings import SavingsScreen
from .screens.scan_pdf import ScanPdfScreen
from .screens.school_paper import SchoolPaperScreen
from .screens.settings import SettingsScreen
from .screens.shop_tools import CustomersScreen, ExpensesScreen
from .screens.templates_screen import TemplatesScreen
from .screens.extra import CustomerFormsScreen, IdBatchScreen, JobsScreen, ShopTodayScreen, StockScreen

# key, name, screen class, licence module (None = always), owner only
NAV = [
    ("counter", "Counter", CounterScreen, None, False),
    ("id_copy", "ID copy", IdCopyScreen, "id_copy", False),
    ("passport", "Passport photo", PassportScreen, "passport", False),
    ("portal", "Portal presets", PortalScreen, "portal", False),
    ("scan_pdf", "Scan to PDF", ScanPdfScreen, "scan_pdf", False),
    ("pdf_tools", "PDF tools", PdfToolsScreen, "scan_pdf", False),
    ("pvc", "PVC copy", PvcScreen, "pvc_copy", False),
    ("bulk_cards", "Bulk ID cards", BulkCardsScreen, "pvc_copy", False),
    ("id_batch", "ID batch", IdBatchScreen, "id_copy", False),
    ("print_inbox", "Print inbox", PrintInboxScreen, "print_inbox", False),
    ("forms", "Forms", FormsScreen, "forms", False),
    ("templates", "Word & Excel templates", TemplatesScreen, "forms", False),
    ("cards", "Wedding and visiting cards", CardsScreen, "phase3", False),
    ("urdu", "Urdu typing", UrduPadScreen, "urdu", False),
    ("school_paper", "School paper maker", SchoolPaperScreen, "forms", False),
    ("customers", "Customer forms", CustomerFormsScreen, "forms", False),
    ("jobs", "Govt jobs", JobsScreen, None, False),
    ("checklists", "Job checklists", ChecklistsScreen, None, False),
    ("links", "Official links", LinksScreen, None, False),
    ("shop_today", "Shop today (all PCs)", ShopTodayScreen, None, False),
    ("customers_book", "Customers and orders", CustomersScreen, None, False),
    ("ledger", "Ledger", LedgerScreen, "ledger_read", False),
    ("cash", "Cash close", CashCloseScreen, "ledger_read", False),
    ("stock", "Stock", StockScreen, None, False),
    ("savings", "Time saved", SavingsScreen, None, False),
    ("expenses", "Expenses and profit", ExpensesScreen, None, True),
    ("settings", "Settings", SettingsScreen, None, True),
]
JOB_SCREENS = {"id_copy", "pdf_tools", "passport", "portal", "scan_pdf", "pvc", "print_inbox", "forms", "urdu", "id_batch",
               "bulk_cards", "cards", "school_paper"}


class IdleFilter(QObject):
    def __init__(self):
        super().__init__()
        self.last = time.time()

    def eventFilter(self, obj, ev):
        if ev.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress, QEvent.Type.MouseMove):
            self.last = time.time()
        elif ev.type() == QEvent.Type.Wheel and isinstance(obj, (QComboBox, QAbstractSpinBox, QSlider)):
            ev.ignore()   # the wheel scrolls the page; it must never change a price, size or count on the way
            return True
        elif ev.type() == QEvent.Type.Show and isinstance(obj, QDialog):
            QTimer.singleShot(0, obj, lambda: fit_window(obj))
        return False


class SignInPage(QWidget):
    def __init__(self, ctx, on_ok):
        super().__init__()
        self.ctx, self.on_ok = ctx, on_ok
        self.setObjectName("Canvas")
        root = QHBoxLayout(self)
        root.addStretch(1)
        col = QVBoxLayout()
        col.addStretch(1)
        c, cl = T.card(margins=28)
        c.setFixedWidth(460)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(T.logo(44))
        head.addWidget(T.label("CopyDesk", "H1"), 1)
        cl.addLayout(head)
        self.shop = T.label("", "Muted")
        cl.addWidget(self.shop)
        cl.addWidget(T.label("Who is at the counter?", "H2"))
        self.staff_row = QHBoxLayout()
        self.staff_box = QWidget()
        self.staff_box.setLayout(self.staff_row)
        cl.addWidget(self.staff_box)
        self.group = QButtonGroup(self)
        self.pad = PinPad()
        self.pad.submitted.connect(self._check)
        cl.addWidget(self.pad)
        self.sign_in = T.button("Sign in", "primary", lambda: self._check(""))
        cl.addWidget(self.sign_in)
        self.err = T.label("")
        self.err.setStyleSheet(f"color: {T.BAD};")
        cl.addWidget(self.err)
        cl.addWidget(T.label(config.NOT_AFFILIATED, "Muted"))
        col.addWidget(c)
        col.addStretch(1)
        root.addLayout(col)
        root.addStretch(1)
        self.fails = 0

    def reload(self):
        from ..storage.db import has_pin
        s = self.ctx.db.shop()
        self.shop.setText(f"{s['name']} · {s['city']}" if s else "")
        while self.staff_row.count():
            w = self.staff_row.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.group.deleteLater()
        self.group = QButtonGroup(self)
        self.group.buttonClicked.connect(self._show_input)
        for i, r in enumerate(self.ctx.db.staff_list()):
            b = QPushButton(f"{r['name']}\n{r['role']}")
            b.setCheckable(True)
            b.setMinimumHeight(64)
            b.setProperty("staff_id", r["id"])
            b.setProperty("has_pin", has_pin(r))
            b.setStyleSheet("QPushButton:checked { background: #E6EEFF; border: 2px solid #2447A8; }")
            if i == 0:
                b.setChecked(True)
            self.group.addButton(b)
            self.staff_row.addWidget(b)
        self._show_input(self.group.checkedButton())

    def _show_input(self, button):
        needs_pin = bool(button and button.property("has_pin"))
        self.pad.setVisible(needs_pin)
        self.sign_in.setVisible(button is not None and not needs_pin)
        self.pad.clear()
        self.err.setText("")

    def _check(self, pin):
        b = self.group.checkedButton()
        if not b:
            return
        r = self.ctx.db.verify_pin(b.property("staff_id"), pin)
        if r:
            self.fails = 0
            self.ctx.sign_in(r)
            self.on_ok()
        else:
            self.fails += 1
            self.ctx.db.audit("login_failed", b.property("staff_id"))
            self.err.setText("Wrong PIN." + (" Wait 30 seconds." if self.fails >= 5 else ""))
            self.pad.clear()
            if self.fails >= 5:
                self.pad.setEnabled(False)
                QTimer.singleShot(30_000, lambda: (self.pad.setEnabled(True), setattr(self, "fails", 0)))


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.setWindowTitle(f"{config.APP_NAME} · {config.PUBLISHER}")
        self.resize(1366, 800)
        room = self.screen().availableGeometry()
        if room.width() <= 1366 or room.height() <= 830:   # small counter screens: use all of it
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        self.root = QStackedWidget()
        self.setCentralWidget(self.root)
        self.signin = SignInPage(ctx, self._after_signin)
        self.signin_page = PageScroll(self.signin)
        self.root.addWidget(self.signin_page)

        app = QWidget()
        h = QHBoxLayout(app)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.banner = QFrame()
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(16, 6, 16, 6)
        self.banner_lbl = QLabel("")
        self.banner_lbl.setWordWrap(True)
        bl.addWidget(self.banner_lbl, 1)
        self.saved_btn = T.button("See time saved", "", lambda: self.go("savings"))
        bl.addWidget(self.saved_btn)
        bl.addWidget(T.button("Licence…", "", lambda: self.go("settings", tab=6)))
        right.addWidget(self.banner)
        top = QFrame()
        top.setObjectName("TopBar")
        tl = WrapRow(top, spacing=6)
        tl.setContentsMargins(20, 8, 20, 8)
        # on Home: logo, CopyDesk and the shop's name; inside a screen: Back, Home and the screen's name
        self.brand = QWidget()
        bh = QHBoxLayout(self.brand)
        bh.setContentsMargins(0, 0, 0, 0)
        bh.setSpacing(10)
        bh.addWidget(T.logo(40))
        bv = QVBoxLayout()
        bv.setSpacing(0)
        bv.addWidget(T.label("CopyDesk", "BrandTop"))
        self.brand_sub = T.label("", "ShopTop")
        bv.addWidget(self.brand_sub)
        bh.addLayout(bv)
        tl.addWidget(self.brand)
        self.back_btn = self._top_button("Back", "forward" if i18n.is_rtl() else "back", "", self.back, "Back to the last screen (Alt+Left)")
        self.back_btn.setShortcut("Alt+Left")
        self.home_btn = self._top_button("Home", "home", "", lambda: self.go("home"), "All options (Alt+Home)")
        self.home_btn.setShortcut("Alt+Home")
        self.title_lbl = T.label("", "H2")
        for w in (self.back_btn, self.home_btn, self.title_lbl):
            tl.addWidget(w)
        tl.addStretch(1)
        self.stock_btn = self._top_button("", "warning", "ghost", lambda: self.go("stock"), "Stock running low")
        self.stock_btn.hide()
        tl.addWidget(self.stock_btn)
        self.update_btn = T.button("", "primary", self._update, "A new CopyDesk version is ready")
        self.update_btn.hide()
        tl.addWidget(self.update_btn)
        self.token_lbl = self._top_button("No active token", "ticket", "token", lambda: self.go("counter"), "Open this token on the Counter")
        tl.addWidget(self.token_lbl)
        tl.addWidget(self._top_button("New token", "new", "ghost", self._new_token))
        tl.addWidget(self._top_button("Open file", "open", "ghost", self._open_file, "Open a PDF, picture or Word file to print"))
        self.phone_lbl = T.label("", "Muted")
        tl.addWidget(self.phone_lbl)
        self.phone_btn = self._top_button("Connect phone", "phone", "", self._connect_phone,
                                          "Connect the shop phone over Wi-Fi (QR or 6-digit code)")
        tl.addWidget(self.phone_btn)
        self.clock = T.label("", "Muted")
        tl.addWidget(self.clock)
        tl.addWidget(self._top_button("", "lock", "", self.lock, "Sign out / lock"))
        right.addWidget(top)
        self.phone_notice = PhoneNotice(ctx, self)
        right.addWidget(self.phone_notice)
        self.stack = PageStack()
        self.stack.setObjectName("Canvas")
        self.home = HomeScreen({k: text for k, text, *_ in NAV}, self.go, self._feedback)
        self.stack.addWidget(self.home)
        self.trail: list[str] = []   # screens to go back through
        self.screens: dict[str, QWidget] = {}
        for key, _, cls, *_ in NAV:
            scr = cls(ctx, self.go)
            self.screens[key] = scr
            self.stack.addWidget(scr)
        right.addWidget(self.stack, 1)
        rw = QWidget()
        rw.setLayout(right)
        h.addWidget(rw, 1)
        self.root.addWidget(app)
        self.app_page = app

        ctx.job_changed.connect(self._token_label)
        ctx.jobs_updated.connect(self._token_label)
        ctx.licence_changed.connect(self._apply_licence)

        self.purge_timer = QTimer(self)
        self.purge_timer.timeout.connect(self._purge)
        self.purge_timer.start(config.PURGE_INTERVAL_MS)
        self.idle = IdleFilter()
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415
        QApplication.instance().installEventFilter(self.idle)
        self.tick = QTimer(self)
        self.tick.timeout.connect(self._tick)
        self.tick.timeout.connect(self._phone_status)
        self.tick.start(15_000)
        self.cloud_timer = QTimer(self)
        self.cloud_timer.timeout.connect(lambda: ctx.start_cloud_sync())
        self.cloud_timer.start(config.CLOUD_SYNC_INTERVAL_MS)
        QTimer.singleShot(20_000, lambda: ctx.start_cloud_sync())
        QTimer.singleShot(800, self._start_phone)  # phones reconnect by themselves once the PC is listening
        ctx.phone_paired.connect(lambda _: self._phone_status())
        ctx.phone_file.connect(lambda *_: self._phone_status())
        ctx.phone_file.connect(self.phone_notice.photo)   # after the screens' own capture bars
        ctx.phone_doc.connect(self._phone_doc)
        ctx.phone_doc.connect(self.phone_notice.document)
        ctx.phone_batch.connect(self._phone_batch)
        ctx.language_changed.connect(self._restart_for_language)
        ctx.cloud_done.connect(lambda _: (self._brand(), self._stock_check()))
        ctx.start_page_meter()
        QTimer.singleShot(60_000, self._check_update)
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self._check_update)
        self.update_timer.start(6 * 3600 * 1000)
        self._purge()
        self._auto_backup()
        self.lock()

    # ------------------------------------------------------------------
    @staticmethod
    def _top_button(text, name, kind="", slot=None, tip="") -> QPushButton:
        b = T.button(text, kind, slot, tip)
        b.setIcon(icons.icon(name, T.PRI))
        if text:
            b.setText(" " + b.text())   # room between icon and text
        return b

    def _start_phone(self):
        try:
            self.ctx.phone()
        except Exception:  # noqa: BLE001  (never block the counter over the phone link)
            pass
        self._phone_status()

    def _phone_status(self):
        srv = self.ctx._phone
        if srv is None:
            return
        n = len(srv.devices())
        if srv.error:
            self.phone_lbl.setText("Phone link off: port busy")
        elif srv.connected_recently():
            self.phone_lbl.setText(f"● {srv.last_device or 'Phone'} online")
        else:
            self.phone_lbl.setText(f"{n} phone{'s' if n != 1 else ''} connected" if n else "No phone yet")

    def _open_file(self):
        if "print_inbox" not in self.screens or not self._allowed("print_inbox"):
            T.warn(self, "Print inbox isn't part of this licence.")
            return
        self.go("print_inbox")
        self.screens["print_inbox"].open_files()

    def _phone_doc(self, path: str, device: str):
        from pathlib import Path  # noqa: PLC0415
        self.phone_lbl.setText(f"● {Path(path).name[:30]} from {device[:20]}: see Print inbox")

    def _restart_for_language(self, lang):
        import sys  # noqa: PLC0415

        from PySide6.QtCore import QProcess  # noqa: PLC0415
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415
        args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
        if QProcess.startDetached(sys.executable, args):
            QApplication.quit()
        else:
            T.info(self, "Close CopyDesk and open it again to see the new language.")

    def _brand(self):
        s = self.ctx.db.shop()
        pc = self.ctx.db.get("pc_name") or ""
        name = s["name"] if s else ""
        self.brand_sub.setText(pc if pc.startswith(name) and pc else (f"{name} · {pc}" if pc else name))

    def _stock_check(self):
        try:
            from ..modules import stock as ST  # noqa: PLC0415
            low = ST.low(self.ctx.db)
        except Exception:  # noqa: BLE001
            low = []
        self.stock_btn.setVisible(bool(low))
        if low:
            self.stock_btn.setText(" Low stock: " + ", ".join(x.name for x in low[:2]) + ("…" if len(low) > 2 else ""))

    def _phone_batch(self, path, side, device, batch, no, copies, name):
        scr = self.screens.get("id_batch")
        if scr:
            scr.receive_photo(path, side, device, batch, no, copies, name)
        self.phone_lbl.setText(f"● ID batch: customer {no} {side} from {device[:20]}")
        if self.stack.currentWidget() is not scr and self._allowed("id_batch"):
            self.go("id_batch")

    def _feedback(self):
        from .dialogs import FeedbackDialog  # noqa: PLC0415
        FeedbackDialog(self.ctx, self).exec()

    def _check_update(self):
        from .. import support  # noqa: PLC0415
        from .screens.extra import run_bg  # noqa: PLC0415

        def done(rel, err):
            self._release = rel if not err else None
            if self._release:
                self.update_btn.setText(f"⬆ Update to {rel['version']}")
                self.update_btn.show()
        run_bg(self, support.check_update, done)

    def _update(self):
        from .. import support  # noqa: PLC0415
        from .screens.extra import run_bg  # noqa: PLC0415
        rel = getattr(self, "_release", None)
        if not rel:
            return
        if not T.ask(self, f"Install CopyDesk {rel['version']}?\n\n{rel.get('notes') or ''}\n\nCopyDesk closes while the update "
                           "installs and opens again. Your data stays as it is."):
            return
        self.update_btn.setText("Downloading…")
        self.update_btn.setEnabled(False)

        def done(path, err):
            self.update_btn.setEnabled(True)
            if err:
                self.update_btn.setText(f"⬆ Update to {rel['version']}")
                T.warn(self, f"The update could not be downloaded: {err}")
                return
            try:
                support.run_installer(path)
            except support.UpdateError as e:
                T.warn(self, str(e))
                return
            from PySide6.QtWidgets import QApplication  # noqa: PLC0415
            QApplication.quit()
        run_bg(self, lambda: support.download_update(rel), done)

    def _connect_phone(self):
        from .capture import ConnectPhoneDialog  # noqa: PLC0415
        ConnectPhoneDialog(self.ctx, self).show()

    def lock(self):
        """Sign out and hide every screen (ID previews are not left on show)."""
        if self.ctx.staff:
            self.ctx.sign_out()
        self.signin.reload()
        self.root.setCurrentWidget(self.signin_page)

    def refresh_nav(self):
        from ..modules import rates as R  # noqa: PLC0415
        from .screens.shop_tools import K_EXPENSES  # noqa: PLC0415
        self.home.tiles["expenses"].setVisible(bool(self.ctx.db.get(K_EXPENSES)) and R.is_main_pc(self.ctx.db) and self.ctx.is_owner)

    def _id_copies_notice(self):
        """Told once after the update, before the older ID copies go."""
        from ..storage import archive  # noqa: PLC0415
        if not self.ctx.db.get(archive.K_ID_NOTICE):
            return
        self.ctx.db.set(archive.K_ID_NOTICE, 0)
        self.id_notice = QMessageBox(QMessageBox.Icon.Information, "CopyDesk", i18n.tr(
            "CopyDesk now deletes ID card copies on time, as its privacy policy says, even for jobs marked Keep "
            "files. The older ID card copies on this PC will be deleted within the hours set in Settings > Privacy (24 unless you "
            "changed it). Other files are not affected."), parent=self)
        self.id_notice.open()

    def _after_signin(self):
        self._id_copies_notice()
        self.refresh_nav()
        self.home.who.setText(f"{self.ctx.staff['name']} · {self.ctx.staff['role']}")
        self._brand()
        self._stock_check()
        self._apply_licence()
        self.root.setCurrentWidget(self.app_page)
        self.trail = []
        self.go("home")
        self.phone_notice.refresh()
        self.idle.last = time.time()

    def _allowed(self, key) -> bool:
        mod = next(m for k, _, _, m, _ in NAV if k == key)
        if mod is None:
            return True
        if mod == "ledger_read":  # ledger stays readable even when the licence lapses
            return self.ctx.has("ledger") or (self.ctx.status.body.get("plan") in ("counter", "pro", "trial")
                                              if self.ctx.status.body else False)
        return self.ctx.has(mod)

    def _apply_licence(self):
        st = self.ctx.status
        for key, b in self.home.tiles.items():
            b.setEnabled(self._allowed(key))
        warn = int((st.body or {}).get("warn_days", 5))
        if st.state == "valid" and st.days_left > warn and "internet" not in st.message:
            self.banner.hide()
        else:
            self.banner.show()
            self.banner.setObjectName("Banner" if st.state in ("valid", "grace") else "BannerBad")
            self.banner.setStyleSheet(self.banner.styleSheet())
            self.banner.style().unpolish(self.banner)
            self.banner.style().polish(self.banner)
            msg = st.message
            if st.state == "valid" and st.days_left <= warn:
                msg = (f"Licence expiring in {st.days_left} day(s). Renew on copydesk.mehrzad.pk (My account) or the "
                       f"CopyDesk phone app to keep working." + (" " + st.message.split(". ", 1)[1] if "internet" in st.message else ""))
            trial = savings.trial_message(self.ctx.db, st) if st.state == "expired" or st.days_left <= warn else ""
            if trial:   # what the shop gets from CopyDesk, before it decides
                msg = trial + (" " + st.message.split(". ", 1)[1] if st.state == "valid" and "internet" in st.message else "")
            self.saved_btn.setVisible(bool(trial))
            self.banner_lbl.setText(msg)

    def _current(self) -> str:
        cur = self.stack.currentWidget()
        return next((k for k, s in self.screens.items() if s is cur), "home")

    def back(self):
        """The screen before this one; Home when there is none, or when it can't be opened now."""
        here = self._current()
        key = self.trail.pop() if self.trail else "home"
        trail = list(self.trail)
        self.go(key)
        if self._current() == here:
            self.go("home")
        else:
            self.trail = trail

    def _show(self, key: str, scr: QWidget):
        here = self._current()
        if key == "home":
            self.trail = []
        elif here not in (key, "home"):
            self.trail.append(here)
        self.stack.setCurrentWidget(scr)
        inside = key != "home"
        self.brand.setVisible(not inside)
        self.clock.setVisible(not inside)   # leaves room for the name of the screen on small PCs
        for w in (self.back_btn, self.home_btn, self.title_lbl):
            w.setVisible(inside)
        if inside:
            self.title_lbl.setText(T._tr(next(text for k, text, *_ in NAV if k == key)))

    def go(self, key: str, **kwargs):
        if key == "home":
            self._show(key, self.home)
            return
        if not self._allowed(key):
            T.warn(self, "This part is not in your plan, or the licence has ended. See Settings > Licence.")
            return
        owner_only = next(o for k, *_, o in NAV if k == key)
        if owner_only and self.ctx.owner_ok(self, "Settings are for the owner.") is None:
            return
        if key in JOB_SCREENS and self.ctx.jobs_locked:
            T.warn(self, self.ctx.status.message)
            return
        scr = self.screens[key]
        if "tab" in kwargs and hasattr(scr, "tabs"):
            scr.tabs.setCurrentIndex(kwargs.pop("tab"))
        if kwargs and hasattr(scr, "receive"):
            scr.receive(**kwargs)
        self._show(key, scr)

    def _new_token(self):
        try:
            jid = C.new_job(self.ctx.db, self.ctx.staff_id) if not self.ctx.jobs_locked else None
            if jid is None:
                T.warn(self, self.ctx.status.message)
                return
            self.ctx.set_job(jid)
            self.ctx.jobs_updated.emit()
        except C.CounterError as e:
            T.warn(self, str(e))

    def _token_label(self, *_):
        if self.ctx.job_id:
            j = C.job(self.ctx.db, self.ctx.job_id)
            self.token_lbl.setText(f" Token {j['token_no']} · {j['customer_name'] or 'Walk-in'} · "
                                   f"{C.money(j['total'])} · {j['status']}")
        else:
            self.token_lbl.setText(" " + T._tr("No active token"))

    def _tick(self):
        self.clock.setText(datetime.now().strftime("%a %d %b · %H:%M"))
        mins = int(self.ctx.db.get("lock_minutes", 10))
        if self.ctx.staff and time.time() - self.idle.last > mins * 60:
            self.lock()

    def _purge(self):
        try:
            ws.purge_due(self.ctx.db)
            from ..storage import archive  # noqa: PLC0415
            archive.purge_due(self.ctx.db)
            from ..modules import customer_profiles  # noqa: PLC0415
            customer_profiles.purge_old(self.ctx.db)
        except Exception:  # noqa: BLE001  (a locked file is retried on the next run)
            pass

    def _auto_backup(self):
        """One backup a day at first start if none was made in 20 hours."""
        try:
            dest = Path(self.ctx.db.get("backup_dir") or config.backups_dir())
            latest = max(dest.glob("copydesk-backup-*.cdbk"), default=None, key=lambda p: p.stat().st_mtime)
            if latest is None or time.time() - latest.stat().st_mtime > 20 * 3600:
                if self.ctx.db.is_set_up():
                    p = B.make_backup(Path(self.ctx.db.path), dest, B.load_or_create_key())
                    self.ctx.db.audit("backup", None, f"daily {p.name}")
        except Exception:  # noqa: BLE001  (backup drive missing: shown in Settings > Backup)
            pass

    def closeEvent(self, e):
        self.ctx.shutdown()
        super().closeEvent(e)
