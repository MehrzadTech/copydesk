"""Forms library and Urdu typing pad."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QBuffer, QEvent, QIODevice, QObject, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QTextBrowser, QVBoxLayout, QWidget)

from ...devices import printers
from ...modules import print_check as PC
from ...modules.bills import counter as C
from ...modules.forms import forms as F
from ...modules.forms import render_qt
from ...modules.urdu_typing.phonetic import map_char
from .. import theme as T
from ..preview import DocPreview
from ..responsive import PageScroll, WrapRow
from ..dialogs import PrintOptions


class PhoneticFilter(QObject):
    """Types Urdu/Sindhi letters from Roman keys while enabled."""

    def __init__(self, lang="ur"):
        super().__init__()
        self.enabled = True
        self.lang = lang

    def eventFilter(self, obj, ev):
        if self.enabled and ev.type() == QEvent.Type.KeyPress:
            t = ev.text()
            mods = ev.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
            if len(t) == 1 and t.isprintable() and not mods and t != " ":
                mapped = map_char(t, self.lang)
                if mapped != t:
                    obj.insert(mapped) if isinstance(obj, QLineEdit) else obj.insertPlainText(mapped)
                    return True
        return False


class FormsScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.tpl: F.Template | None = None
        self.inputs: dict[str, QWidget] = {}
        self.phon = PhoneticFilter()
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        c1, l1 = T.card(title="Forms library")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search: darkhwast, halaf nama, leave, رخصت")
        self.search.textChanged.connect(self._list)
        l1.addWidget(self.search)
        row = WrapRow()
        self.cat = QComboBox()
        self.cat.addItem("All folders", None)
        for r in ctx.catalog.q("SELECT * FROM form_category ORDER BY name_en"):
            self.cat.addItem(r["name_en"], r["id"])
        self.lang = QComboBox()
        self.lang.addItem("All languages", None)
        for k, v in F.LANG_NAMES.items():
            self.lang.addItem(v, k)
        self.cat.currentIndexChanged.connect(self._list)
        self.lang.currentIndexChanged.connect(self._list)
        row.addWidget(self.cat, 1, 130)
        row.addWidget(self.lang, 1, 110)
        l1.addLayout(row)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._pick)
        l1.addWidget(self.list, 1)
        l1.addWidget(T.label("Plain templates written by Mehrzad Technologies. No official logos, letterheads or "
                             "certificate designs. Affidavits are text only: the customer signs before an oath "
                             "commissioner.", "Muted", wrap=True))
        root.addWidget(c1, 0, 290)

        c2, l2 = T.card(title="Fill the blanks")
        self.title = T.label("Pick a form", "H2")
        self.title.setWordWrap(True)
        l2.addWidget(self.title)
        self.phon_box = QCheckBox("Phonetic Urdu/Sindhi keyboard (type Roman letters)")
        self.phon_box.setChecked(True)
        self.phon_box.toggled.connect(lambda v: setattr(self.phon, "enabled", v))
        l2.addWidget(self.phon_box)
        self.form_host = QWidget()
        self.form = QFormLayout(self.form_host)
        sc = PageScroll(self.form_host)
        l2.addWidget(sc, 1)
        self.header = QCheckBox("Print shop name small at the top")
        l2.addWidget(self.header)
        root.addWidget(c2, 0, 360)

        c3, l3 = T.card(title="Preview")
        self.preview = QTextBrowser()
        l3.addWidget(self.preview, 1)
        acts = WrapRow()
        acts.addWidget(T.button("Save PDF", "", self._pdf))
        acts.addWidget(T.button("Save .docx", "", self._docx))
        acts.addStretch(1)
        acts.addWidget(T.button("Print", "primary", self._print))
        l3.addLayout(acts)
        root.addWidget(c3, 1, 340)

    def showEvent(self, e):
        if self.list.count() == 0:
            self._list()
        super().showEvent(e)

    def _list(self):
        self.list.clear()
        for t in F.search(self.ctx.catalog, self.search.text(), self.cat.currentData(), self.lang.currentData()):
            it = QListWidgetItem(f"{t.title}   ·   {F.LANG_NAMES.get(t.language, t.language)}")
            it.setData(Qt.ItemDataRole.UserRole, t)
            if t.rtl:
                it.setFont(T.urdu_font(13))
            self.list.addItem(it)

    def _pick(self, it, _prev=None):
        if not it:
            return
        self.tpl = it.data(Qt.ItemDataRole.UserRole)
        self.title.setText(self.tpl.title)
        while self.form.rowCount():
            self.form.removeRow(0)
        self.inputs = {}
        vals = F.default_values(self.tpl)
        self.phon.lang = self.tpl.language
        for f in self.tpl.fields:
            if f.get("type") == "multiline":
                w = QPlainTextEdit(vals[f["key"]])
                w.setFixedHeight(80)
                w.textChanged.connect(self._render)
            else:
                w = QLineEdit(vals[f["key"]])
                w.textChanged.connect(self._render)
            if self.tpl.rtl:
                w.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                w.setFont(T.urdu_font(13))
                w.installEventFilter(self.phon)
            self.inputs[f["key"]] = w
            self.form.addRow(f["label"], w)
        self.phon_box.setVisible(self.tpl.rtl)
        self._render()

    def _values(self) -> dict[str, str]:
        out = {}
        for k, w in self.inputs.items():
            out[k] = w.toPlainText() if isinstance(w, QPlainTextEdit) else w.text()
        return out

    def _text(self) -> str:
        return F.fill(self.tpl, self._values())

    def _shop_header(self) -> str:
        s = self.ctx.db.shop()
        return f"{s['name']}, {s['city']}" if (self.header.isChecked() and s) else ""

    def _render(self):
        if self.tpl:
            self.preview.setHtml(render_qt.to_html(self.tpl, self._text(), self._shop_header()))

    def _out(self, ext):
        return self.ctx.token_folder() / f"form-{self.tpl.id}-{datetime.now():%H%M%S}.{ext}"

    def _charge(self):
        try:
            self.ctx.add_line("form_typing", 1, f"Form: {self.tpl.title[:40]}", "counter")
        except C.CounterError as e:
            T.warn(self, str(e))

    def _pdf(self, quiet=False):
        if not self.tpl:
            return None
        try:
            out = render_qt.render_pdf(self.tpl, self._text(), self._out("pdf"), self._shop_header())
        except C.CounterError as e:
            T.warn(self, str(e))
            return None
        self.ctx.register(out, "form")
        self._charge()
        if not quiet:
            T.info(self, f"Saved to the token folder:\n{out}")
        return out

    def _docx(self):
        if not self.tpl:
            return
        out = F.render_docx(self.tpl, self._text(), self._out("docx"), self._shop_header())
        self.ctx.register(out, "form")
        self._charge()
        T.info(self, f"Saved to the token folder:\n{out}")

    def _print(self):
        if not self.tpl:
            return
        dlg = PrintOptions(self.ctx, self, colour=False, service="form_print")
        if dlg.exec():
            out = self._pdf(quiet=True)
            if out:
                o = dlg.opts
                try:
                    printers.print_pdf(out, o["printer"], False, "none", o["copies"], count=PC.extra_copies(out, o["copies"]))
                except printers.PrintError as e:
                    T.warn(self, str(e))


class UrduPadScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx = ctx
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.addWidget(T.page_header("Urdu / Sindhi typing", "Type with Roman keys: a→ا b→ب p→پ t→ت T→ٹ j→ج c→چ "
                                     "x→ش g→گ k→ک y→ی i→ے h→ہ N→ں. Turn phonetic off to use a Windows Urdu keyboard."))
        row = WrapRow()
        self.lang = QComboBox()
        self.lang.addItem("اردو  Urdu", "ur")
        self.lang.addItem("سنڌي  Sindhi", "sd")
        self.phon = PhoneticFilter()
        self.lang.currentIndexChanged.connect(lambda _: setattr(self.phon, "lang", self.lang.currentData()))
        self.pbox = QCheckBox("Phonetic keyboard")
        self.pbox.setChecked(True)
        self.pbox.toggled.connect(lambda v: setattr(self.phon, "enabled", v))
        self.title = QLineEdit()
        self.title.setPlaceholderText("Heading (optional)")
        self.title.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.title.setFont(T.urdu_font(13))
        self.title.installEventFilter(self.phon)
        row.addWidget(self.lang)
        row.addWidget(self.pbox)
        row.addWidget(self.title, 1, 240)
        root.addLayout(row)
        self.edit = QPlainTextEdit()
        self.edit.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.edit.setFont(T.urdu_font(18))
        self.edit.installEventFilter(self.phon)
        body = WrapRow(spacing=14, fill=True)
        body.addWidget(self.edit, 1, 420)
        pc, pl = T.card(title="Preview", sub="A4 at print scale")
        self.preview = DocPreview("Type to see the page here", 360)
        pl.addWidget(self.preview, 1)
        body.addWidget(pc, 0, 340)
        root.addLayout(body, 1)
        self.showing = QTimer(self)
        self.showing.setSingleShot(True)
        self.showing.timeout.connect(self._show)
        self.edit.textChanged.connect(lambda: self.showing.start(350))
        self.title.textChanged.connect(lambda: self.showing.start(350))
        self.lang.currentIndexChanged.connect(lambda: self.showing.start(350))
        acts = WrapRow()
        self.pages = T.label("", "Muted")
        acts.addWidget(self.pages)
        acts.addStretch(1)
        acts.addWidget(T.button("Save PDF", "", self._pdf))
        acts.addWidget(T.button("Save .docx", "", self._docx))
        acts.addWidget(T.button("Print", "primary", self._print))
        root.addLayout(acts)

    def _tpl(self) -> F.Template:
        body = (f"# {self.title.text()}\n\n" if self.title.text().strip() else "") + self.edit.toPlainText()
        return F.Template("urdu-pad", "pad", self.lang.currentData(), self.title.text() or "Urdu composing", "", [],
                          body.replace("{", "(").replace("}", ")"))

    def _show(self):
        """The page as Save PDF and Print make it."""
        if not self.edit.toPlainText().strip() and not self.title.text().strip():
            self.preview.clear()
            return
        t = self._tpl()
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        render_qt.render_pdf(t, t.body, buf)
        self.preview.show_pdf(bytes(buf.data()), keep_page=True)

    def _out(self, ext):
        return self.ctx.token_folder() / f"urdu-{datetime.now():%H%M%S}.{ext}"

    def _charge(self):
        self.ctx.add_line("urdu_typing", 1, "Urdu composing", "counter")

    def _pdf(self, quiet=False):
        if not self.edit.toPlainText().strip():
            T.warn(self, "Type something first.")
            return None
        try:
            t = self._tpl()
            out = render_qt.render_pdf(t, t.body, self._out("pdf"))
            self.ctx.register(out, "form")
            self._charge()
        except C.CounterError as e:
            T.warn(self, str(e))
            return None
        if not quiet:
            T.info(self, f"Saved to the token folder:\n{out}")
        return out

    def _docx(self):
        if not self.edit.toPlainText().strip():
            return
        t = self._tpl()
        out = F.render_docx(t, t.body, self._out("docx"))
        self.ctx.register(out, "form")
        self._charge()
        T.info(self, f"Saved to the token folder:\n{out}")

    def _print(self):
        dlg = PrintOptions(self.ctx, self, colour=False, service="form_print")
        if dlg.exec():
            out = self._pdf(quiet=True)
            if out:
                try:
                    printers.print_pdf(out, dlg.opts["printer"], False, "none", dlg.opts["copies"],
                                       count=PC.extra_copies(out, dlg.opts["copies"]))
                except printers.PrintError as e:
                    T.warn(self, str(e))
