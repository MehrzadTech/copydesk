"""Phone photos and files that arrive while another screen is open.

A visible capture bar takes a phone photo by itself. Any other photo used to be saved and never shown. Now it opens in
the screen it belongs to when the counter is idle; when work is open, a bar at the top offers it and nothing moves.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel

from ..i18n import tr
from . import theme as T
from .capture import CaptureBar

SCREEN_FOR = {"front": "id_copy", "back": "id_copy", "photo": "passport", "page": "scan_pdf"}
TEXT = {
    "id_copy": ("ID card photo from the phone", "Open in ID copy"),
    "passport": ("Passport photo from the phone", "Open in Passport photo"),
    "scan_pdf": ("Page from the phone", "Open in Scan to PDF"),
    "print_inbox": ("File from the phone", "Open Print inbox"),
}


class PhoneNotice(QFrame):
    def __init__(self, ctx, win):
        super().__init__()
        self.ctx, self.win = ctx, win
        self.waiting: list[tuple[str, str, str]] = []   # screen, path, side; oldest first
        self.setObjectName("PhoneNotice")
        self.setStyleSheet(f"#PhoneNotice {{ background: {T.PRI_LIGHT}; border-bottom: 1px solid {T.PRI}; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 6, 16, 6)
        self.text = QLabel("")
        self.text.setWordWrap(True)
        lay.addWidget(self.text, 1)
        self.open_btn = T.button("", "primary", self.open_next)
        lay.addWidget(self.open_btn)
        self.hide_btn = T.button("Not now", "ghost", self.dismiss, "Hide this notice without opening it")
        lay.addWidget(self.hide_btn)
        self.hide()

    # ---- arrivals
    def photo(self, path: str, side: str):
        if any(b.isVisible() for b in self.win.findChildren(CaptureBar)):
            return   # the open screen has taken it
        self._arrived(SCREEN_FOR.get(side, "id_copy"), path, side)

    def document(self, path: str, _device: str = ""):
        if not self.win.screens["print_inbox"].isVisible():
            self._arrived("print_inbox", path, "file")

    def _arrived(self, key: str, path: str, side: str):
        idle = not self.waiting and self._idle(key)
        self.waiting.append((key, path, side))
        if idle:
            self.open_next()
        else:
            self.refresh()

    def _idle(self, key: str) -> bool:
        """True when opening the screen cannot disturb anyone: signed in, Home or plain Counter, no token, nothing half done."""
        w = self.win
        return bool(self.ctx.staff and w.root.currentWidget() is w.app_page
                    and w.stack.currentWidget() in (w.home, w.screens["counter"]) and not w.screens["counter"].search.text()
                    and not self.ctx.job_id and not self.ctx.jobs_locked and w._allowed(key)
                    and QApplication.activeModalWidget() is None and QApplication.activePopupWidget() is None
                    and not self._has_work(key))

    def _has_work(self, key: str) -> bool:
        """An earlier customer's pictures are still on that screen."""
        scr = self.win.screens[key]
        if key == "id_copy":
            return any(x is not None for x in scr.raw.values())
        if key == "passport":
            return scr.src is not None
        return key == "scan_pdf" and bool(scr.raw)

    # ---- the bar
    def refresh(self):
        self.waiting = [w for w in self.waiting if Path(w[1]).exists()]   # privacy purge may have deleted some
        self.setVisible(bool(self.waiting))
        if self.waiting:
            key = self.waiting[0][0]
            n = sum(1 for w in self.waiting if w[0] == key)
            text, button = TEXT[key]
            self.text.setText(f"📱  {tr(text)}" + (f" ({n})" if n > 1 else ""))
            self.open_btn.setText(tr(button))

    def dismiss(self):
        key = self.waiting[0][0] if self.waiting else None
        self.waiting = [w for w in self.waiting if w[0] != key]
        self.refresh()

    def open_next(self):
        self.refresh()
        if not self.waiting:
            return
        key = self.waiting[0][0]
        scr = self.win.screens[key]
        self.win.go(key)
        if self.win.stack.currentWidget() is not scr:
            self.refresh()   # the licence does not allow it now: go() has said why, the photo keeps waiting
            return
        now = self._take(key)
        self.refresh()
        if key != "print_inbox":   # Print inbox lists the folder itself
            for _, path, side in now:
                scr.bar.take_phone_file(path, side)

    def _take(self, key: str) -> list[tuple[str, str, str]]:
        """What opens together. A second front (or passport photo) may be the next customer: it waits for another press."""
        now, rest, sides = [], [], set()
        full = False
        for w in self.waiting:
            if w[0] != key:
                rest.append(w)
                continue
            full = full or (key in ("id_copy", "passport") and w[2] in sides)
            (rest if full else now).append(w)
            sides.add(w[2])
        self.waiting = rest
        return now
