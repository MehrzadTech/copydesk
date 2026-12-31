"""Fill a copy of a flat PDF. Marks are stored in displayed page points."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PySide6.QtCore import QByteArray, QMarginsF, QBuffer, QIODevice, QPointF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import QFont, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QScrollArea,
                               QSpinBox, QVBoxLayout)
from . import theme as T
from .preview import PdfPages


def _draw(painter, marks):
    for x, y, size, text in marks:
        font = QFont("Arial")
        font.setPixelSize(size)
        painter.setFont(font)
        painter.drawText(QPointF(x, y), text)


def filled_pdf(source, marks):
    """Merge transparent text onto marked pages without rasterising the original."""
    from pypdf import PdfReader, PdfWriter

    original = PdfReader(BytesIO(source))
    writer = PdfWriter(clone_from=original)
    for number, entries in marks.items():
        if not entries:
            continue
        page = writer.pages[number]
        if page.rotation:
            page.transfer_rotation_to_content()
        box = page.cropbox
        data = QByteArray()
        stream = QBuffer(data)
        stream.open(QIODevice.OpenModeFlag.WriteOnly)
        pdf = QPdfWriter(stream)
        pdf.setResolution(72)
        size = QPageSize(QSizeF(float(box.width), float(box.height)), QPageSize.Unit.Point,
                         "Form", QPageSize.SizeMatchPolicy.ExactMatch)
        pdf.setPageSize(size)
        pdf.setPageMargins(QMarginsF(0, 0, 0, 0))
        painter = QPainter(pdf)
        try:
            _draw(painter, entries)
        finally:
            painter.end()
        stream.close()
        overlay = PdfReader(BytesIO(bytes(data))).pages[0]
        page.merge_translated_page(overlay, float(box.left), float(box.bottom))
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


class _Page(QLabel):
    placed = Signal(object)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.placed.emit(event.position())


class JobFormDialog(QDialog):
    def __init__(self, path: Path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Fill a copy · " + path.name.split("_", 1)[-1])
        self.resize(870, 690)
        self.source = path.read_bytes()
        self.pages = PdfPages(self.source)
        self.marks = {}
        self.result_pdf = None
        layout = QVBoxLayout(self)
        layout.addWidget(T.label("Type a value, then click its baseline on the page. The original stays unchanged.", "Muted"))
        bar = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Name, date, marks or X for a checkbox")
        self.entry.returnPressed.connect(lambda: self.note.setText("Click the line where this text belongs."))
        bar.addWidget(self.entry, 1)
        self.size = QSpinBox()
        self.size.setRange(6, 36)
        self.size.setValue(11)
        self.size.setSuffix(" pt")
        bar.addWidget(self.size)
        self.undo = T.button("Undo on page", "", self._undo)
        bar.addWidget(self.undo)
        layout.addLayout(bar)
        self.scroll = QScrollArea()
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.page = _Page()
        self.page.placed.connect(self._place)
        self.scroll.setWidget(self.page)
        layout.addWidget(self.scroll, 1)
        self.note = T.label("", "Muted")
        layout.addWidget(self.note)
        row = QHBoxLayout()
        self.number = QSpinBox()
        self.number.setRange(1, self.pages.count)
        self.number.setPrefix("Page ")
        self.number.setSuffix(f" / {self.pages.count}")
        self.number.valueChanged.connect(self._load)
        row.addWidget(self.number)
        self.zoom = QSpinBox()
        self.zoom.setRange(75, 250)
        self.zoom.setSingleStep(25)
        self.zoom.setValue(125)
        self.zoom.setSuffix("%")
        self.zoom.valueChanged.connect(self._load)
        row.addWidget(self.zoom)
        row.addStretch()
        cancel = T.button("Cancel", "", self.reject)
        row.addWidget(cancel)
        self.save = T.button("Save filled copy", "primary", self._save)
        row.addWidget(self.save)
        layout.addLayout(row)
        for button in (self.save, self.undo, cancel):
            button.setAutoDefault(False)
        self._load()

    def _load(self):
        self.index = self.number.value() - 1
        width, height = self.pages.points(self.index)
        scale = min(self.zoom.value() / 100, 3600 / max(width, height))
        self.image = self.pages.page(self.index, QSize(round(width * scale), round(height * scale)))
        self.scale = self.image.width() / width
        self.page.setFixedSize(self.image.size())
        self.scroll.verticalScrollBar().setValue(0)
        self._paint()

    def _paint(self):
        from PySide6.QtGui import QPixmap
        image = self.image.copy()
        painter = QPainter(image)
        painter.scale(self.scale, self.scale)
        entries = self.marks.setdefault(self.index, [])
        _draw(painter, entries)
        painter.end()
        self.page.setPixmap(QPixmap.fromImage(image))
        self.undo.setEnabled(bool(entries))
        self.save.setEnabled(any(self.marks.values()))
        self.note.setText(f"{sum(map(len, self.marks.values()))} entries placed. Check each page before saving.")

    def _place(self, pos):
        text = self.entry.text().strip()
        if not text:
            self.note.setText("Enter text first, then click a line on the form.")
            self.entry.setFocus()
            return
        self.marks[self.index].append((pos.x() / self.scale, pos.y() / self.scale, self.size.value(), text))
        self.entry.clear()
        self.entry.setFocus()
        self._paint()

    def _undo(self):
        self.entry.setText(self.marks[self.index].pop()[3])
        self._paint()

    def _save(self):
        if self.entry.text().strip() and not T.ask(self, "The typed text has not been placed. Save without it?"):
            return
        try:
            self.result_pdf = filled_pdf(self.source, self.marks)
        except Exception as e:
            T.warn(self, f"Unable to fill this PDF. {e}")
            return
        self.accept()

