"""Shared state for all screens: databases, licence, signed-in staff, active token, phone link."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from .. import config
from ..devices.phone_server import PhoneServer
from ..licence.licence import LicenceService, LicenceStatus
from ..modules.bills import counter as C
from ..storage import workspace as ws
from ..storage.db import CatalogDB, ShopDB
from ..sync.cloud import CloudSync, SyncResult


class AppContext(QObject):
    job_changed = Signal(int)          # active token changed (0 = none)
    jobs_updated = Signal()            # queue or ticket changed
    phone_file = Signal(str, str)      # path, side (front/back/page)
    phone_paired = Signal(str)         # a phone finished connecting (its name)
    phone_doc = Signal(str, str)       # a file sent from the phone app (path, phone name)
    phone_batch = Signal(str, str, str, str, int, int, str)  # ID batch photo: path, side, phone, batch, customer, copies, name
    licence_changed = Signal()
    staff_changed = Signal()
    cloud_done = Signal(object)        # SyncResult from a background cloud pass
    cloud_activated = Signal(object)   # SyncResult from online activation
    language_changed = Signal(str)     # screen language picked in Settings

    def __init__(self, db: ShopDB | None = None, catalog: CatalogDB | None = None,
                 licence: LicenceService | None = None):
        super().__init__()
        self.db = db or ShopDB()
        self.catalog = catalog or CatalogDB()
        self.licence = licence or LicenceService(self.db)
        self.status: LicenceStatus = self.licence.status()
        self.staff = None
        self._job_id = 0
        self._phone: PhoneServer | None = None
        self._meter = None
        self._cloud_busy = False
        self.cloud_done.connect(self._after_cloud)
        self.cloud_activated.connect(self._after_cloud)

    # ---- licence
    def refresh_licence(self) -> LicenceStatus:
        self.status = self.licence.status()
        self.licence_changed.emit()
        return self.status

    # ---- cloud (runs in a background thread; the shop never waits for the internet)
    def start_cloud_sync(self, force_checkin: bool = False) -> bool:
        return self._cloud_job(lambda c: c.run(force_checkin=force_checkin), self.cloud_done)

    def start_cloud_activate(self, key: str) -> bool:
        return self._cloud_job(lambda c: c.activate(key), self.cloud_activated)

    def _cloud_job(self, fn, signal) -> bool:
        if self._cloud_busy:
            return False
        self._cloud_busy = True

        def work():
            try:
                res = fn(CloudSync(self.db, self.licence))
            except Exception as e:  # noqa: BLE001 - never let the cloud break the counter
                res = SyncResult(False, f"Cloud link failed: {e}")
            self._cloud_busy = False
            signal.emit(res)

        threading.Thread(target=work, name="copydesk-cloud", daemon=True).start()
        return True

    def _after_cloud(self, res) -> None:
        if res.licence_changed:
            self.refresh_licence()

    def has(self, module: str) -> bool:
        return self.status.has(module)

    @property
    def jobs_locked(self) -> bool:
        return not self.status.can_work

    # ---- staff
    @property
    def staff_id(self) -> int | None:
        return self.staff["id"] if self.staff else None

    @property
    def is_owner(self) -> bool:
        return bool(self.staff and self.staff["role"] == "owner")

    def sign_in(self, staff_row) -> None:
        self.staff = staff_row
        self.db.audit("login", staff_row["id"], staff_row["name"])
        self.staff_changed.emit()

    def sign_out(self) -> None:
        if self.staff:
            self.db.audit("logout", self.staff["id"])
        self.staff = None
        self.set_job(0)
        self.staff_changed.emit()

    def owner_ok(self, parent: QWidget, reason: str) -> int | None:
        """Owner's staff id when the signed-in staff is the owner or the owner types the PIN."""
        if self.is_owner:
            return self.staff_id
        from .dialogs import OwnerPinDialog  # noqa: PLC0415
        d = OwnerPinDialog(self, reason, parent)
        if d.exec() and d.owner is not None:
            return d.owner["id"]
        return None

    # ---- active token
    @property
    def job_id(self) -> int:
        return self._job_id

    def set_job(self, job_id: int) -> None:
        self._job_id = job_id or 0
        self.job_changed.emit(self._job_id)

    def ensure_job(self) -> int:
        """Active token, opening a new one if none is open."""
        if self.jobs_locked:
            raise C.CounterError(self.status.message or "The licence does not allow new jobs.")
        if self._job_id:
            st = C.job(self.db, self._job_id)["status"]
            if st not in ("delivered", "cancelled"):
                return self._job_id
        jid = C.new_job(self.db, self.staff_id)
        self.set_job(jid)
        self.jobs_updated.emit()
        return jid

    def add_line(self, code: str, qty: float, label: str | None = None, source: str = "counter",
                 price: float | None = None) -> int:
        jid = self.ensure_job()
        iid = C.add_item(self.db, jid, code, qty, label, price, source)
        self.jobs_updated.emit()
        return iid

    def token_folder(self) -> Path:
        return ws.job_folder(self.db, self.ensure_job())

    def register(self, path: Path, kind: str) -> int:
        return ws.register_file(self.db, self._job_id or None, path, kind, self.staff_id)

    # ---- phone link
    def phone(self) -> PhoneServer:
        if self._phone is None:
            incoming = config.workspace_dir() / "_incoming"
            self._phone = PhoneServer(incoming, lambda p, side, dev: self.phone_file.emit(str(p), side),
                                      db=self.db, info=self._pc_info, on_paired=self.phone_paired.emit,
                                      docs_dir=config.phone_docs_dir(),
                                      on_document=lambda p, dev: self.phone_doc.emit(str(p), dev),
                                      on_activate=self._activate_from_phone, licence_info=self._licence_info,
                                      on_batch=lambda p, side, dev, b, no, n, name: self.phone_batch.emit(str(p), side, dev, b, no, n, name))
        if not (self._phone._thread and self._phone._thread.is_alive()):
            self._phone.start()
        return self._phone

    def _activate_from_phone(self, key: str) -> dict:
        """Runs on the phone server's worker thread; the PC screen updates through cloud_activated."""
        from ..sync.cloud import CloudSync  # noqa: PLC0415
        if self._cloud_busy:
            return {"ok": False, "message": "The PC is busy with the cloud. Try again in a minute."}
        self._cloud_busy = True
        try:
            res = CloudSync(self.db, self.licence).activate(key)
        except Exception as e:  # noqa: BLE001
            res = SyncResult(False, f"Activation failed: {e}")
        finally:
            self._cloud_busy = False
        self.cloud_activated.emit(res)
        out = {"ok": res.ok, "message": res.message}
        out.update(self._licence_info())
        return out

    def _licence_info(self) -> dict:
        st = self.licence.status()
        b = st.body or {}
        return {"state": st.state, "plan": b.get("plan", ""), "plan_name": st.plan_name if b else "",
                "valid_until": b.get("valid_until", ""), "days_left": st.days_left, "message": st.message,
                "can_work": st.can_work, "machine": self.licence.machine}

    def _pc_info(self) -> dict:
        import socket  # noqa: PLC0415
        shop = self.db.shop()
        name = self.db.get("pc_name") or socket.gethostname()
        return {"name": name, "shop": shop["name"] if shop else ""}

    def start_page_meter(self) -> None:
        """Counts the pages this PC prints, for the missed billing check (Windows only)."""
        from ..devices.page_meter import PageMeter  # noqa: PLC0415
        if self._meter is None:
            self._meter = PageMeter(self.db)
            self._meter.start()

    def shutdown(self) -> None:
        if self._meter:
            self._meter.stop()   # before its database closes
        if self._phone:
            self._phone.stop()
