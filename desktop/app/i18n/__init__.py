"""Screen language for the desktop app: English (default), Roman Urdu, Urdu and Sindhi.

The English text in the code is the key. Each language has a JSON file of English -> translation.
Text that has no translation stays in English, so a missing line never breaks a screen.

Two ways text gets translated:
- the theme helpers (buttons, labels, page headers, cards, message boxes) call tr();
- every window and dialog is walked once when it is first shown, so form labels, tabs, table headers,
  check boxes, tips and placeholders written straight with Qt are translated too.
Lists whose text is also a value (combo boxes) are left alone.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

K_LANG = "ui_language"
LANGUAGES = [("en", "English"), ("ru", "Roman Urdu"), ("ur", "اردو"), ("sd", "سنڌي")]
RTL = {"ur", "sd"}

_lang = "en"
_tables: dict[str, dict[str, str]] = {}
_SPLIT = re.compile(r"^([^A-Za-z0-9(“\"]*)(.*?)(\s*)$", re.S)


def _table(lang: str) -> dict[str, str]:
    if lang not in _tables:
        p = Path(__file__).with_name(f"{lang}.json")
        try:
            _tables[lang] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except ValueError:
            _tables[lang] = {}
    return _tables[lang]


def current() -> str:
    return _lang


def label_of(row) -> str:
    """A rate's name in the screen language: the Urdu name for Urdu and Sindhi screens when the shop has one."""
    try:
        if _lang in RTL and row["label_ur"]:
            return row["label_ur"]
    except (KeyError, IndexError):
        pass
    return row["label_en"]


def is_rtl() -> bool:
    return _lang in RTL


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in dict(LANGUAGES) else "en"


def load_from(db) -> str:
    """Reads this PC's choice; a shop set up in Urdu or Sindhi before 0.6 starts in that language."""
    lang = db.get(K_LANG)
    if not lang:
        s = db.shop()
        lang = "en"
        if s is not None and s["language"] in ("ur", "sd"):
            lang = s["language"]
    set_language(lang)
    return _lang


def tr(text: str, lang: str | None = None) -> str:
    """In the screen language, or in `lang` for something a customer takes away."""
    lang = lang or _lang
    if lang == "en" or not text or not isinstance(text, str):
        return text
    t = _table(lang)
    if text in t:
        return t[text]
    if "\n" in text:
        return "\n".join(tr(x, lang) for x in text.split("\n"))
    m = _SPLIT.match(text)
    if not m:
        return text
    pre, core, post = m.groups()
    got = t.get(core)
    return f"{pre}{got}{post}" if got else text


# ---------------------------------------------------------------- Qt

_DONE = "_cd_i18n"


def translate_tree(root) -> None:
    """Translates the fixed text of a window or dialog and everything in it (once per widget)."""
    if _lang == "en" or root is None:
        return
    from PySide6.QtWidgets import (QAbstractButton, QGroupBox, QLabel, QLineEdit, QPlainTextEdit, QTableWidget,  # noqa: PLC0415
                                   QTabWidget, QWidget)
    widgets = [root, *root.findChildren(QWidget)]
    for w in widgets:
        if w.property(_DONE):
            continue
        w.setProperty(_DONE, True)
        if w.toolTip():
            w.setToolTip(tr(w.toolTip()))
        if isinstance(w, QLabel):
            if w.text():
                w.setText(tr(w.text()))
        elif isinstance(w, QAbstractButton):
            if w.text():
                w.setText(tr(w.text()))
        elif isinstance(w, QGroupBox):
            w.setTitle(tr(w.title()))
        elif isinstance(w, QLineEdit):
            if w.placeholderText():
                w.setPlaceholderText(tr(w.placeholderText()))
        elif isinstance(w, QPlainTextEdit):
            if w.placeholderText():
                w.setPlaceholderText(tr(w.placeholderText()))
        elif isinstance(w, QTabWidget):
            for i in range(w.count()):
                w.setTabText(i, tr(w.tabText(i)))
        elif isinstance(w, QTableWidget):
            for i in range(w.columnCount()):
                it = w.horizontalHeaderItem(i)
                if it is not None and it.text():
                    it.setText(tr(it.text()))
        if w.isWindow() and w.windowTitle():
            w.setWindowTitle(tr(w.windowTitle()))


def install(app) -> None:
    """Sets the layout direction and fonts, and translates each window when it is first shown."""
    from PySide6.QtCore import QEvent, QObject, Qt  # noqa: PLC0415
    from PySide6.QtWidgets import QWidget  # noqa: PLC0415

    if _lang in RTL:
        from ..ui.theme import QSS_RTL  # noqa: PLC0415
        app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        app.setStyleSheet(app.styleSheet() + QSS_RTL)
    if _lang == "en":
        return
    _patch_setters()

    class _Filter(QObject):
        def eventFilter(self, obj, ev):  # noqa: N802
            if ev.type() == QEvent.Type.Show and isinstance(obj, QWidget):
                try:
                    translate_tree(obj)
                except Exception:  # noqa: BLE001  (a missed translation must never break a screen)
                    pass
            return False

    app._cd_i18n_filter = _Filter(app)
    app.installEventFilter(app._cd_i18n_filter)


def _patch_setters() -> None:
    """Text that screens set later (refresh, status lines) goes through tr() as well."""
    from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel, QLineEdit, QTabWidget, QTableWidget, QWidget  # noqa: PLC0415
    if getattr(QLabel, "_cd_patched", False):
        return

    def wrap(cls, name, pos=0):
        orig = getattr(cls, name)

        def f(self, *a):
            a = list(a)
            if len(a) > pos and isinstance(a[pos], str):
                a[pos] = tr(a[pos])
            return orig(self, *a)
        setattr(cls, name, f)

    wrap(QLabel, "setText")
    wrap(QAbstractButton, "setText")
    wrap(QGroupBox, "setTitle")
    wrap(QLineEdit, "setPlaceholderText")
    wrap(QWidget, "setToolTip")
    wrap(QWidget, "setWindowTitle")
    wrap(QTabWidget, "addTab", 1)
    wrap(QTabWidget, "setTabText", 1)
    orig_h = QTableWidget.setHorizontalHeaderLabels
    QTableWidget.setHorizontalHeaderLabels = lambda self, labels: orig_h(self, [tr(x) for x in labels])
    QLabel._cd_patched = True
