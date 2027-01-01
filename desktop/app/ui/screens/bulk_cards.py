"""Bulk ID cards: school, staff and club cards for a whole list of people, from Excel and a folder of photos."""
from __future__ import annotations

import hashlib
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHeaderView,
                               QLineEdit, QProgressDialog, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ... import config
from ...devices import printers
from ...i18n import tr
from ...modules.bills import counter as C
from ...modules.id_cards import design as D
from ...modules.id_cards import guard
from ...modules.id_cards import roster as R
from .. import theme as T
from ..dialogs import PrintOptions
from ..preview import DocPreview
from ..responsive import AutoGrid, ScrollColumn, WrapRow, shrinkable

CODE = "bulk_card"
K_SAVED = "bulk_card_designs"    # what each school or office had last time, newest first
KEPT = 40
TEXTS = ("org", "line", "address", "phone", "note", "sign", "valid")
PICTURE_FILES = "Pictures (*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp)"
TABLE = ("name", "number", "role")
PHOTO_COL = len(TABLE)
PROBLEMS = {"": "✓", "no photo": "No photo", "no face": "Check: no face found", "unreadable": "Can't be read"}


class ColumnsDialog(QDialog):
    """Which column of the list is the name, the roll number and so on."""

    def __init__(self, sheet: R.Sheet, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Match columns")
        lay = QVBoxLayout(self)
        lay.addWidget(T.label("Choose the column of the list for each line of the card.", "Muted", wrap=True))
        form = QFormLayout()
        self.pick: dict[str, QComboBox] = {}
        for f in R.FIELDS:
            c = QComboBox()
            c.addItem(tr("(not in the list)"), -1)
            for i, h in enumerate(sheet.headings):
                if i in sheet.cnic_columns:
                    continue
                example = next((r[i] for r in sheet.rows if r[i]), "")
                c.addItem(f"{h or '?'}  ({example[:18]})" if example else h or "?", i)
            c.setCurrentIndex(max(0, c.findData(sheet.columns.get(f.key, -1))))
            self.pick[f.key] = c
            form.addRow(tr(f.name), c)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def columns(self) -> dict[str, int]:
        return {k: c.currentData() for k, c in self.pick.items() if c.currentData() >= 0}


class BulkCardsScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.sheet: R.Sheet | None = None
        self.crowd: list[R.Person] = []
        self.files: list[Path] = []
        self.photos = D.Photos()
        self.logo_path = ""
        self.logo = None
        self.charged: dict[int, Counter] = {}    # token -> people already on its bill
        self.printed: dict[int, Counter] = {}
        self._filling = False
        self.later = QTimer(self)
        self.later.setSingleShot(True)
        self.later.setInterval(250)
        self.later.timeout.connect(self._show)

        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)
        steps = QWidget()
        sl = QVBoxLayout(steps)
        sl.setContentsMargins(0, 0, 6, 0)
        sl.addWidget(T.page_header("Bulk ID cards", "School, staff and club cards for a whole list. Official cards such as CNIC can't be made."))
        sl.addWidget(self._list_card())
        sl.addWidget(self._design_card())
        sl.addWidget(self._back_card())
        sl.addStretch(1)
        self.steps = ScrollColumn(steps)
        root.addWidget(self.steps, 1, 390)
        root.addWidget(self._people_card(), 2, 430)
        root.addWidget(self._print_card(), 1, 370)
        self._load_saved()
        self._fill()

    # ---------------------------------------------------------------- the parts of the screen
    def _list_card(self):
        c, lay = T.card(title="1. List and photos")
        row = AutoGrid(cell=150, most=2)
        row.addWidget(T.button("Open Excel list…", "primary", self._open_list, "Excel (.xlsx) or CSV, one person in each row"))
        row.addWidget(T.button("Photos folder…", "", self._open_photos,
                               "Name each photo with the roll number or the name, for example 101.jpg"))
        row.addWidget(T.button("Match columns…", "", self._match_columns, "When a column was not understood"))
        row.addWidget(T.button("Save a blank list…", "ghost", self._blank_list, "An Excel file for the school to fill in"))
        lay.addLayout(row)
        self.found = T.label("Photos are matched by file name: roll number or person's name.", "Muted", wrap=True)
        lay.addWidget(self.found)
        self.white = QCheckBox("White background behind each photo")
        self.white.toggled.connect(self._photo_look)
        lay.addWidget(self.white)
        return c

    def _combo(self, items: dict[str, str]) -> QComboBox:
        c = QComboBox()
        for k, v in items.items():
            c.addItem(tr(v), k)
        c.currentIndexChanged.connect(lambda _: self.later.start())
        return c

    def _line(self, hint: str) -> QLineEdit:
        e = QLineEdit()
        e.setPlaceholderText(tr(hint))
        e.textChanged.connect(lambda _: self.later.start())
        return e

    def _design_card(self):
        c, lay = T.card(title="2. Card")
        self.saved = QComboBox()
        self.saved.activated.connect(self._use_saved)
        lay.addWidget(self.saved)
        self.org = self._line("Name of the school, office or club")
        self.line = self._line("Campus or motto (optional)")
        lay.addWidget(self.org)
        lay.addWidget(self.line)
        self.kind = self._combo(D.KIND_NAMES)
        self.style_ = self._combo(D.STYLES)
        self.colour = self._combo({k: k for k in D.COLOURS})
        self.lang = self._combo({"en": "Card in English", "ur": "Card in Urdu", "sd": "Card in Sindhi"})
        grid = AutoGrid(cell=165, most=2)
        for w in (self.kind, self.style_, self.colour, self.lang):
            w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(10)
            grid.addWidget(w)
        lay.addLayout(grid)
        row = WrapRow()
        self.logo_btn = T.button("Choose logo…", "", self._open_logo)
        row.addWidget(self.logo_btn)
        self.no_logo = T.button("Remove logo", "ghost", self._remove_logo)
        self.no_logo.hide()
        row.addWidget(self.no_logo)
        lay.addLayout(row)
        lay.addWidget(T.label("Lines on the card (up to 6)", "Muted"))
        ticks = AutoGrid(cell=150, most=2, spacing=4)
        self.show_: dict[str, QCheckBox] = {}
        first = D.Design().show
        for k in D.ON_CARD:
            b = QCheckBox(R.BY_KEY[k].name)
            b.setChecked(k in first)
            b.toggled.connect(lambda _: self.later.start())
            self.show_[k] = b
            ticks.addWidget(b)
        lay.addLayout(ticks)
        self.valid = self._line("Valid till, for example 31-03-2027 (optional)")
        lay.addWidget(self.valid)
        return c

    def _back_card(self):
        c, lay = T.card(title="3. Back of the card")
        self.back = QCheckBox("Print a back")
        self.back.setChecked(True)
        lay.addWidget(self.back)
        self.address = self._line("Address of the school or office")
        self.phone = self._line("Phone of the school or office")
        self.note = self._line("Note (empty: please return this card if found)")
        self.sign = self._line("Who signs, for example Principal")
        fields = (self.address, self.phone, self.note, self.sign)
        for w in fields:
            lay.addWidget(w)
        self.back.toggled.connect(lambda on: ([w.setEnabled(on) for w in fields], self._layouts(), self.later.start()))
        return c

    def _people_card(self):
        c, lay = T.card(title="People")
        self.count = T.label("", "Muted", wrap=True)
        lay.addWidget(self.count)
        t = self.table = QTableWidget(0, len(TABLE) + 1)
        t.setHorizontalHeaderLabels(["Name", "Number", "Class", "Photo"])
        for i in range(1, len(TABLE) + 1):
            t.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        t.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        t.verticalHeader().hide()
        t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        t.itemChanged.connect(self._edited)
        t.itemSelectionChanged.connect(lambda: None if self._filling else self._show())
        lay.addWidget(shrinkable(t, 220), 1)
        lay.addWidget(T.label("Tick the people to print. Double-click a name, number or class to correct it.", "Muted", wrap=True))
        row = AutoGrid(cell=150, most=3)
        row.addWidget(T.button("Add a person", "", self._add_person))
        row.addWidget(T.button("Choose photo…", "", self._one_photo, "A photo for the selected person"))
        row.addWidget(T.button("Photos in list order…", "", self._in_order,
                               "When the photos were taken in the same order as the list and have camera names"))
        row.addWidget(T.button("Tick all / none", "ghost", self._tick_all))
        row.addWidget(T.button("Clear list", "ghost", self._clear))
        lay.addLayout(row)
        return c

    def _print_card(self):
        c, lay = T.card(title="Preview")
        self.view = self._combo({"card": "Selected person's card", "sheet": "Sheets as they print"})
        lay.addWidget(self.view)
        self.preview = DocPreview("Write the name of the school to see the card", 300)
        lay.addWidget(self.preview, 1)
        self.stop = T.label("", wrap=True)
        self.stop.setStyleSheet(f"color: {T.BAD}; font-weight: 600;")
        self.stop.hide()
        lay.addWidget(self.stop)
        self.layout_ = QComboBox()
        self.layout_.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.layout_.setMinimumContentsLength(14)
        self._layouts()
        self.layout_.currentIndexChanged.connect(lambda _: self.later.start())
        lay.addWidget(self.layout_)
        self.paper = T.label("", "Muted", wrap=True)
        lay.addWidget(self.paper)
        row = WrapRow()
        row.addWidget(T.button("Save PDF", "", self._save), 1)
        row.addWidget(T.button("Print", "primary", self._print), 1)
        lay.addLayout(row)
        return c

    def _layouts(self):
        """Without a back there is one way to put cards on A4."""
        keep = self.layout_.currentData()
        self.layout_.blockSignals(True)
        self.layout_.clear()
        if self.back.isChecked():
            for k, v in D.LAYOUTS.items():
                self.layout_.addItem(tr(v), k)
        else:
            self.layout_.addItem(tr("A4 sheets"), "duplex")
            self.layout_.addItem(tr(D.LAYOUTS["single"]), "single")
        self.layout_.setCurrentIndex(max(0, self.layout_.findData(keep)))
        self.layout_.blockSignals(False)

    # ---------------------------------------------------------------- the design
    def design(self) -> D.Design:
        return D.Design(org=self.org.text().strip(), line=self.line.text().strip(), kind=self.kind.currentData(),
                        style=self.style_.currentData(), colour=self.colour.currentData(), lang=self.lang.currentData(),
                        show=[k for k, b in self.show_.items() if b.isChecked()], valid=self.valid.text().strip(),
                        back=self.back.isChecked(), address=self.address.text().strip(), phone=self.phone.text().strip(),
                        note=self.note.text().strip(), sign=self.sign.text().strip(), logo=self.logo, white_photo=self.white.isChecked())

    def _patterns(self) -> list[tuple[str, str]]:
        return [(r["kind"], r["value"]) for r in self.ctx.catalog.q("SELECT kind, value FROM blocked_pattern")]

    def _photo(self, who: R.Person):
        return self.photos.get(who, self.white.isChecked())[0]

    def _photo_look(self, _on=None):
        self.later.start()

    def _open_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose logo"), str(Path.home()), PICTURE_FILES)
        if path:
            self.set_logo(Path(path))

    def set_logo(self, path: Path):
        try:
            self.logo = D.load_logo(path)
        except (OSError, ValueError, cv2.error):
            T.warn(self, "This picture can't be read.")
            return
        self.logo_path = str(path)
        self.no_logo.show()
        self._show()

    def _remove_logo(self):
        self.logo, self.logo_path = None, ""
        self.no_logo.hide()
        self._show()

    # ---- the same school next year
    def _load_saved(self):
        self.saved.clear()
        self.saved.addItem(tr("Used before: choose a school or office…"), None)
        for d in self.ctx.db.get(K_SAVED) or []:
            self.saved.addItem(d.get("org", ""), d)
        self.saved.setVisible(self.saved.count() > 1)

    def _remember(self, d: D.Design):
        logo = ""
        if d.logo is not None:
            ok, buf = cv2.imencode(".png", d.logo)
            if ok:
                folder = config.data_dir() / "card-logos"
                folder.mkdir(parents=True, exist_ok=True)
                data = buf.tobytes()
                logo = hashlib.sha256(data).hexdigest()[:16] + ".png"
                if not (folder / logo).exists():
                    (folder / logo).write_bytes(data)
        new = {**{k: getattr(d, k) for k in TEXTS}, "kind": d.kind, "style": d.style, "colour": d.colour, "lang": d.lang,
               "show": d.show, "back": d.back, "white": d.white_photo, "logo": logo}
        old = [x for x in self.ctx.db.get(K_SAVED) or [] if (x.get("org"), x.get("kind")) != (d.org, d.kind)]
        self.ctx.db.set(K_SAVED, [new, *old][:KEPT])
        self._load_saved()

    def _use_saved(self, _i):
        d = self.saved.currentData()
        if not d:
            return
        for k in TEXTS:
            getattr(self, k).setText(d.get(k, ""))
        for box, k in ((self.kind, "kind"), (self.style_, "style"), (self.colour, "colour"), (self.lang, "lang")):
            box.setCurrentIndex(max(0, box.findData(d.get(k))))
        for k, b in self.show_.items():
            b.setChecked(k in d.get("show", []))
        self.back.setChecked(bool(d.get("back", True)))
        self.white.setChecked(bool(d.get("white")))
        self._remove_logo()
        logo = config.data_dir() / "card-logos" / d["logo"] if d.get("logo") else None
        if logo and logo.exists():
            self.set_logo(logo)

    # ---------------------------------------------------------------- the list
    def _open_list(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Open Excel list"), str(Path.home()), "Excel, CSV (*.xlsx *.xlsm *.xls *.csv *.txt)")
        if path:
            self.load_list(Path(path))

    def load_list(self, path: Path):
        try:
            sheet = R.read(path)
        except R.ListError as e:
            T.warn(self, str(e))
            return
        self.sheet = sheet
        self._people_from_sheet()
        if "name" not in sheet.columns:
            T.warn(self, "The name column was not found. Press Match columns.")

    def _people_from_sheet(self):
        self.crowd = R.people(self.sheet)
        if self.files:
            R.match_photos(self.crowd, self.files)
        self._fill(0)

    def _match_columns(self):
        if self.sheet is None:
            T.warn(self, "Open the Excel list first.")
            return
        dlg = ColumnsDialog(self.sheet, self)
        if dlg.exec():
            self.sheet.columns = dlg.columns()
            self._people_from_sheet()

    def _blank_list(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Save a blank list"), str(Path.home() / "Documents" / "card-list.xlsx"), "Excel (*.xlsx)")
        if path:
            try:
                R.blank_list(Path(path))
            except OSError:
                T.warn(self, "The file can't be saved there. Close it in Excel or choose another folder.")
                return
            T.info(self, "Blank list saved. Send it to the school to fill in.")

    def _open_photos(self):
        path = QFileDialog.getExistingDirectory(self, tr("Choose photos folder"), str(Path.home()))
        if path:
            self.load_photos(Path(path))

    def load_photos(self, folder: Path):
        self.files = R.photos_in(folder)
        if not self.files:
            T.warn(self, "No pictures in this folder.")
            return
        R.match_photos(self.crowd, self.files)
        self._fill()

    def _in_order(self):
        missing = sum(p.photo is None for p in self.crowd)
        if not self.files or not missing:
            T.warn(self, "Open the list and the photos folder first." if not self.files else "Everyone has a photo.")
            return
        if T.ask(self, "The unused photos will be given, in order of file name, to the people without a photo. One missing photo "
                       "moves every face after it, so check each card before printing.\n\nGive the photos in order?"):
            R.photos_in_order(self.crowd, self.files)
            self._fill()

    def _one_photo(self):
        who = self.person()
        if who is None:
            T.warn(self, "Pick a person first.")
            return
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose photo"), str(self.files[0].parent if self.files else Path.home()), PICTURE_FILES)
        if path:
            who.photo = Path(path)
            self._fill()

    def _add_person(self):
        self.crowd.append(R.Person({"name": ""}))
        self._fill(len(self.crowd) - 1)
        self.table.scrollToBottom()
        self.table.editItem(self.table.item(len(self.crowd) - 1, 0))

    def _tick_all(self):
        on = not all(p.picked for p in self.crowd)
        for p in self.crowd:
            p.picked = on
        self._fill()

    def _clear(self):
        if self.crowd and T.ask(self, "Clear the whole list from this screen?"):
            self.sheet, self.crowd, self.files = None, [], []
            self.photos = D.Photos()
            self._fill()

    def person(self) -> R.Person | None:
        r = self.table.currentRow()
        return self.crowd[r] if 0 <= r < len(self.crowd) else None

    def _fill(self, row: int | None = None):
        row = max(0, self.table.currentRow()) if row is None else row
        self._filling = True
        t = self.table
        t.setRowCount(len(self.crowd))
        for r, who in enumerate(self.crowd):
            for i, key in enumerate(TABLE):
                it = QTableWidgetItem(who.get(key))
                if i == 0:
                    it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    it.setCheckState(Qt.CheckState.Checked if who.picked else Qt.CheckState.Unchecked)
                t.setItem(r, i, it)
            it = QTableWidgetItem("✓" if who.photo else tr("No photo"))
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            t.setItem(r, PHOTO_COL, it)
        if self.crowd:
            t.setCurrentCell(min(row, len(self.crowd) - 1), 0)   # selectRow does nothing in a right-to-left window
        self._filling = False
        self._counts()
        self._show()

    def _counts(self):
        n, on = len(self.crowd), sum(p.picked for p in self.crowd)
        have = sum(p.photo is not None for p in self.crowd)
        self.count.setText(tr("{on} of {n} people ticked · {p} with a photo").format(on=on, n=n, p=have) if n
                           else tr("Open an Excel list, or press Add a person."))
        if n and (self.sheet or self.files):
            text = ""
            if self.files:
                spare = len(self.files) - len({p.photo for p in self.crowd} & set(self.files))
                text = tr("{n} photos in the folder, {s} not used.").format(n=len(self.files), s=spare)
            if self.sheet and self.sheet.cnic_columns:
                text += " " + tr("The CNIC or B-Form column is left out: these cards never carry it.")
            self.found.setText(text.strip() or tr("Photos are matched by file name: roll number or person's name."))

    def _edited(self, it):
        if self._filling:
            return
        who = self.crowd[it.row()]
        if it.column() < len(TABLE):
            who.values[TABLE[it.column()]] = " ".join(it.text().split())
        if it.column() == 0:
            who.picked = it.checkState() == Qt.CheckState.Checked
        self._counts()
        self.later.start()

    # ---------------------------------------------------------------- preview
    def _picked(self) -> list[R.Person]:
        return [p for p in self.crowd if p.picked and (p.get("name") or p.get("number"))]

    def _show(self):
        self.later.stop()
        d, crowd = self.design(), self._picked()
        layout = self.layout_.currentData()
        sheets = len(D.pages(d, len(crowd), layout)) if crowd else 0
        if d.back and layout != "beside":
            sheets //= 2
        self.paper.setText(tr("{n} cards, {s} sheets").format(n=len(crowd), s=sheets) if crowd and layout != "single"
                           else tr("{n} cards").format(n=len(crowd)) if crowd else "")
        if not d.org:
            self.stop.hide()
            self.preview.clear()
            return
        who = self.person() or R.Person({"name": tr("Name")})
        reasons = D.check(d, [who], self._patterns())
        self.stop.setText("\n".join(guard.say(r) for r in reasons))
        self.stop.setVisible(bool(reasons))
        if reasons:
            self.preview.clear("This card can't be made")
            return
        page = self.preview.index
        if self.view.currentData() == "sheet" and crowd:
            todo = D.pages(d, len(crowd), layout)
            self.preview.show_pages(len(todo), lambda i: D.page_image(d, todo[i], crowd, self._photo), page)
            return
        photo, problem = self.photos.get(who, d.white_photo)
        note = ""
        if problem and self.crowd:
            note = tr(PROBLEMS[problem])
        if D.cut_short(d, who):
            note = (note + " · " if note else "") + tr("Too long, cut short: {t}").format(t=", ".join(D.cut_short(d, who)))
        self.preview.show_pages(2 if d.back else 1, lambda i: D.card_image(d, who, "back" if i else "front", photo), page, note)

    # ---------------------------------------------------------------- making the cards
    def _progress(self, text: str, n: int) -> QProgressDialog:
        dlg = QProgressDialog(tr(text), tr("Stop"), 0, n, self)
        dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
        dlg.setMinimumDuration(600)
        return dlg

    def _ready(self) -> bool:
        """Everything that must be right before a card is made: wording, people, photos."""
        self._show()
        d, crowd = self.design(), self._picked()
        if not d.org:
            T.warn(self, "Write the name of the school, office or club.")
            return False
        if not crowd:
            T.warn(self, "Open the list or add a person, and tick who to print.")
            return False
        if self._refused(D.check(d, crowd, self._patterns())):
            return False
        C.price_row(self.ctx.db, CODE)   # no rate: say so before the work, not after
        dlg = self._progress("Preparing photos…", len(crowd))
        bad: dict[str, list[str]] = {}
        for i, who in enumerate(crowd):
            dlg.setValue(i)
            QApplication.processEvents()
            if dlg.wasCanceled():
                return False
            problem = self.photos.get(who, d.white_photo)[1]
            if problem:
                bad.setdefault(PROBLEMS[problem], []).append(who.get("name") or who.get("number"))
            if D.cut_short(d, who):
                bad.setdefault("Text too long, cut short", []).append(who.get("name") or who.get("number"))
        dlg.setValue(len(crowd))
        dlg.deleteLater()
        if not bad:
            return True
        lines = [f"{tr(k)}: {len(v)} ({', '.join(v[:5])}{'…' if len(v) > 5 else ''})" for k, v in bad.items()]
        return T.ask(self, tr("Some cards need a look:") + "\n\n" + "\n".join(lines) + "\n\n" + tr("Make the cards anyway?"))

    def _refused(self, reasons: list[str]) -> bool:
        if not reasons:
            return False
        said = [guard.say(r) for r in reasons]
        self.ctx.db.audit("card_block", self.ctx.staff_id, "; ".join(r.replace("\x1f", " ") for r in reasons)[:500])
        self.stop.setText("\n".join(said))
        self.stop.show()
        T.warn(self, tr("CopyDesk doesn't make cards that look official. This rule can't be switched off.") + "\n" + "\n".join(said))
        return True

    @staticmethod
    def _keys(crowd: list[R.Person]) -> Counter:
        return Counter((p.get("number"), p.get("name")) for p in crowd)

    def _charge(self, d: D.Design, crowd: list[R.Person]) -> None:
        """Each person is billed once on a token, however often the file is saved or printed."""
        done = self.charged.get(self.ctx.ensure_job(), Counter())
        new = self._keys(crowd) - done
        if new:
            self.ctx.add_line(CODE, sum(new.values()), f"{D.KIND_NAMES[d.kind]}s: {d.org}"[:80], "cards")
            self.charged[self.ctx.job_id] = done + new

    def _make(self, opts: dict | None = None) -> Path | None:
        d, crowd, o = self.design(), self._picked(), opts or {}
        mode = o.get("duplex") if o.get("duplex") in ("auto_long", "auto_short") else "auto_long"
        out = self.ctx.token_folder() / f"cards-{datetime.now():%H%M%S}.pdf"
        dlg = self._progress("Making the cards…", 100)

        def step(i, n):
            dlg.setMaximum(n)
            dlg.setValue(i)
            QApplication.processEvents()
            return not dlg.wasCanceled()
        try:
            made = D.render_pdf(d, crowd, out, self.layout_.currentData(), self._photo, mode, o.get("offset_x", 0.0), o.get("offset_y", 0.0),
                                self._patterns(), step)
        except guard.Blocked as e:
            self._refused(e.reasons)
            return None
        finally:
            dlg.reset()
            dlg.deleteLater()
        if made is None:
            return None
        self.ctx.register(out, "pdf")
        self._charge(d, crowd)
        self._remember(d)
        return out

    def _save(self):
        try:
            if self._ready() and (out := self._make()):
                T.info(self, tr("Saved to the token folder:") + f"\n{out}")
        except C.CounterError as e:
            T.warn(self, str(e))

    def _print(self):
        try:
            if not self._ready():
                return
            d, crowd, layout = self.design(), self._picked(), self.layout_.currentData()
            two = d.back and layout != "beside"
            dlg = PrintOptions(self.ctx, self, duplex=two, colour=True, service=CODE, ask_copies=False)
            if not dlg.exec():
                return
            o = dlg.opts
            pdf = self._make(o)
            if not pdf:
                return
            n = len(D.pages(d, len(crowd), layout))
            # Cards are billed by their own rate; printing the same people again is what the page count must show.
            before = self.printed.get(self.ctx.job_id, Counter())
            again = not self._keys(crowd) - before
            sheets = n // 2 if two else n
            if self._send(pdf, o, two, n, sheets if again else 0):
                self.printed[self.ctx.job_id] = before | self._keys(crowd)
                self.ctx.db.audit("print", self.ctx.staff_id, f"bulk cards {d.kind} x{len(crowd)} on {o['printer']}")
        except C.CounterError as e:
            T.warn(self, str(e))
        except printers.PrintError as e:
            T.warn(self, f"{e}\n\n" + tr("The PDF is saved in the token folder."))

    def _send(self, pdf: Path, o: dict, two: bool, n: int, count: int) -> bool:
        if not two or o["duplex"] != "manual_flip":
            printers.print_pdf(pdf, o["printer"], o["colour"], o["duplex"] if two else "none", count=count)
            return True
        # By hand: all fronts, one turn of the whole stack, then all backs. Every back is alike, so the order of
        # the stack doesn't matter; a full sheet of backs also covers a last sheet with fewer cards.
        printers.print_pdf(pdf, o["printer"], o["colour"], "none", pages=list(range(0, n, 2)), count=count)
        if not T.ask(self, "The fronts are printing. When they have finished, turn the whole stack over along its LONG edge and "
                           "put it back in the tray.\n\nPrint the backs now?"):
            T.warn(self, "Stopped before the second side. The PDF is saved in the token folder.")
            return False
        printers.print_pdf(pdf, o["printer"], o["colour"], "none", n // 2, pages=[1], count=0)
        return True
