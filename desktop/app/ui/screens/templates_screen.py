"""Word and Excel templates: pick from the library, fill the blanks, add the header, then open in
Word / Excel, edit here, print or save. The shop's own copies sit under My templates."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QTextCharFormat
from PySide6.QtWidgets import (QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit,
                               QSpinBox, QTextEdit, QToolBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from ... import config
from ...modules import doc_presets as DP
from ...modules import templates as TP
from .. import theme as T
from ..preview import DocPreview, quick_office
from ..responsive import AutoGrid, ScrollColumn, WrapRow


def open_with_system(path: Path) -> None:
    if sys.platform.startswith("win"):
        os.startfile(str(path))  # noqa: S606  (opens in Word / Excel)
    else:
        subprocess.Popen(["xdg-open", str(path)])


class TemplatesScreen(QWidget):
    def __init__(self, ctx, go):
        super().__init__()
        self.ctx, self.go = ctx, go
        self.items: list[TP.Template] = []
        self.cur: TP.Template | None = None
        self.boxes: dict[str, QLineEdit] = {}
        root = WrapRow(self, spacing=14, fill=True)
        root.setContentsMargins(20, 16, 20, 16)

        left = QVBoxLayout()
        left.addWidget(T.page_header("Word and Excel templates", "CVs, affidavits, court papers, agreements, applications, "
                                     "certificates and sheets. Fill the blanks, add your header, then print or open in Word."))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search: CV, affidavit, rent, vakalatnama…")
        self.search.textChanged.connect(self._fill_tree)
        left.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemSelectionChanged.connect(self._picked)
        left.addWidget(self.tree, 1)
        row = WrapRow()
        row.addWidget(T.button("Refresh online", "ghost", self._refresh, "Get new and updated templates and forms"))
        row.addWidget(T.button("Add my own file…", "ghost", self._add_own, "Keep a Word or Excel file of yours as a template"))
        left.addLayout(row)
        self.src = T.label("", "Muted", wrap=True)
        left.addWidget(self.src)
        lw = QWidget()
        lw.setLayout(left)
        root.addWidget(lw, 0, 280)

        middle = QVBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(14)
        mid, ml = T.card(title="Fill the blanks", sub="Empty blanks print as a line to write on")
        self.title = T.label("Pick a template", "H2", wrap=True)
        ml.addWidget(self.title)
        self.desc = T.label("", "Muted", wrap=True)
        ml.addWidget(self.desc)
        self.form_host = QWidget()
        self.form = QFormLayout(self.form_host)
        ml.addWidget(self.form_host)
        middle.addWidget(mid)

        right, rl = T.card(title="Header and paper")
        self.h_on = QCheckBox("Header on top")
        rl.addWidget(self.h_on)
        f = QFormLayout()
        self.h_title, self.h_line = QLineEdit(), QLineEdit()
        f.addRow("Name", self.h_title)
        f.addRow("Second line (city)", self.h_line)
        rl.addLayout(f)
        self.left_pic = self._pic_row(rl, "Left picture (logo)")
        self.right_pic = self._pic_row(rl, "Right picture (photo)")
        self.stamp = QSpinBox()
        self.stamp.setRange(0, 200)
        self.stamp.setSuffix(" mm")
        self.stamp_row = QWidget()
        sr = WrapRow(self.stamp_row)
        sr.addWidget(T.label("Blank at top for the stamp"))
        sr.addWidget(self.stamp)
        sr.addWidget(T.button("Test page", "ghost", self._stamp_test, "Print a Legal page with lines at these distances to check your stamp paper"))
        rl.addWidget(self.stamp_row)
        middle.addWidget(right)
        middle.addStretch(1)
        mw = QWidget()
        mw.setLayout(middle)
        root.addWidget(ScrollColumn(mw), 1, 380)

        pc, pl = T.card(title="Preview", sub="Changes as you type")
        self.preview = DocPreview("Pick a template to see it here", 420)
        pl.addWidget(self.preview, 1)
        bg = AutoGrid(cell=130, most=3)
        pl.addLayout(bg)
        for text, kind, slot, tip in (
                ("Open in Word / Excel", "primary", self._open_office, "Fills the blanks and opens the file in Microsoft Word or Excel"),
                ("Edit here", "", self._edit_here, "A simple editor inside CopyDesk, no Word needed"),
                ("Print", "", self._print, "Fill and print"),
                ("Save as…", "ghost", self._save_as, "Word, Excel or PDF"),
                ("Make my own copy", "ghost", self._make_mine, "Your copy stays on this PC; updates never change it"),
                ("Delete my copy", "ghost", self._delete_mine, "")):
            b = T.button(text, kind, slot, tip)
            b.setMinimumHeight(44)
            bg.addWidget(b)
            if text == "Delete my copy":
                self.del_btn = b
        root.addWidget(pc, 1, 440)
        self.showing = QTimer(self)
        self.showing.setSingleShot(True)
        self.showing.timeout.connect(self._show)
        for box in (self.h_title, self.h_line, self.left_pic.path, self.right_pic.path):
            box.textChanged.connect(self._show_soon)
        for tick in (self.h_on, self.left_pic, self.right_pic):
            tick.toggled.connect(self._show_soon)
        self.stamp.valueChanged.connect(self._show_soon)

    def _pic_row(self, lay, label):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        on = QCheckBox(label)
        path = QLineEdit()
        path.setReadOnly(True)
        path.hide()
        h.addWidget(on, 1)

        def choose():
            p, _ = QFileDialog.getOpenFileName(self, label, "", "Pictures (*.jpg *.jpeg *.png *.bmp)")
            if p:
                path.setText(p)
                on.setChecked(True)
        h.addWidget(T.button("Choose…", "ghost", choose))
        lay.addWidget(w)
        on.path = path
        return on

    # ------------------------------------------------------------------
    def showEvent(self, e):
        self.items = TP.catalog(self.ctx.db)
        self._fill_tree()
        h = DP.header(self.ctx.db)
        s = self.ctx.db.shop()
        if not self.h_title.text():
            self.h_title.setText(h.get("title") or (s["name"] if s else ""))
            self.h_line.setText(h.get("subtitle") or (s["city"] if s else ""))
            if h.get("left_logo") and Path(h["left_logo"]).exists():
                self.left_pic.path.setText(h["left_logo"])
        self.stamp.setValue(int(self.ctx.db.get(TP.K_STAMP_TOP) or TP.DEFAULT_STAMP_TOP))
        super().showEvent(e)

    def _fill_tree(self):
        q = self.search.text().strip().lower()
        self.tree.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        for t in self.items:
            if q and q not in f"{t.title} {t.folder} {t.tags} {t.description}".lower():
                continue
            g = "My templates" if t.source == "mine" else t.folder
            if g not in groups:
                groups[g] = QTreeWidgetItem([g])
                f = groups[g].font(0)
                f.setBold(True)
                groups[g].setFont(0, f)
                self.tree.addTopLevelItem(groups[g])
            it = QTreeWidgetItem([t.title + ("  ·  online" if t.source == "online" else "")])
            it.setData(0, Qt.ItemDataRole.UserRole, t)
            groups[g].addChild(it)
        if q:
            self.tree.expandAll()

    def _picked(self):
        it = self.tree.currentItem()
        t = it.data(0, Qt.ItemDataRole.UserRole) if it else None
        if not isinstance(t, TP.Template):
            return
        self.cur = t
        self.title.setText(t.title)
        self.desc.setText(t.description)
        src = ""
        if t.source_name:
            src = f"Source: {t.source_name}" + (f" · {t.source_url}" if t.source_url else "") + (f" · last checked {t.checked_on}" if t.checked_on else "")
        self.src.setText(src)
        while self.form.rowCount():
            self.form.removeRow(0)
        self.boxes = {}
        try:
            names = TP.fields(t)
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"This template could not be read: {e}")
            names = []
        today = datetime.now().strftime("%d-%m-%Y")
        self.entries = {}
        groups = TP.cv_groups(names) if t.folder == "CVs" else {}
        for n in names:
            key, _, num = n.rpartition(" ")
            group = next((g for g, keys in groups.items() if key in keys and num.isdigit()), None)
            if group:
                if group not in self.entries:
                    self._entry_section(group, groups[group])
                continue
            e = QLineEdit()
            if n == "Date":
                e.setText(today)
            e.textChanged.connect(self._show_soon)
            self.form.addRow(n, e)
            self.boxes[n] = e
        self.stamp_row.setVisible(t.layout == "stamp")
        self.h_on.setChecked(t.folder in ("Certificates", "Applications") or t.id.startswith("cv-"))
        self.right_pic.setChecked(False)
        self.del_btn.setVisible(t.source == "mine")
        self.preview.clear("Opening…")
        self._show_soon()

    def _entry_section(self, title, keys):
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 8, 0, 8)
        rows = self.entries[title] = []

        def update_labels():
            for i, (_, heading, remove, _) in enumerate(rows, 1):
                heading.setText(f"{title} {i}")
                remove.setVisible(len(rows) > 1)
            self._show_soon()

        def remove_entry(row):
            if any(field.text().strip() for field in row[3].values()):
                if not T.ask(self, f"Remove {row[1].text()} and its details?"):
                    return
            rows.remove(row)
            layout.removeWidget(row[0])
            row[0].deleteLater()
            update_labels()

        def add_entry(focus=True):
            panel = QWidget()
            form = QFormLayout(panel)
            form.setContentsMargins(0, 0, 0, 0)
            bar = QHBoxLayout()
            heading = T.label("", "H2")
            remove = T.button("Remove", "ghost", lambda: remove_entry(row))
            bar.addWidget(heading, 1)
            bar.addWidget(remove)
            form.addRow(bar)
            fields = {}
            for key in keys:
                field = fields[key] = QLineEdit()
                field.textChanged.connect(self._show_soon)
                form.addRow(key, field)
            row = (panel, heading, remove, fields)
            rows.append(row)
            layout.insertWidget(len(rows) - 1, panel)
            update_labels()
            if focus:
                next(iter(fields.values())).setFocus()

        layout.addWidget(T.button("+ Add " + title.lower(), "", lambda: add_entry()))
        self.form.addRow(host)
        add_entry(False)

    def _show_soon(self, *_):
        self.showing.start(300)

    def _show(self):
        """The filled template, made in a folder that is deleted at once: no token, no bill."""
        if not self.cur:
            self.preview.clear()
            return
        base = config.workspace_dir() / "_convert"
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base, ignore_cleanup_errors=True) as d:
            out = Path(d) / f"preview.{self.cur.kind}"
            try:
                TP.fill(self.cur, self._values(), out, self._opts(save=False))
                pages = quick_office(out)
            except Exception:  # noqa: BLE001  (a template that can't be filled says so when it is used)
                pages = None
        if pages is None:
            self.preview.clear("No preview for this template. Use Open in Word / Excel.")
        else:
            self.preview.show_pdf(pages, "Totals are worked out in Excel." if self.cur.kind == "xlsx" else "", keep_page=True)

    def _values(self) -> dict:
        values = {k: e.text() for k, e in self.boxes.items()}
        for rows in self.entries.values():
            for i, (_, _, _, fields) in enumerate(rows, 1):
                values.update({f"{key} {i}": field.text() for key, field in fields.items()})
        return values

    def _opts(self, save: bool = True) -> TP.FillOptions:
        on = self.h_on.isChecked()
        if save and self.cur is not None and self.cur.layout == "stamp":
            self.ctx.db.set(TP.K_STAMP_TOP, self.stamp.value())
        return TP.FillOptions(header_title=self.h_title.text().strip() if on else "",
                              header_line=self.h_line.text().strip() if on else "",
                              left_photo=self.left_pic.path.text() if on and self.left_pic.isChecked() else "",
                              right_photo=self.right_pic.path.text() if on and self.right_pic.isChecked() else "",
                              stamp_top_mm=self.stamp.value())

    def _filled(self, opts=None) -> Path | None:
        if not self.cur:
            T.warn(self, "Pick a template first.")
            return None
        name = self.boxes.get("Full name").text().strip() if self.boxes.get("Full name") else ""
        stem = f"{self.cur.title} {name}".strip().replace("/", "-")[:70]
        out = self.ctx.token_folder() / f"{stem} {datetime.now():%H%M%S}.{self.cur.kind}"
        try:
            TP.fill(self.cur, self._values(), out, opts or self._opts())
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"Could not fill the template: {e}")
            return None
        self.ctx.register(out, "form")
        return out

    # ------------------------------------------------------------------ actions
    def _open_office(self):
        out = self._filled()
        if out:
            try:
                open_with_system(out)
            except OSError as e:
                T.warn(self, f"Word / Excel didn't open: {e}. Use Edit here instead.")
                return
            T.info(self, "Opened in Word / Excel. Save it there when you finish; it is in the token folder.")

    def _edit_here(self):
        if not self.cur:
            T.warn(self, "Pick a template first.")
            return
        if self.cur.kind != "docx":
            T.info(self, "Excel sheets open in Excel. Use Open in Word / Excel.")
            return
        opts = self._opts()
        plain = TP.FillOptions(stamp_top_mm=opts.stamp_top_mm)
        tmp = self._filled(plain)
        if tmp:
            DocEditor(self.ctx, tmp, opts, self).exec()

    def _print(self):
        out = self._filled()
        if not out:
            return
        from ...devices import printers  # noqa: PLC0415
        from ..dialogs import PrintOptions  # noqa: PLC0415
        dlg = PrintOptions(self.ctx, self, colour=False, service="form_print")
        if not dlg.exec():
            return
        o = dlg.opts
        try:
            pdf = printers.office_to_pdf(out, config.workspace_dir() / "_convert")
            n = printers.print_pdf(pdf, o["printer"], o["colour"], o["duplex"], o["copies"])
            from ...modules import rates as R  # noqa: PLC0415
            self.ctx.add_line(R.code_for(self.ctx.db, "colour_print" if o["colour"] else "bw_print", o.get("paper", "")),
                              max(1, int(n or 1)) * o["copies"], f"Print: {self.cur.title[:40]}", "template")
        except printers.PrintError as e:
            T.warn(self, f"{e}\n\nUse Open in Word / Excel and print from there.")

    def _save_as(self):
        out = self._filled()
        if not out:
            return
        ext = out.suffix.lower()
        filt = ("Word file (*.docx);;PDF (*.pdf)" if ext == ".docx" else "Excel file (*.xlsx);;PDF (*.pdf)")
        path, _ = QFileDialog.getSaveFileName(self, "Save as", out.stem, filt)
        if not path:
            return
        try:
            if path.lower().endswith(".pdf"):
                from ...devices import printers  # noqa: PLC0415
                shutil.copyfile(printers.office_to_pdf(out, config.workspace_dir() / "_convert"), path)
            else:
                if not path.lower().endswith(ext):
                    path += ext
                shutil.copyfile(out, path)
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"Could not save: {e}")
            return
        T.info(self, f"Saved: {path}")

    def _make_mine(self):
        if not self.cur:
            T.warn(self, "Pick a template first.")
            return
        from ..dialogs import text_prompt  # noqa: PLC0415
        name = text_prompt(self, "Make my own copy", "Name for your copy", f"My {self.cur.title}")
        if not name:
            return
        t = TP.make_mine(self.ctx.db, self.cur, name)
        self.items = TP.catalog(self.ctx.db)
        self._fill_tree()
        try:
            open_with_system(t.path)
        except OSError:
            pass
        T.info(self, f"Your copy is under My templates and opened in Word / Excel. Change it there and save; keep blanks written like {{{{Full name}}}}.")

    def _delete_mine(self):
        if self.cur and self.cur.source == "mine" and T.ask(self, f"Delete your template “{self.cur.title}” from this PC?"):
            TP.delete_mine(self.ctx.db, self.cur)
            self.cur = None
            self.preview.clear()
            self.items = TP.catalog(self.ctx.db)
            self._fill_tree()

    def _add_own(self):
        p, _ = QFileDialog.getOpenFileName(self, "Add my own template", "", "Word or Excel (*.docx *.xlsx)")
        if not p:
            return
        TP.save_mine_from_file(self.ctx.db, Path(p), Path(p).stem)
        self.items = TP.catalog(self.ctx.db)
        self._fill_tree()
        T.info(self, "Added under My templates. Write blanks as {{Name}} in the file to get boxes for them here.")

    def _refresh(self):
        from ...sync import cloud as CL  # noqa: PLC0415
        from .extra import run_bg  # noqa: PLC0415
        T.info(self, "Updating…")

        def done(res, err):
            if err:
                T.warn(self, f"Online templates not updated: {err}")
                return
            self.items = TP.catalog(self.ctx.db)
            self._fill_tree()
            T.info(self, f"{res['count']} online templates and forms ({res['new']} new or changed).")
        run_bg(self, lambda: TP.refresh(self.ctx.db, CL.CloudClient()), done)

    def _stamp_test(self):
        from ...devices import printers  # noqa: PLC0415
        from ..dialogs import PrintOptions  # noqa: PLC0415
        out = config.workspace_dir() / "stamp-paper-test.pdf"
        stamp_test_pdf(out, self.stamp.value())
        dlg = PrintOptions(self.ctx, self, colour=False, service="form_print", title="Print the stamp paper test page")
        if dlg.exec():
            try:
                printers.print_pdf(out, dlg.opts["printer"], False, "none", 1, count=0)
            except printers.PrintError as e:
                T.warn(self, str(e))
                return
            T.info(self, "Hold the test page over your stamp paper. Change the blank at the top until the first line sits just under the printed stamp.")


def stamp_test_pdf(out: Path, top_mm: float) -> Path:
    from reportlab.lib.units import mm  # noqa: PLC0415
    from reportlab.pdfgen import canvas  # noqa: PLC0415
    w, h = 215.9 * mm, 355.6 * mm
    c = canvas.Canvas(str(out), pagesize=(w, h))
    c.setFont("Helvetica", 9)
    for y in range(40, 141, 10):
        c.setStrokeGray(0.75 if y != top_mm else 0)
        c.line(10 * mm, h - y * mm, w - 10 * mm, h - y * mm)
        c.drawString(12 * mm, h - y * mm + 1.2 * mm, f"{y} mm")
    c.setStrokeGray(0)
    c.setLineWidth(1.2)
    c.line(10 * mm, h - top_mm * mm, w - 10 * mm, h - top_mm * mm)
    c.drawString(w / 2 - 30 * mm, h - top_mm * mm - 5 * mm, f"Text starts here: {top_mm} mm from the top")
    c.line(38 * mm, h - 20 * mm, 38 * mm, 20 * mm)
    c.drawString(39 * mm, 22 * mm, "left margin 38 mm")
    c.save()
    return out


class DocEditor(QDialog):
    """A small editor for filled Word templates."""

    def __init__(self, ctx, path: Path, opts: TP.FillOptions, parent=None):
        super().__init__(parent)
        from ...modules import docx_qt as DQ  # noqa: PLC0415
        self.ctx, self.path, self.opts, self.DQ = ctx, path, opts, DQ
        self.setWindowTitle(f"Edit · {path.stem}")
        self.resize(900, 760)
        lay = QVBoxLayout(self)
        tb = QToolBar()
        self.edit = QTextEdit()
        self.edit.setHtml(DQ.to_html(path))
        for text, fn in (("B", self._bold), ("I", self._italic), ("U", self._under)):
            a = tb.addAction(text, fn)
            f = QFont()
            f.setBold(text == "B")
            f.setItalic(text == "I")
            f.setUnderline(text == "U")
            a.setFont(f)
        self.size = QDoubleSpinBox()
        self.size.setRange(6, 48)
        self.size.setValue(12)
        self.size.setSuffix(" pt")
        tb.addWidget(self.size)
        tb.addAction("Size", self._size)
        tb.addSeparator()
        for text, al in (("Left", Qt.AlignmentFlag.AlignLeft), ("Centre", Qt.AlignmentFlag.AlignHCenter),
                         ("Right", Qt.AlignmentFlag.AlignRight), ("Justify", Qt.AlignmentFlag.AlignJustify)):
            tb.addAction(text, lambda a=al: self.edit.setAlignment(a))
        tb.addSeparator()
        tb.addAction("Undo", self.edit.undo)
        tb.addAction("Redo", self.edit.redo)
        lay.addWidget(tb)
        lay.addWidget(self.edit, 1)
        row = QHBoxLayout()
        row.addWidget(T.label("Pictures and the header are added when you save. To change pictures, use Word.", "Muted"))
        row.addStretch(1)
        row.addWidget(T.button("Save and open in Word", "", self._save_open))
        row.addWidget(T.button("Save", "primary", self._save))
        lay.addLayout(row)

    def _fmt(self, fn):
        f = QTextCharFormat()
        fn(f)
        self.edit.mergeCurrentCharFormat(f)

    def _bold(self):
        bold = self.edit.fontWeight() < QFont.Weight.Bold
        self._fmt(lambda f: f.setFontWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal))

    def _italic(self):
        on = not self.edit.fontItalic()
        self._fmt(lambda f: f.setFontItalic(on))

    def _under(self):
        on = not self.edit.fontUnderline()
        self._fmt(lambda f: f.setFontUnderline(on))

    def _size(self):
        v = self.size.value()
        self._fmt(lambda f: f.setFontPointSize(v))

    def _write(self) -> Path:
        from docx import Document  # noqa: PLC0415
        out = self.path.with_name(self.path.stem + " (edited).docx")
        self.DQ.from_qt(self.edit.document(), self.path, out)
        if self.opts.header_title or self.opts.left_photo or self.opts.right_photo:
            d = Document(str(out))
            TP._header_table(d, self.opts)
            d.save(str(out))
        self.ctx.register(out, "form")
        return out

    def _save(self):
        try:
            out = self._write()
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"Could not save: {e}")
            return
        T.info(self.parent() or self, f"Saved in the token folder: {out.name}")
        self.accept()

    def _save_open(self):
        try:
            out = self._write()
            open_with_system(out)
        except Exception as e:  # noqa: BLE001
            T.warn(self, f"Could not open: {e}")
            return
        self.accept()
