"""School paper maker: type or paste the questions, see the pages, print the papers and the answer key."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QCompleter, QDialog, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QLineEdit, QListWidget, QMenu, QPlainTextEdit, QPushButton,
                               QRadioButton, QSpinBox, QTabWidget, QTextEdit, QVBoxLayout, QWidget, QWidgetAction)

from ...devices import printers
from ...i18n import tr
from ...modules import rates as R
from ...modules import school_paper as SP
from ...modules import school_paper_qt as SQ
from ...modules.bills import counter as C
from ...modules.forms.forms import LANG_NAMES
from .. import theme as T
from ..dialogs import PrintOptions, print_two_sided
from ..preview import DocPreview
from ..responsive import AutoGrid, WrapRow, shrinkable
from .extra import _row, _table
from .forms_screen import PhoneticFilter

SYMBOLS = "× ÷ ± = ≠ < > ≤ ≥ √ ² ³ ⁿ ½ ¼ ¾ π θ α β ° ℃ ∠ △ ∴ → ₂ ₃ ₄ %".split()
TABS = {"mcq": "MCQs", "short": "Short questions", "long": "Long questions"}


class SectionTab(QWidget):
    """The questions of one section: a list, and boxes for the question that is picked. Typing is kept at once."""

    changed = Signal()

    def __init__(self, kind: str, phon: PhoneticFilter):
        super().__init__()
        self.kind, self.phon = kind, phon
        self.sec = SP.Section(kind)
        self.rtl = False
        self._busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        top = WrapRow()
        self.marks = QDoubleSpinBox()
        self.marks.setRange(0, 100)
        self.marks.setDecimals(1)
        self.marks.setSingleStep(0.5)
        self.attempt = QSpinBox()
        self.attempt.setRange(0, 200)
        self.attempt.setSpecialValueText(tr("All"))
        self.lines = QSpinBox()
        self.lines.setRange(0, 30)
        for text, w in (("Marks each", self.marks), ("How many to answer", self.attempt), ("Lines to write on", self.lines)):
            if w is self.lines and kind == "mcq":
                continue
            top.addWidget(T.label(text))
            top.addWidget(w)
            w.valueChanged.connect(self._settings)
        lay.addLayout(top)

        self.list = shrinkable(QListWidget(), 120)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.currentRowChanged.connect(self._show)
        lay.addWidget(self.list, 1)

        acts = WrapRow()
        acts.addWidget(T.button("New question", "primary", self.add, "Ctrl+Enter does the same while you type"))
        acts.addWidget(T.button("Paste questions…", "", self._paste, "Many at once, from Word or WhatsApp"))
        acts.addStretch(1)
        acts.addWidget(T.button("↑", "", lambda: self._move(-1), "Move up"))
        acts.addWidget(T.button("↓", "", lambda: self._move(1), "Move down"))
        acts.addWidget(T.button("Delete", "", self._delete, "Delete this question"))
        lay.addLayout(acts)

        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Question. Press Enter for a second line, for example the same question in Urdu.")
        self.text.setTabChangesFocus(True)
        self.text.setFixedHeight(78)
        self.text.textChanged.connect(self._typed)
        lay.addWidget(self.text)
        self.options: list[QLineEdit] = []
        self.right = QButtonGroup(self)
        if kind == "mcq":
            grid = AutoGrid(cell=210, most=2)
            for i in range(SP.MAX_OPTIONS):
                box = QWidget()
                row = QHBoxLayout(box)
                row.setContentsMargins(0, 0, 0, 0)
                r = QRadioButton()
                r.setToolTip(tr("Tick the right answer"))
                self.right.addButton(r, i)
                e = QLineEdit()
                e.textChanged.connect(self._typed)
                row.addWidget(r)
                row.addWidget(e, 1)
                self.options.append(e)
                grid.addWidget(box)
            self.right.idClicked.connect(self._typed)
            lay.addLayout(grid)
            lay.addWidget(T.label("Tick the circle beside the right answer. It is printed only on the answer key.", "Muted", wrap=True))
        self.answer = QLineEdit()
        self.answer.setPlaceholderText("Answer for the answer key (if you want one)")
        self.answer.textChanged.connect(self._typed)
        if kind != "mcq":
            lay.addWidget(self.answer)
        else:
            self.answer.setParent(self)
            self.answer.hide()
        for w in self.inputs:
            w.installEventFilter(phon)

    @property
    def inputs(self) -> list[QWidget]:
        return [self.text, *self.options, self.answer]

    # ---- the paper gives its section
    def load(self, sec: SP.Section, lang: str):
        self.sec = sec
        self.set_language(lang)
        self._busy = True
        self.marks.setValue(sec.marks)
        self.attempt.setValue(sec.attempt)
        self.lines.setValue(sec.lines)
        self._busy = False
        if not sec.questions:
            sec.questions.append(SP.Question())
        self._fill(0)

    def set_language(self, lang: str):
        self.rtl = lang in SP.RTL
        for w in self.inputs:
            w.setLayoutDirection(Qt.LayoutDirection.RightToLeft if self.rtl else Qt.LayoutDirection.LeftToRight)
        for e, k in zip(self.options, SP.WORDS[lang]["options"]):
            e.setPlaceholderText(f"({k})")

    def _line(self, i: int) -> str:
        q = self.sec.questions[i]
        first = q.text.strip().split("\n")[0]
        note = f"   ·   {tr('right answer not ticked')}" if self.kind == "mcq" and not q.empty and not SP.right_option(q) else ""
        return f"{i + 1}.  {first or tr('(empty)')}{note}"

    def _fill(self, pick: int):
        self._busy = True
        self.list.clear()
        self.list.addItems([self._line(i) for i in range(len(self.sec.questions))])
        self._busy = False
        self.list.setCurrentRow(max(0, min(pick, len(self.sec.questions) - 1)))

    @property
    def cur(self) -> SP.Question | None:
        i = self.list.currentRow()
        return self.sec.questions[i] if 0 <= i < len(self.sec.questions) else None

    def _show(self, _row: int):
        q = self.cur
        if self._busy or q is None:
            return
        self._busy = True
        self.text.setPlainText(q.text)
        for i, e in enumerate(self.options):
            e.setText(q.options[i] if i < len(q.options) else "")
        self.right.setExclusive(False)
        for b in self.right.buttons():
            b.setChecked(self.right.id(b) == q.right)
        self.right.setExclusive(True)
        self.answer.setText(q.answer)
        self._busy = False

    # ---- typing
    def _typed(self, *_):
        q = self.cur
        if self._busy or q is None:
            return
        q.text = self.text.toPlainText()
        if self.kind == "mcq":
            q.options = [e.text() for e in self.options]
            q.right = self.right.checkedId()
        else:
            q.answer = self.answer.text()
        self.list.currentItem().setText(self._line(self.list.currentRow()))
        self.changed.emit()

    def _settings(self, *_):
        if self._busy:
            return
        self.sec.marks, self.sec.attempt, self.sec.lines = self.marks.value(), self.attempt.value(), self.lines.value()
        self.changed.emit()

    def add(self):
        qs = self.sec.questions
        at = self.list.currentRow() + 1
        if self.cur is not None and self.cur.empty:   # one empty question is enough
            at -= 1
        else:
            qs.insert(at, SP.Question())
        self._fill(at)
        self.text.setFocus()

    def _delete(self):
        i = self.list.currentRow()
        if not 0 <= i < len(self.sec.questions):
            return
        del self.sec.questions[i]
        if not self.sec.questions:
            self.sec.questions.append(SP.Question())
        self._fill(i)
        self.changed.emit()

    def _move(self, by: int):
        i, qs = self.list.currentRow(), self.sec.questions
        if 0 <= i < len(qs) and 0 <= i + by < len(qs):
            qs[i], qs[i + by] = qs[i + by], qs[i]
            self._fill(i + by)
            self.changed.emit()

    def _paste(self):
        d = PasteDialog(self.kind, self)
        if d.exec():
            self.take(d.found())

    def take(self, questions: list[SP.Question]):
        if not questions:
            return
        self.sec.questions[:] = self.sec.asked + questions
        self._fill(len(self.sec.questions) - len(questions))
        self.changed.emit()


class PasteDialog(QDialog):
    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setWindowTitle(tr("Paste questions"))
        self.resize(720, 560)
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Copy the questions in Word or WhatsApp and paste them here. Put each option as a) b) c) d), a star * on "
                              "the right one, or a line “Answer: b” under it." if kind == "mcq" else
                              "Copy the questions in Word or WhatsApp and paste them here, each with its number or on its own line. "
                              "A line “Answer: …” goes to the answer key.", "Muted", wrap=True))
        self.edit = QTextEdit()
        self.edit.setAcceptRichText(False)
        self.edit.textChanged.connect(self._count)
        lay.addWidget(self.edit, 1)
        row = QHBoxLayout()
        self.note = T.label("", "H2")
        row.addWidget(self.note, 1)
        row.addWidget(T.button("Cancel", "", self.reject))
        self.ok = T.button("Add them", "primary", self.accept)
        row.addWidget(self.ok)
        lay.addLayout(row)
        clip = QApplication.clipboard().text()
        if len(clip.strip().split("\n")) > 1:
            self.edit.setPlainText(clip)
        self._count()

    def found(self) -> list[SP.Question]:
        return SP.parse(self.edit.toPlainText(), self.kind)

    def _count(self):
        qs = self.found()
        text = tr("Questions found: {n}").format(n=len(qs))
        if self.kind == "mcq" and qs:
            text += "  ·  " + tr("right answer marked: {n}").format(n=sum(1 for q in qs if SP.right_option(q)))
        self.note.setText(text)
        self.ok.setEnabled(bool(qs))


class SavedDialog(QDialog):
    """Papers typed before. picked: (id, make a copy)."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx, self.picked = ctx, None
        self.deleted: set[int] = set()
        self.setWindowTitle(tr("Saved papers"))
        self.resize(820, 520)
        lay = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search: school, class, subject")
        self.search.textChanged.connect(self._load)
        lay.addWidget(self.search)
        self.t = _table(["School", "Class", "Subject", "Exam", "Last change"], 0)
        self.t.doubleClicked.connect(lambda *_: self._pick(False))
        lay.addWidget(self.t, 1)
        row = WrapRow()
        row.addWidget(T.button("Delete", "danger", self._delete))
        row.addStretch(1)
        row.addWidget(T.button("Close", "", self.reject))
        row.addWidget(T.button("Make a copy", "", lambda: self._pick(True), "For another class or the next term. The old paper stays."))
        row.addWidget(T.button("Open", "primary", lambda: self._pick(False)))
        lay.addLayout(row)
        self._load()

    def _load(self):
        self.t.setRowCount(0)
        for r in SP.saved(self.ctx.db, self.search.text()):
            _row(self.t, [r["school"], r["class"], r["subject"], r["exam"], r["updated_at"][:16].replace("T", " ")], r["id"])
        if self.t.rowCount():
            self.t.selectRow(0)

    def _id(self) -> int | None:
        r = self.t.currentRow()
        return self.t.item(r, 0).data(Qt.ItemDataRole.UserRole) if r >= 0 else None

    def _pick(self, copy: bool):
        if self._id() is None:
            T.warn(self, "Pick a paper first.")
            return
        self.picked = (self._id(), copy)
        self.accept()

    def _delete(self):
        i = self._id()
        if i is not None and T.ask(self, "Delete this paper? It can't be brought back."):
            SP.delete(self.ctx.db, i)
            self.deleted.add(i)
            self._load()


class SchoolPaperScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.paper, self.paper_id = SP.Paper(), None
        self.pages = self.key_pages = 0
        self._busy = False
        self.phon = PhoneticFilter()
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 12, 20, 12)

        c1, l1 = T.card(margins=12)
        top = WrapRow()
        self.lang = QComboBox()
        for k in ("en", "ur", "sd"):
            self.lang.addItem(LANG_NAMES[k], k)
        self.lang.setToolTip(tr("Language of the paper"))
        self.lang.currentIndexChanged.connect(self._language)
        self.phon_box = QCheckBox("Type Urdu with English keys")
        self.phon_box.setChecked(True)
        self.phon_box.toggled.connect(lambda _: self._keys())
        top.addWidget(self.lang)
        top.addWidget(self.phon_box)
        top.addStretch(1)
        self.symbols = T.button("√ ² ½", "", None, "Signs for maths and science")
        self.symbols.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # the cursor stays in the question
        self.symbols.clicked.connect(self._symbols)
        top.addWidget(self.symbols)
        top.addWidget(T.button("Saved papers…", "", self._saved))
        top.addWidget(T.button("New paper", "", self._new))
        l1.addLayout(top)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._details(), "Paper details")
        self.parts = {k: SectionTab(k, self.phon) for k in SP.KINDS}
        for k, w in self.parts.items():
            w.changed.connect(self._changed)
            self.tabs.addTab(w, TABS[k])
        l1.addWidget(self.tabs, 1)
        root.addWidget(c1, 1, 540)

        c2, l2 = T.card(margins=12)
        row = WrapRow()
        self.b_paper = T.button("Exam paper", "", lambda: self._look(False))
        self.b_key = T.button("Answer key", "", lambda: self._look(True))
        for b in (self.b_paper, self.b_key):
            b.setCheckable(True)
            b.setStyleSheet(f"QPushButton:checked {{ background: {T.PRI_LIGHT}; border: 2px solid {T.PRI}; font-weight: 600; }}")
            row.addWidget(b)
        self.b_paper.setChecked(True)
        row.addStretch(1)
        self.per = QComboBox()
        self.per.addItem(tr("2 on one A4"), 2)
        self.per.addItem(tr("1 on one A4"), 1)
        self.size = QComboBox()
        for k, v in (("auto", "Text: automatic"), ("small", "Text: small"), ("normal", "Text: normal"), ("big", "Text: big")):
            self.size.addItem(tr(v), k)
        for w in (self.per, self.size):
            w.currentIndexChanged.connect(self._look_changed)
            row.addWidget(w)
        l2.addLayout(row)
        self.preview = DocPreview("Type the questions to see the paper here", 300)
        l2.addWidget(self.preview, 1)
        self.sum = T.label("", "", wrap=True)
        l2.addWidget(self.sum)
        row = WrapRow()
        row.addWidget(T.label("How many students"))
        self.students = QSpinBox()
        self.students.setRange(1, 2000)
        self.students.setValue(30)
        self.students.valueChanged.connect(self._sum)
        row.addWidget(self.students)
        self.with_key = QCheckBox("Print the answer key too")
        self.with_key.setChecked(True)
        self.with_key.toggled.connect(self._sum)
        row.addWidget(self.with_key)
        l2.addLayout(row)
        row = WrapRow()
        self.typing = QCheckBox("Add typing to the bill")
        self.typing.setChecked(True)
        row.addWidget(self.typing)
        row.addStretch(1)
        row.addWidget(T.button("Save PDF", "", self._save_pdf))
        row.addWidget(T.button("Print", "primary", self._print))
        l2.addLayout(row)
        root.addWidget(c2, 1, 460)

        self.showing = QTimer(self)
        self.showing.setSingleShot(True)
        self.showing.timeout.connect(self._show)
        self.saving = QTimer(self)
        self.saving.setSingleShot(True)
        self.saving.timeout.connect(self._keep)
        self._open(SP.Paper(), None)

    def _details(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(12, 12, 12, 12)
        self.fields: dict[str, QLineEdit] = {}
        for key, name, hint in (("school", "School name", ""), ("exam", "Exam", "First term examination 2027"), ("klass", "Class", "5th"),
                                ("subject", "Subject", ""), ("time", "Time", "1 hour 30 minutes"), ("date", "Date", ""),
                                ("note", "Note for students", "")):
            e = QLineEdit()
            e.setPlaceholderText(hint)
            e.textChanged.connect(self._changed)
            e.installEventFilter(self.phon)
            self.fields[key] = e
            form.addRow(name, e)
        self.name_line = QCheckBox("Line for the student's name and roll number")
        self.name_line.toggled.connect(self._changed)
        form.addRow("", self.name_line)
        form.addRow("", T.label("Total marks are added up by themselves. Boxes left empty are not printed.", "Muted", wrap=True))
        return page

    # ---- open, new, saved
    def _open(self, p: SP.Paper, paper_id: int | None):
        self.saving.stop()
        self.paper, self.paper_id = p, paper_id
        self._busy = True
        self.lang.setCurrentIndex(self.lang.findData(p.lang))
        for k, e in self.fields.items():
            e.setText(getattr(p, k))
        self.name_line.setChecked(p.name_line)
        self.per.setCurrentIndex(self.per.findData(p.per_sheet))
        self.size.setCurrentIndex(self.size.findData(p.size))
        self.typing.setChecked(not p.typed)
        for k, w in self.parts.items():
            w.load(p.section(k), p.lang)
        self._busy = False
        self._directions()
        self._look(False)

    def _new(self):
        self._keep()
        self._open(SP.Paper(lang=self.paper.lang, per_sheet=self.paper.per_sheet), None)
        self.tabs.setCurrentIndex(0)
        self.fields["school"].setFocus()

    def _saved(self):
        self._keep()
        d = SavedDialog(self.ctx, self)
        ok = d.exec()
        if self.paper_id in d.deleted:
            self._open(SP.Paper(lang=self.paper.lang), None)
        if ok and d.picked:
            pid, copy = d.picked
            p = SP.load(self.ctx.db, pid)
            if copy:
                p.typed = False
            self._open(p, None if copy else pid)

    def _keep(self):
        """Saved by itself while typing, so nothing is lost in a rush."""
        self.saving.stop()
        if not self.paper.empty:
            self.paper_id = SP.save(self.ctx.db, self.paper, self.paper_id)

    def showEvent(self, e):
        self.fields["school"].setCompleter(QCompleter(SP.schools(self.ctx.db), self.fields["school"]))
        super().showEvent(e)

    def hideEvent(self, e):
        if self.saving.isActive():
            self._keep()
        super().hideEvent(e)

    def keyPressEvent(self, e):
        tab = self.tabs.currentWidget()
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and e.modifiers() & Qt.KeyboardModifier.ControlModifier \
                and isinstance(tab, SectionTab):
            tab.add()
            return
        super().keyPressEvent(e)

    # ---- changes
    def _changed(self, *_):
        if self._busy:
            return
        for k, e in self.fields.items():
            setattr(self.paper, k, e.text())
        self.paper.name_line = self.name_line.isChecked()
        self.showing.start(300)
        self.saving.start(1500)

    def _look_changed(self, *_):
        if self._busy:
            return
        self.paper.per_sheet, self.paper.size = self.per.currentData(), self.size.currentData()
        self._changed()

    def _language(self, *_):
        if self._busy:
            return
        self.paper.lang = self.lang.currentData()
        for w in self.parts.values():
            w.set_language(self.paper.lang)
        self._directions()
        self._changed()

    def _directions(self):
        for e in self.fields.values():
            e.setLayoutDirection(Qt.LayoutDirection.RightToLeft if self.paper.rtl else Qt.LayoutDirection.LeftToRight)
        self.phon_box.setVisible(self.paper.rtl)
        self._keys()

    def _keys(self):
        self.phon.lang = self.paper.lang
        self.phon.enabled = self.paper.rtl and self.phon_box.isChecked()

    def _symbols(self):
        box = QApplication.focusWidget()
        if not isinstance(box, (QLineEdit, QPlainTextEdit)) or not self.isAncestorOf(box):
            T.warn(self, "Click in a question first.")
            return
        menu, page = QMenu(self), QWidget()
        page.setFixedWidth(330)
        grid = AutoGrid(page, cell=44, most=6, spacing=4)
        grid.setContentsMargins(8, 8, 8, 8)
        for sign in SYMBOLS:
            b = QPushButton(sign)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, x=sign: (box.insert if isinstance(box, QLineEdit) else box.insertPlainText)(x))
            grid.addWidget(b)
        act = QWidgetAction(menu)
        act.setDefaultWidget(page)
        menu.addAction(act)
        menu.exec(self.symbols.mapToGlobal(self.symbols.rect().bottomLeft()))
        menu.deleteLater()

    # ---- preview
    def _look(self, key: bool):
        self.b_paper.setChecked(not key)
        self.b_key.setChecked(key)
        self._show()

    def _show(self):
        self.showing.stop()
        for i, (k, w) in enumerate(self.parts.items(), 1):
            n = len(w.sec.asked)
            self.tabs.setTabText(i, tr(TABS[k]) + (f" ({n})" if n else ""))
        self.pages = self.key_pages = 0
        if self.paper.empty:
            self.preview.clear()
        else:
            paper, self.pages = self._render(False)
            key, self.key_pages = self._render(True)
            self.preview.show_pdf(key if self.b_key.isChecked() else paper, keep_page=True)
        self._sum()

    def _render(self, key: bool) -> tuple[bytes, int]:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        n = SQ.render(self.paper, buf, key=key)
        return bytes(buf.data()), n

    @property
    def sheets(self) -> int:
        """Copies of each page."""
        return SP.sheets(self.paper.per_sheet, self.students.value())

    def _sum(self, *_):
        p = self.paper
        if not p.used:
            self.sum.setText("")
            return
        text = tr("Total marks: {m}. Pages to print: {n}.").format(
            m=SQ.number(p.total), n=self.pages * self.sheets + (self.key_pages if self.with_key.isChecked() else 0))
        if p.unmarked and self.with_key.isChecked():
            text += " " + tr("Right answer not ticked in {n} MCQs.").format(n=p.unmarked)
        self.sum.setText(text)

    # ---- output
    def _ready(self) -> bool:
        if not self.paper.used:
            T.warn(self, "Type the questions first.")
            return False
        self._show()
        self._keep()
        return True

    def _files(self, key: bool) -> list:
        """PDFs in the token folder: the paper, and the answer key by itself so it isn't given out by mistake."""
        folder, now = self.ctx.token_folder(), f"{datetime.now():%H%M%S}"
        out = [folder / f"paper-{now}.pdf"]
        SQ.render(self.paper, out[0])
        if key:
            out.append(folder / f"paper-{now}-answer-key.pdf")
            SQ.render(self.paper, out[1], key=True)
        for f in out:
            self.ctx.register(f, "form")
        return out

    def _charge_typing(self):
        if self.typing.isChecked():
            self.ctx.add_line("form_typing", 1, f"Paper typing: {self.paper.title[:40]}", "paper")
            self.paper.typed = True
            self.typing.setChecked(False)   # once is enough, also when it is opened again
            self._keep()

    def _save_pdf(self):
        if not self._ready():
            return
        try:
            files = self._files(True)
            self._charge_typing()
        except C.CounterError as e:
            T.warn(self, str(e))
            return
        T.info(self, tr("Saved to the token folder:") + f"\n{files[0].name}\n{files[1].name}")

    def _print(self):
        if not self._ready():
            return
        dlg = PrintOptions(self.ctx, self, duplex=self.pages > 1, colour=False, ask_copies=False)
        if dlg.exec():
            self.print_now(dlg.opts, dlg.two_sided)

    def print_now(self, o: dict, two_sided: bool):
        side = o["duplex"] if two_sided else "none"
        try:
            files = self._files(self.with_key.isChecked())
            sheet = files[0].with_name(files[0].stem + "-print.pdf")
            try:
                pages = SQ.render(self.paper, sheet, upright=True, duplex=side)
                if side == "none":
                    printers.print_pdf(sheet, o["printer"], o["colour"], "none", self.sheets)
                elif not print_two_sided(self, sheet, o["printer"], o["colour"], side, self.sheets):
                    T.warn(self, "Printing was stopped. Nothing was added to the bill.")
                    return
            finally:
                sheet.unlink(missing_ok=True)
            n = pages * self.sheets
            if len(files) > 1:
                n += printers.print_pdf(files[1], o["printer"], o["colour"], "none", 1)
            code = R.code_for(self.ctx.db, "colour_print" if o["colour"] else "bw_print", o["paper"])
            self.ctx.add_line(code, n, f"School paper: {self.paper.title[:40]}", "paper")
            self._charge_typing()
        except (printers.PrintError, C.CounterError) as e:
            T.warn(self, str(e))
