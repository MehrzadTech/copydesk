"""Wedding and visiting cards: pick a design, type the names, dates and places, then print, send or save."""
from __future__ import annotations

import copy
import uuid
from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from ...devices import printers
from ...i18n import tr
from ...modules import rates as R
from ...modules.bills import counter as C
from ...modules.cards import cards as K
from ...modules.cards import render
from .. import theme as T
from ..dialogs import PrintOptions, print_two_sided
from ..preview import DocPreview
from ..responsive import AutoGrid, ScrollColumn, WrapRow
from .forms_screen import PhoneticFilter
from .id_copy import NumberBox

LTR_FIELDS = {"phone", "email"}
FIELDS = {
    "wedding": [("name", "Groom's name"), ("partner", "Bride's name"), ("partner_father", "Bride's father"),
                ("hosts", "Invitation from"), ("phone", "Phone for reply")],
    "visiting": [("business", "Business name"), ("tagline", "Line under the name"), ("name", "Person's name"),
                 ("title", "Post or work"), ("phone", "Phone numbers"), ("email", "Email"), ("address", "Address"),
                 ("back", "Back of the card")],
}
SAMPLES = {
    ("wedding", "ur"): {"name": "محمد احمد", "partner": "عائشہ نور", "hosts": "محمد یوسف خان"},
    ("wedding", "en"): {"name": "Ahmed", "partner": "Ayesha", "hosts": "Mr. & Mrs. Yousuf Khan"},
    ("visiting", "ur"): {"business": "الفلاح اسٹور", "name": "محمد احمد", "title": "پروپرائٹر", "phone": "0300-0000000"},
    ("visiting", "en"): {"business": "Al-Falah Store", "name": "Muhammad Ahmed", "title": "Proprietor", "phone": "0300-0000000"},
}


class RecentCards(QDialog):
    """Cards made a short while ago, for a correction or more copies."""

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx, self.row = ctx, None
        self.setWindowTitle("Recent cards")
        self.resize(480, 460)
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Recent cards", "H2"))
        lay.addWidget(T.label("Kept on this PC only, and deleted after the same hours as other customer files (Settings, Privacy).",
                              "Muted", wrap=True))
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self._open())
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(T.button("Delete", "ghost", self._delete))
        row.addStretch(1)
        row.addWidget(T.button("Cancel", "", self.reject))
        row.addWidget(T.button("Open", "primary", self._open))
        lay.addLayout(row)
        self._load()

    def _load(self):
        self.list.clear()
        for r in K.recent(self.ctx.db):
            at = datetime.fromisoformat(r["at"])
            it = QListWidgetItem(f"{K.title(r['card'])}   ·   {tr(K.KIND_NAMES[r['card']['kind']])}   ·   {at:%d-%m %I:%M %p}")
            it.setData(Qt.ItemDataRole.UserRole, r)
            self.list.addItem(it)
        self.list.setCurrentRow(0)

    def _open(self):
        if self.list.currentItem():
            self.row = self.list.currentItem().data(Qt.ItemDataRole.UserRole)
            self.accept()

    def _delete(self):
        if self.list.currentItem():
            K.forget(self.ctx.db, self.list.currentItem().data(Qt.ItemDataRole.UserRole)["id"])
            self._load()


class EventRow(QWidget):
    """One event: tick, name, date, time and place."""

    def __init__(self, changed, phon):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        top = WrapRow()
        self.on = QCheckBox()
        self.on.setAccessibleName(tr("Event"))
        self.name, self.time = QComboBox(), QComboBox()
        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.date.setLayoutDirection(Qt.LayoutDirection.LeftToRight)   # before the format: Qt turns it round for Urdu
        self.date.setDisplayFormat("dd-MM-yyyy")
        self.venue = QLineEdit()
        self.venue.setPlaceholderText("Place: hall, road, city")
        self.venue.setAccessibleName(tr("Place: hall, road, city"))
        for box, name in ((self.name, "Event"), (self.time, "Time")):
            box.setEditable(True)
            box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            box.setAccessibleName(tr(name))
            box.lineEdit().installEventFilter(phon)
            box.editTextChanged.connect(changed)
        self.venue.installEventFilter(phon)
        self.date.dateChanged.connect(changed)
        self.venue.textChanged.connect(changed)
        self.on.toggled.connect(changed)
        top.addWidget(self.on)
        top.addWidget(self.name, 1, 110)
        top.addWidget(self.date, 0, 140)
        top.addWidget(self.time, 1, 140)
        lay.addLayout(top)
        lay.addWidget(self.venue)

    def fill(self, e: dict, language: str):
        for box, items, text in ((self.name, K.EVENTS, e["name"]), (self.time, K.TIMES, e["time"])):
            box.clear()
            box.addItems(items[language])
            box.setEditText(text)
        d = QDate.fromString(e["date"], Qt.DateFormat.ISODate)
        self.date.setDate(d if d.isValid() else QDate.currentDate().addDays(14))
        self.venue.setText(e["venue"])
        self.venue.setCursorPosition(0)
        self.on.setChecked(e["on"])
        side = Qt.LayoutDirection.RightToLeft if language == "ur" else Qt.LayoutDirection.LeftToRight
        for w in (self.name, self.time, self.venue):
            w.setLayoutDirection(side)
        self.dim()

    def dim(self):
        for w in (self.name, self.date, self.time, self.venue):
            w.setEnabled(self.on.isChecked())

    def value(self) -> dict:
        return {"on": self.on.isChecked(), "name": self.name.currentText(), "date": self.date.date().toString(Qt.DateFormat.ISODate),
                "time": self.time.currentText(), "venue": self.venue.text()}


class CardsScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.loading = False
        self.drafts = {k: {"id": uuid.uuid4().hex, "card": self._fresh(k)} for k in K.KIND_NAMES}
        self.kind = "wedding"
        self.phon = PhoneticFilter()
        self.thumbs: dict[tuple, QPixmap] = {}
        self.inputs: dict[str, dict[str, QWidget]] = {"wedding": {}, "visiting": {}}
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.addWidget(T.page_header("Wedding and visiting cards", "Pick a design, then change the names, dates and place. The card "
                                     "on the right changes as you type."))
        c1, l1 = T.card(title="1. Design")
        row = WrapRow()
        self.b_kind = {k: T.button(v, "", lambda _=False, k=k: self._show_kind(k)) for k, v in K.KIND_NAMES.items()}
        for b in self.b_kind.values():
            row.addWidget(b, 1, 130)
        self.lang = QComboBox()
        self.lang.addItem("اردو  Urdu", "ur")
        self.lang.addItem("English", "en")
        self.lang.setAccessibleName(tr("Language of the card"))
        self.lang.currentIndexChanged.connect(self._language)
        row.addWidget(self.lang, 1, 120)
        l1.addLayout(row)
        self.design_grids, self.b_design = {}, {}
        for kind, designs in (("wedding", render.WEDDING), ("visiting", render.VISITING)):
            host = QWidget()
            grid = AutoGrid(host, cell=88 if kind == "wedding" else 118, most=6, spacing=8)
            for key, name in designs:
                b = QPushButton()
                b.setCheckable(True)
                b.setToolTip(tr(name))
                b.setAccessibleName(tr(name))
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setStyleSheet(f"QPushButton {{ padding: 3px; }} QPushButton:checked {{ border: 3px solid {T.PRI}; background: {T.PRI_LIGHT}; }}")
                b.clicked.connect(lambda _=False, k=key: self._set("design", k))
                self.b_design[(kind, key)] = b
                grid.addWidget(b)
            self.design_grids[kind] = host
            l1.addWidget(host)
        colours = WrapRow(spacing=6)
        self.b_colour = {}
        for key, pal in render.PALETTES.items():
            b = QPushButton()
            b.setCheckable(True)
            b.setFixedWidth(44)
            b.setToolTip(tr(pal.name))
            b.setAccessibleName(tr(pal.name))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background: {pal.dark}; border: 3px solid white; border-radius: 10px; }} "
                            f"QPushButton:checked {{ border: 3px solid {T.AMBER}; }}")
            b.clicked.connect(lambda _=False, k=key: self._set("palette", k))
            self.b_colour[key] = b
            colours.addWidget(b)
        l1.addLayout(colours)
        left.addWidget(c1)

        c2, l2 = T.card(title="2. Words on the card")
        self.phon_box = QCheckBox("Phonetic Urdu keyboard (type Roman letters)")
        self.phon_box.setChecked(True)
        self.phon_box.toggled.connect(lambda _: self._keyboard())
        l2.addWidget(self.phon_box)
        self.pages = {}
        self.labels: dict[str, object] = {}
        for kind in K.KIND_NAMES:
            page = QWidget()
            f = QFormLayout(page)
            f.setContentsMargins(0, 0, 0, 0)
            f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            if kind == "wedding":
                self.side = QComboBox()
                self.side.addItem(tr("Son's wedding"), "son")
                self.side.addItem(tr("Daughter's wedding"), "daughter")
                self.side.currentIndexChanged.connect(self._side)
                f.addRow(T.label("Whose wedding"), self.side)
            for key, name in FIELDS[kind]:
                many = kind == "visiting" and key == "back"
                w = QPlainTextEdit() if many else QLineEdit()
                if many:
                    w.setFixedHeight(92)
                    w.setPlaceholderText("Services, timings or offers. Leave empty for a one-sided card.")
                if key == "phone":
                    w.setPlaceholderText("0300-1234567, 0722-654321")
                w.setAccessibleName(tr(name))
                if key not in LTR_FIELDS:
                    w.installEventFilter(self.phon)
                w.textChanged.connect(self._changed)
                self.inputs[kind][key] = w
                lab = T.label(name)
                if kind == "wedding":
                    self.labels[key] = lab
                f.addRow(lab, w)
            if kind == "visiting":
                self.logo = T.button("Choose…", "", self._pick_logo)
                self.no_logo = T.button("Remove", "ghost", lambda: self._set("logo", ""))
                lr = QHBoxLayout()
                lr.addWidget(self.logo)
                lr.addWidget(self.no_logo)
                lr.addStretch(1)
                f.addRow(T.label("Logo"), lr)
            self.pages[kind] = page
            l2.addWidget(page)
        left.addWidget(c2)

        self.c3, l3 = T.card(title="3. Events", sub="Tick the ones on this card")
        self.events = [EventRow(self._changed, self.phon) for _ in range(3)]
        for r in self.events:
            l3.addWidget(r)
        left.addWidget(self.c3)

        self.c4, l4 = T.card(title="4. Wording", sub="Leave empty for the usual words")
        self.opening, self.closing = QLineEdit(), QLineEdit()
        for w, name in ((self.opening, "Opening line"), (self.closing, "Closing line")):
            w.setAccessibleName(tr(name))
            w.installEventFilter(self.phon)
            w.textChanged.connect(self._changed)
            l4.addWidget(T.label(name))
            l4.addWidget(w)
        ticks = WrapRow()
        self.bismillah = QCheckBox("Bismillah at the top")
        self.guest = QCheckBox("Blank line for the guest's name")
        for w in (self.bismillah, self.guest):
            w.toggled.connect(self._changed)
            ticks.addWidget(w)
        l4.addLayout(ticks)
        left.addWidget(self.c4)
        left.addStretch(1)
        lw = QWidget()
        lw.setLayout(left)
        self.steps = ScrollColumn(lw)
        root.addWidget(self.steps, 3)

        pc, pl = T.card(title="Preview", sub="Changes as you type")
        opts = WrapRow()
        self.size = QComboBox()
        self.size.setAccessibleName(tr("Card size"))
        self.size.currentIndexChanged.connect(self._size)
        opts.addWidget(self.size, 1, 210)
        self.paper = QComboBox()
        self.paper.addItem(tr("A4 with cut marks"), True)
        self.paper.addItem(tr("Card-size paper, one on each"), False)
        self.paper.setAccessibleName(tr("Paper"))
        self.paper.currentIndexChanged.connect(self._show)
        opts.addWidget(self.paper, 1, 190)
        for box in (self.size, self.paper):   # side by side: the open list shows the whole name
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(16)
        pl.addLayout(opts)
        self.preview = DocPreview("Pick a design", 250)
        pl.addWidget(self.preview, 1)
        number = WrapRow()
        self.count = NumberBox(5000)
        self.count.setValue(100)
        self.count.setAccessibleName(tr("Number of cards"))
        self.count.valueChanged.connect(self._count_text)
        number.addWidget(T.label("Number of cards"))
        number.addWidget(self.count)
        self.need = T.label("", "Muted")
        number.addWidget(self.need)
        pl.addLayout(number)
        acts = AutoGrid(cell=130, most=3)
        for text, kind, slot, tip in (("Print", "primary", self._print, ""),
                                      ("Picture for WhatsApp", "", self._picture, "Saves the card as a picture and copies it, ready to paste in WhatsApp"),
                                      ("Save PDF", "", self._pdf, ""), ("New card", "ghost", self._new, "Clears the words, keeps the design"),
                                      ("Recent cards…", "ghost", self._recent, "For a correction or more copies")):
            b = T.button(text, kind, slot, tip)
            b.setMinimumHeight(44)
            acts.addWidget(b)
        pl.addLayout(acts)
        root.addWidget(pc, 2, 390)

        self.showing = QTimer(self)
        self.showing.setSingleShot(True)
        self.showing.timeout.connect(self._show)
        self._load()

    # ------------------------------------------------------------------ the card on screen
    @staticmethod
    def _fresh(kind: str, language: str = "ur") -> dict:
        c = K.new(kind, language)
        for i, e in enumerate(c.get("events", [])):
            e["date"] = (date.today() + timedelta(days=13 + i)).isoformat()
        return c

    @property
    def card(self) -> dict:
        return self.drafts[self.kind]["card"]

    def _load(self):
        """Puts the card into the boxes."""
        self.loading = True
        c, wedding = self.card, self.kind == "wedding"
        for k, b in self.b_kind.items():
            b.setProperty("kind", "primary" if k == self.kind else "")
            b.style().unpolish(b)
            b.style().polish(b)
            self.design_grids[k].setVisible(k == self.kind)
            self.pages[k].setVisible(k == self.kind)
        self.c3.setVisible(wedding)
        self.c4.setVisible(wedding)
        self.lang.setCurrentIndex(self.lang.findData(c["language"]))
        side = Qt.LayoutDirection.RightToLeft if c["language"] == "ur" else Qt.LayoutDirection.LeftToRight
        for key, w in self.inputs[self.kind].items():
            w.setPlainText(c[key]) if isinstance(w, QPlainTextEdit) else w.setText(c[key])
            w.setLayoutDirection(Qt.LayoutDirection.LeftToRight if key in LTR_FIELDS else side)
        if wedding:
            self.side.setCurrentIndex(self.side.findData(c["side"]))
            for w, key in ((self.opening, "opening"), (self.closing, "closing")):
                w.setText(c[key])
                w.setLayoutDirection(side)
            self.bismillah.setChecked(c["bismillah"])
            self.guest.setChecked(c["guest"])
            for r, e in zip(self.events, c["events"]):
                r.fill(e, c["language"])
        self.size.clear()
        for key, (name, *_) in K.SIZES.items():
            if key.startswith(self.kind[0]):
                self.size.addItem(tr(name), key)
        self.size.setCurrentIndex(self.size.findData(c["size"]))
        self.loading = False
        self._keyboard()
        self._marks()
        self._show()

    def _keyboard(self):
        ur = self.card["language"] == "ur"
        self.phon_box.setVisible(ur)
        self.phon.enabled = ur and self.phon_box.isChecked()

    def _marks(self):
        """Which design and colour are chosen, the small pictures, and the labels that depend on whose wedding it is."""
        c = self.card
        for (kind, key), b in self.b_design.items():
            if kind == self.kind:
                b.setChecked(key == c["design"])
                b.setIcon(QIcon(self._thumb(key)))
                s = QSize(78, 109) if kind == "wedding" else QSize(108, 62)
                b.setIconSize(s)
                b.setMinimumSize(s.width() + 8, s.height() + 12)
        for key, b in self.b_colour.items():
            b.setChecked(key == c["palette"])
            b.setEnabled(c["design"] != "plain")
        if self.kind == "wedding":
            son = c["side"] == "son"
            for key, text in (("name", "Groom's name" if son else "Bride's name"), ("partner", "Bride's name" if son else "Groom's name"),
                              ("partner_father", "Bride's father" if son else "Groom's father")):
                self.labels[key].setText(tr(text))
                self.inputs["wedding"][key].setAccessibleName(tr(text))
            first, last = K.default_words({**c, "hosts": self.inputs["wedding"]["hosts"].text()})
            self.opening.setPlaceholderText(first)
            self.closing.setPlaceholderText(last)
        else:
            self.no_logo.setVisible(bool(c["logo"]))

    def _thumb(self, design: str) -> QPixmap:
        c = self.card
        key = (self.kind, design, c["palette"], c["language"])
        if key not in self.thumbs:
            sample = {**self._fresh(self.kind, c["language"]), **SAMPLES[(self.kind, c["language"])], "design": design,
                      "palette": c["palette"]}
            pm = QPixmap.fromImage(render.picture(sample, 0, 32 if self.kind == "wedding" else 62))
            pm.setDevicePixelRatio(2)
            self.thumbs[key] = pm
        return self.thumbs[key]

    def _changed(self, *_):
        if self.loading:
            return
        c = self.card
        for key, w in self.inputs[self.kind].items():
            c[key] = w.toPlainText() if isinstance(w, QPlainTextEdit) else w.text()
        if self.kind == "wedding":
            c |= {"opening": self.opening.text(), "closing": self.closing.text(), "bismillah": self.bismillah.isChecked(),
                  "guest": self.guest.isChecked(), "events": [r.value() for r in self.events]}
            for r in self.events:
                r.dim()
            self.opening.setPlaceholderText(K.default_words(c)[0])
        self.showing.start(150)

    def _set(self, key: str, value: str):
        self.card[key] = value
        self._marks()
        self._show()

    def _show_kind(self, kind: str):
        self.kind = kind
        self._load()

    def _side(self):
        if not self.loading:
            self.card["side"] = self.side.currentData()
            self._marks()
            self._show()

    def _language(self):
        """The words typed stay; event names and times that came from the list change language."""
        new = self.lang.currentData()
        c = self.card
        if self.loading or new == c["language"]:
            return
        for e in c.get("events", []):
            for key, words in (("name", K.EVENTS), ("time", K.TIMES)):
                if e[key] in words[c["language"]]:
                    e[key] = words[new][words[c["language"]].index(e[key])]
        c["language"] = new
        self._load()

    def _size(self):
        if not self.loading and self.size.currentData():
            self.card["size"] = self.size.currentData()
            self._show()

    def _pick_logo(self):
        p, _ = QFileDialog.getOpenFileName(self, tr("Logo"), "", "Pictures (*.png *.jpg *.jpeg *.bmp *.webp)")
        if p:
            if QPixmap(p).isNull():
                T.warn(self, "This picture could not be read.")
                return
            self._set("logo", p)

    def _show(self, *_):
        self.showing.stop()
        if self.loading:
            return
        c, a4 = copy.deepcopy(self.card), self.paper.currentData()
        n = render.sides(c)
        pages = [(s, False) for s in range(n)] + ([(0, True)] if a4 else [])

        def make(i):
            side, sheet = pages[i]
            return render.picture(c, side, 130 if sheet else 200, sheet)
        self.preview.show_pages(len(pages), make, min(self.preview.index, len(pages) - 1))
        self._count_text()

    def _copies(self) -> int:
        """Sheets to print, front and back counted as one."""
        return K.sheets(self.card, self.count.value()) if self.paper.currentData() else self.count.value()

    def _count_text(self, *_):
        if self.paper.currentData():
            self.need.setText(tr("{n} sheets of A4").format(n=self._copies()))
        else:
            self.need.setText("")

    # ------------------------------------------------------------------ actions
    def _ready(self) -> bool:
        self._changed()
        why = K.missing(self.card)
        if why:
            T.warn(self, why)
        return not why

    def _out(self, ext: str, extra: str = ""):
        return self.ctx.token_folder() / f"{K.file_stem(self.card)}{extra}-{datetime.now():%H%M%S}.{ext}"

    def _charge_design(self):
        """Designing goes on a token once, however often the card is corrected, saved or printed."""
        d = self.drafts[self.kind]
        job = self.ctx.ensure_job()
        if not K.billed(self.ctx.db, d["id"], job):
            self.ctx.add_line("card_design", 1, f"{K.KIND_NAMES[self.kind]}: {K.title(self.card)[:40]}", "cards")
        K.remember(self.ctx.db, d["id"], copy.deepcopy(self.card), job)

    def _make_pdf(self):
        self._charge_design()     # first: without a rate or a licence nothing is made
        out = self._out("pdf")
        render.pdf(self.card, out, self.paper.currentData())
        self.ctx.register(out, "pdf")
        return out

    def _pdf(self):
        if not self._ready():
            return
        try:
            T.info(self, f"Saved to the token folder:\n{self._make_pdf()}")
        except C.CounterError as e:
            T.warn(self, str(e))

    def _picture(self):
        if not self._ready():
            return
        try:
            self._charge_design()
            for side in range(render.sides(self.card)):
                img = render.picture(self.card, side, 300 if self.kind == "wedding" else 600)
                out = self._out("jpg", "-back" if side else "")
                img.save(str(out), "JPG", 93)
                self.ctx.register(out, "other")
                if side == 0:
                    QGuiApplication.clipboard().setImage(img)
            T.info(self, "The picture is saved in the token folder and copied. In WhatsApp press Ctrl+V to send it.")
        except C.CounterError as e:
            T.warn(self, str(e))

    def _print(self):
        if not self._ready():
            return
        two = render.sides(self.card) == 2
        dlg = PrintOptions(self.ctx, self, duplex=two, colour=self.card["design"] != "plain", service="colour_print", ask_copies=False)
        if not dlg.exec():
            return
        o, copies = dlg.opts, self._copies()
        try:
            out = self._make_pdf()
            if two:
                print_two_sided(self, out, o["printer"], o["colour"], o["duplex"], copies)
            else:
                printers.print_pdf(out, o["printer"], o["colour"], "none", copies)
            code = R.code_for(self.ctx.db, "colour_print" if o["colour"] else "bw_print", o["paper"])
            self.ctx.add_line(code, copies * (2 if two else 1), f"Print: {self.count.value()} {K.KIND_NAMES[self.kind].lower()}s", "cards")
            self.ctx.db.audit("print", self.ctx.staff_id, f"{self.kind} card x{self.count.value()}")
        except (C.CounterError, printers.PrintError) as e:
            T.warn(self, str(e))

    def _new(self):
        old = self.card
        c = self._fresh(self.kind, old["language"]) | {k: old[k] for k in ("design", "palette", "size")}
        self.drafts[self.kind] = {"id": uuid.uuid4().hex, "card": c}
        self._load()

    def _recent(self):
        d = RecentCards(self.ctx, self)
        if d.exec() and d.row:
            self.kind = d.row["card"]["kind"]
            self.drafts[self.kind] = {"id": d.row["id"], "card": copy.deepcopy(d.row["card"])}
            self._load()
