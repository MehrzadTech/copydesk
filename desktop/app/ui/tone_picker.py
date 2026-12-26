"""Tone picker: a row of live thumbnails, one per preset, plus a strength slider.

The counter sees the customer's own card or page with each correction already applied, taps the
one that looks right, and the full-size copy is made with it before printing."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QHBoxLayout, QLabel, QScrollArea, QSlider, QToolButton,
                               QVBoxLayout, QWidget)

from ..modules import tone
from . import theme as T

THUMB = QSize(118, 80)


class TonePicker(QWidget):
    changed = Signal(str, float)  # preset id, strength 0..1

    def __init__(self, ctx=None, kind: str = "card", parent=None):
        super().__init__(parent)
        self.ctx, self.kind = ctx, kind
        self.presets = tone.presets_for(kind)
        self.src: np.ndarray | None = None
        self.picked_by_hand = False
        default = "standard" if kind == "card" else "remove_shadow"
        if ctx is not None:
            default = ctx.db.get(f"tone_{kind}", default) or default
        self.preset = default if default in tone.BY_ID else self.presets[0].id
        self.strength = 1.0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.hint = T.label("Capture a picture to see each correction on it.", "Muted", wrap=True)
        top.addWidget(self.hint, 1)
        self.auto = QCheckBox("Suggest for each new picture")
        self.auto.setChecked(True if ctx is None else ctx.db.get(f"tone_{kind}_auto", "1") == "1")
        self.auto.toggled.connect(self._auto_toggled)
        top.addWidget(self.auto)
        lay.addLayout(top)

        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QToolButton] = {}
        for p in self.presets:
            b = QToolButton()
            b.setText(p.name)
            b.setToolTip(p.hint)
            b.setCheckable(True)
            b.setIconSize(THUMB)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setFixedWidth(THUMB.width() + 14)
            b.setStyleSheet("QToolButton { background: white; border: 1px solid #DDE2EC; border-radius: 8px; "
                            "padding: 4px; font-size: 11px; } QToolButton:checked { border: 2px solid #2447A8; "
                            "background: #E6EEFF; font-weight: 600; }")
            b.clicked.connect(lambda _=False, pid=p.id: self._pick(pid, by_hand=True))
            self.group.addButton(b)
            self.buttons[p.id] = b
            rl.addWidget(b)
        rl.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(row)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedHeight(THUMB.height() + 58)
        lay.addWidget(scroll)

        sl = QHBoxLayout()
        sl.addWidget(QLabel("Strength"))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setValue(100)
        self.slider.sliderReleased.connect(self._strength)
        self.slider.valueChanged.connect(lambda v: self.pct.setText(f"{v}%"))
        self.pct = QLabel("100%")
        self.pct.setFixedWidth(40)
        sl.addWidget(self.slider, 1)
        sl.addWidget(self.pct)
        lay.addLayout(sl)
        self.buttons[self.preset].setChecked(True)

    # ---- public
    def set_source(self, img: np.ndarray | None, new_picture: bool = True) -> None:
        """Show every preset on this picture. A new picture may get the suggested preset."""
        self.src = img
        if img is None:
            for b in self.buttons.values():
                b.setIcon(QIcon())
            self.hint.setText("Capture a picture to see each correction on it.")
            return
        small = tone.preview(img, "original", 1.0, 360)
        for p in self.presets:
            self.buttons[p.id].setIcon(QIcon(T.bgr_to_pixmap(tone.apply(small, p.id), THUMB.width(), THUMB.height())))
        sug = tone.suggest(img, self.kind)
        if sug not in self.buttons:
            sug = self.presets[0].id
        self.hint.setText(f"Suggested: {tone.BY_ID[sug].name}. Tap a picture to use that correction.")
        if new_picture and self.auto.isChecked() and not self.picked_by_hand:
            self._pick(sug, by_hand=False)

    def reset_choice(self) -> None:
        """New customer: let the next picture choose its own suggestion again."""
        self.picked_by_hand = False

    def apply(self, img: np.ndarray) -> np.ndarray:
        return tone.apply(img, self.preset, self.strength)

    def is_colour(self) -> bool:
        return self.preset not in ("grey_clean", "bw_text")

    # ---- internals
    def _pick(self, pid: str, by_hand: bool) -> None:
        self.preset = pid
        self.buttons[pid].setChecked(True)
        if by_hand:
            self.picked_by_hand = True
            if self.ctx is not None:
                self.ctx.db.set(f"tone_{self.kind}", pid)
        self.changed.emit(self.preset, self.strength)

    def _strength(self) -> None:
        self.strength = self.slider.value() / 100.0
        self.changed.emit(self.preset, self.strength)

    def _auto_toggled(self, on: bool) -> None:
        if self.ctx is not None:
            self.ctx.db.set(f"tone_{self.kind}_auto", "1" if on else "0")
