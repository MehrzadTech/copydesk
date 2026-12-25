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
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget)

from ..devices import scanner, webcam
from ..devices.phone_server import local_ips
from ..modules.cnic_copy.detect import load_image
from . import theme as T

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


class PairingDialog(QDialog):
    """Shows the QR the phone scans. Stays open while photos arrive."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Pair a phone")
        self.setModal(False)
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Scan with the shop phone's camera", "H2"))
        lay.addWidget(T.label("The phone and this PC must be on the same Wi-Fi or hotspot. No internet is needed.",
                              "Muted", wrap=True))
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.qr)
        self.url = T.label("", wrap=True)
        self.url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.url.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.url)
        row = QHBoxLayout()
        self.ip = QComboBox()
        self.ip.addItems(local_ips())
        self.ip.currentTextChanged.connect(lambda _: self._show())
        row.addWidget(T.label("PC address"))
        row.addWidget(self.ip, 1)
        row.addWidget(T.button("New code", "", self._new))
        lay.addLayout(row)
        self.status = T.label("Waiting for the phone…", "Muted")
        lay.addWidget(self.status)
        lay.addWidget(T.button("Done", "primary", self.close))
        srv = ctx.phone()
        if srv.error:
            self.status.setText(srv.error + " Allow CopyDesk in Windows Firewall for private networks.")
        ctx.phone_file.connect(self._got)
        self._show()

    def _show(self):
        srv = self.ctx.phone()
        u = srv.url(self.ip.currentText())
        self.qr.setPixmap(qr_pixmap(u))
        self.url.setText(u)

    def _new(self):
        self.ctx.phone().new_key()
        self._show()
        self.status.setText("New code made. Old QR codes no longer work.")

    def _got(self, path: str, side: str):
        self.status.setText(f"Received {side} photo.")

    def closeEvent(self, e):
        try:
            self.ctx.phone_file.disconnect(self._got)
        except (RuntimeError, TypeError):
            pass
        super().closeEvent(e)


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
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.btn_phone = T.button("📱  Phone (QR)", "", self._phone, "Pair the shop phone and send photos")
        self.btn_scan = T.button("🖨  Scanner", "", self._scan, "Scan on the flatbed (WIA)")
        self.btn_cam = T.button("📷  Webcam", "", self._webcam)
        self.btn_file = T.button("📂  Import file", "", self._file)
        for b in (self.btn_phone, self.btn_scan, self.btn_cam, self.btn_file):
            lay.addWidget(b)
        if not scanner_ok:
            self.btn_scan.hide()
        elif not scanner.available():
            self.btn_scan.setToolTip("Scanner needs Windows with pywin32; use phone, webcam or file.")
        lay.addStretch(1)
        ctx.phone_file.connect(self._phone_file)

    def _emit(self, img, source: str):
        self.captured.emit(img, self.side, source)

    def _phone(self):
        PairingDialog(self.ctx, self).show()

    def _phone_file(self, path: str, side: str):
        if not self.isVisible():
            return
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
