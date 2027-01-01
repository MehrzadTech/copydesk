"""Capture panel shared by every module: phone (QR pairing), scanner (WIA), webcam, file import."""
from __future__ import annotations

import io
import threading
from pathlib import Path
from typing import Callable

import numpy as np
import qrcode
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QVBoxLayout, QWidget)

from ..devices import scanner, webcam
from ..devices.phone_server import local_ips
from ..modules.cnic_copy.detect import load_image
from . import theme as T
from .responsive import WrapRow

IMAGE_FILTER = "Images (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff)"


class _Bridge(QObject):
    done = Signal(object, object)  # result, error


_BRIDGES: set = set()


def run_in_thread(fn: Callable, on_done: Callable[[object, object], None]) -> None:
    """Run fn() in a worker thread and call on_done(result, error) back on the UI thread."""
    br = _Bridge()
    _BRIDGES.add(br)  # keep alive until the result is delivered

    def finish(res, err):
        _BRIDGES.discard(br)
        on_done(res, err)
    br.done.connect(finish)

    def work():
        try:
            br.done.emit(fn(), None)
        except Exception as e:  # noqa: BLE001
            br.done.emit(None, e)
    threading.Thread(target=work, daemon=True).start()


def qr_pixmap(text: str, size: int = 260) -> QPixmap:
    img = qrcode.make(text, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    pm = QPixmap()
    pm.loadFromData(buf.getvalue(), "PNG")
    return pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)


class ConnectPhoneDialog(QDialog):
    """Connect the shop phone: QR or 6-digit code, list of connected phones. Stays open while photos arrive."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Connect a phone")
        self.setModal(False)
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Connect the shop phone", "H1"))
        lay.addWidget(T.label("Phone and PC on the same Wi-Fi or hotspot. No internet is needed. A phone stays "
                              "connected until you remove it here.", "Muted", wrap=True))
        cols = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(T.label("1. Scan this QR", "H2"))
        left.addWidget(T.label("In the CopyDesk app: Connect to Desktop > Scan QR. Any phone camera also opens the "
                               "upload page.", "Muted", wrap=True))
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.qr)
        self.url = T.label("", "Muted", wrap=True)
        self.url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.url.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.url)
        cols.addLayout(left, 1)
        right = QVBoxLayout()
        right.addWidget(T.label("2. Or type this code", "H2"))
        right.addWidget(T.label("In the CopyDesk app: Connect to Desktop > Find PC on this Wi-Fi, pick this PC and "
                                "type:", "Muted", wrap=True))
        self.code = QLabel()
        self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code.setStyleSheet(f"font-size: 34px; font-weight: 700; letter-spacing: 6px; color: {T.PRI}; "
                                f"background: {T.PRI_LIGHT}; border-radius: 10px; padding: 10px;")
        right.addWidget(self.code)
        self.code_left = T.label("", "Muted")
        right.addWidget(self.code_left)
        right.addWidget(T.button("New code", "ghost", self._new_code))
        right.addSpacing(8)
        right.addWidget(T.label("Connected phones", "H2"))
        self.phones = QListWidget()
        self.code.setMinimumHeight(70)
        self.phones.setMaximumHeight(150)
        right.addWidget(self.phones)
        prow = QHBoxLayout()
        prow.addWidget(T.button("Remove selected phone", "ghost", self._remove))
        prow.addStretch(1)
        right.addLayout(prow)
        right.addStretch(1)
        cols.addLayout(right, 1)
        lay.addLayout(cols)
        row = QHBoxLayout()
        self.ip = QComboBox()
        self.ip.addItems(local_ips())
        self.ip.currentTextChanged.connect(lambda _: self._show())
        row.addWidget(T.label("PC address"))
        row.addWidget(self.ip, 1)
        row.addWidget(T.button("New QR", "", self._new_qr, "Old QR codes stop working; connected phones stay."))
        lay.addLayout(row)
        lay.addWidget(T.label("No Wi-Fi? Files can also come by Bluetooth: Print inbox > Receive by Bluetooth, then "
                              "Send by Bluetooth in the phone app.", "Muted", wrap=True))
        self.status = T.label("Waiting for the phone…", "Muted")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        lay.addWidget(T.button("Done", "primary", self.close))
        srv = ctx.phone()
        if srv.error:
            self.status.setText(srv.error + " Allow CopyDesk in Windows Firewall for private networks.")
        elif srv.discovery_error:
            self.status.setText(srv.discovery_error + " Scanning the QR still works.")
        ctx.phone_file.connect(self._got)
        ctx.phone_paired.connect(self._paired)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self._show()
        self._list()

    def _show(self):
        srv = self.ctx.phone()
        u = srv.url(self.ip.currentText())
        self.qr.setPixmap(qr_pixmap(u, 230))
        self.url.setText(u)
        self._tick()

    def _tick(self):
        srv = self.ctx.phone()
        left = srv.code_left()
        if left <= 0:
            srv.new_code()
            left = srv.code_left()
        self.code.setText(f"{srv.code[:3]} {srv.code[3:]}")
        self.code_left.setText(f"Works once, for the next {left // 60}:{left % 60:02d}")

    def _list(self):
        self.phones.clear()
        devs = self.ctx.phone().devices()
        for d in devs:
            seen = (d.get("last_seen") or d.get("paired_at") or "").replace("T", " ")[:16]
            it = QListWidgetItem(f"📱 {d['name']}  ·  last seen {seen}")
            it.setData(Qt.ItemDataRole.UserRole, d["id"])
            self.phones.addItem(it)
        if not devs:
            self.phones.addItem("No phone connected yet")

    def _new_code(self):
        self.ctx.phone().new_code()
        self._tick()

    def _new_qr(self):
        self.ctx.phone().new_key()
        self._show()
        self.status.setText("New QR made. Old QR codes no longer work; connected phones stay connected.")

    def _remove(self):
        it = self.phones.currentItem()
        did = it.data(Qt.ItemDataRole.UserRole) if it else None
        if did is None:
            return
        if T.ask(self, "Remove this phone? It can't send photos until it is connected again."):
            self.ctx.phone().remove_device(int(did))
            self._list()

    def _paired(self, name: str):
        self.status.setText(f"Connected: {name}. Photos from it now arrive here.")
        self._list()

    def _got(self, path: str, side: str):
        self.status.setText(f"Received {side} photo.")
        self._list()

    def closeEvent(self, e):
        self.timer.stop()
        for sig, slot in ((self.ctx.phone_file, self._got), (self.ctx.phone_paired, self._paired)):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        super().closeEvent(e)


PairingDialog = ConnectPhoneDialog  # older name


class WebcamDialog(QDialog):
    """Live preview; overlay(frame) can draw guides (card edges, face guide)."""

    def __init__(self, parent=None, overlay: Callable[[np.ndarray], np.ndarray] | None = None,
                 title: str = "Webcam"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.frame: np.ndarray | None = None
        self.overlay = overlay
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.cams = QComboBox()
        idx = webcam.list_cameras()
        for i in idx:
            self.cams.addItem(f"Camera {i + 1}", i)
        self.cams.currentIndexChanged.connect(self._open)
        row.addWidget(T.label("Camera"))
        row.addWidget(self.cams, 1)
        lay.addLayout(row)
        self.view = QLabel("No camera found. Plug in a USB webcam or use the phone.")
        self.view.setMinimumSize(640, 400)
        self.view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.setStyleSheet("background: #111; color: #ccc; border-radius: 8px;")
        lay.addWidget(self.view, 1)
        b = QHBoxLayout()
        b.addStretch(1)
        b.addWidget(T.button("Cancel", "", self.reject))
        self.snap = T.button("Capture", "primary", self._capture)
        self.snap.setEnabled(bool(idx))
        b.addWidget(self.snap)
        lay.addLayout(b)
        self.cam = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self._open()

    def _open(self):
        if self.cam:
            self.cam.close()
        if self.cams.count() == 0:
            return
        self.cam = webcam.Camera(self.cams.currentData())
        self.timer.start(40)

    def _tick(self):
        if not self.cam:
            return
        f = self.cam.read()
        if f is None:
            return
        self.frame = f
        shown = self.overlay(f) if self.overlay else f
        self.view.setPixmap(T.bgr_to_pixmap(shown, self.view.width(), self.view.height()))

    def _capture(self):
        if self.frame is not None:
            self.accept()

    def done(self, r):
        self.timer.stop()
        if self.cam:
            self.cam.close()
            self.cam = None
        super().done(r)


class CaptureBar(QWidget):
    """Row of capture buttons. Emits captured(image, side, source)."""

    captured = Signal(object, str, str)

    def __init__(self, ctx, parent=None, sides=("front", "back"), webcam_overlay=None, scanner_ok=True,
                 multi=False):
        super().__init__(parent)
        self.ctx, self.multi = ctx, multi
        self.side = sides[0]
        self.webcam_overlay = webcam_overlay
        lay = WrapRow(self, spacing=6)
        self.btn_phone = T.button("📱  Phone", "", self._phone, "Connect the shop phone and send photos")
        self.btn_scan = T.button("🖨  Scanner", "", self._scan, "Scan on the flatbed (WIA)")
        self.btn_cam = T.button("📷  Webcam", "", self._webcam)
        self.btn_file = T.button("📂  Import file", "", self._file)
        for b in (self.btn_phone, self.btn_scan, self.btn_cam, self.btn_file):
            lay.addWidget(b)
        if not scanner_ok:
            self.btn_scan.hide()
        elif not scanner.available():
            self.btn_scan.setToolTip("Scanner needs Windows with pywin32; use phone, webcam or file.")
        ctx.phone_file.connect(self._phone_file)

    def _emit(self, img, source: str):
        self.captured.emit(img, self.side, source)

    def _phone(self):
        if self.ctx.phone().devices():
            T.info(self, "Take the photo in the CopyDesk app on the connected phone; it lands here. "
                         "To connect another phone, use Connect phone at the top.")
            return
        ConnectPhoneDialog(self.ctx, self).show()

    def _phone_file(self, path: str, side: str):
        if self.isVisible():
            self.take_phone_file(path, side)

    def take_phone_file(self, path: str, side: str):
        try:
            img = load_image(path)
        except ValueError as e:
            T.warn(self, str(e))
            return
        use_side = side if side in ("front", "back") and not self.multi else self.side
        self.captured.emit(img, use_side, "phone")

    def _scan(self):
        if not scanner.available():
            T.warn(self, "Scanning works on Windows with the scanner's WIA driver and pywin32. "
                         "Use the phone, the webcam or Import file instead.")
            return
        self.btn_scan.setEnabled(False)
        self.btn_scan.setText("Scanning…")
        dpi = int(self.ctx.db.get("scan_dpi", 300))

        def done(res, err):
            self.btn_scan.setEnabled(True)
            self.btn_scan.setText("🖨  Scanner")
            if err:
                T.warn(self, str(err))
                return
            try:
                self._emit(load_image(str(res)), "scanner")
            finally:
                Path(res).unlink(missing_ok=True)
        run_in_thread(lambda: scanner.scan(self.ctx.db.get("scanner_id"), dpi), done)

    def _webcam(self):
        d = WebcamDialog(self, self.webcam_overlay)
        if d.exec() and d.frame is not None:
            self._emit(d.frame.copy(), "webcam")

    def _file(self):
        if self.multi:
            paths, _ = QFileDialog.getOpenFileNames(self, "Choose images", "", IMAGE_FILTER)
        else:
            p, _ = QFileDialog.getOpenFileName(self, "Choose an image", "", IMAGE_FILTER)
            paths = [p] if p else []
        for p in paths:
            try:
                self._emit(load_image(p), "file")
            except ValueError as e:
                T.warn(self, str(e))
