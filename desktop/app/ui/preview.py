"""One preview for every screen: PDF, pictures, Word, Excel and text, page by page, with a bigger view.

Files are read into memory and closed at once, so a file on show can still be moved or deleted.
Office files show CopyDesk's own quick view first, then the exact pages once Word or Excel has made them."""
from __future__ import annotations

import html
import tempfile
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QMarginsF, QRectF, QSize, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QImageReader, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextDocument
from PySide6.QtWidgets import QDialog, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from .. import config
from ..devices import printers
from . import theme as T

MAX_BYTES = 200 * 1024 * 1024
QUICK_BYTES = 1_500_000      # bigger Office files wait for Word or Excel
TEXT_TYPES = {".txt", ".csv"}
_office = threading.Lock()   # one Word or Excel at a time


class PreviewError(Exception):
    pass


# ---------------------------------------------------------------- what can be shown
# Each source has a page count and page(i, box) -> QImage no bigger than it needs to be for the box.

def _fit(w: float, h: float, box: QSize) -> float:
    return min(box.width() / max(1.0, w), box.height() / max(1.0, h))


def to_qimage(img) -> QImage:
    if isinstance(img, QImage):
        return img
    a = np.ascontiguousarray(img)
    if a.ndim == 2:
        return QImage(a.data, a.shape[1], a.shape[0], a.shape[1], QImage.Format.Format_Grayscale8).copy()
    return QImage(a.data, a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format.Format_BGR888).copy()


class PdfPages:
    def __init__(self, data: bytes):
        from PySide6.QtPdf import QPdfDocument  # noqa: PLC0415
        self._data = QByteArray(data)
        self._buf = QBuffer(self._data)
        self._buf.open(QIODevice.OpenModeFlag.ReadOnly)
        self.doc = QPdfDocument()
        self.doc.load(self._buf)
        if self.doc.status() != QPdfDocument.Status.Ready:
            locked = self.doc.error() == QPdfDocument.Error.IncorrectPassword
            raise PreviewError("This PDF has a password. Open it to type the password." if locked
                               else "This PDF could not be read.")
        self.count = self.doc.pageCount()

    def points(self, i: int) -> tuple[float, float]:
        s = self.doc.pagePointSize(i)
        return s.width(), s.height()

    def page(self, i: int, box: QSize) -> QImage:
        w, h = self.points(i)
        s = _fit(w, h, box)
        got = self.doc.render(i, QSize(max(1, round(w * s)), max(1, round(h * s))))
        out = QImage(got.size(), QImage.Format.Format_RGB32)   # pages have no background of their own
        out.fill(Qt.GlobalColor.white)
        p = QPainter(out)
        p.drawImage(0, 0, got)
        p.end()
        return out


class PicturePages:
    """Pictures as they are: a list, or a count and a function that makes page i."""

    def __init__(self, count: int, make):
        self.count, self._make = count, make

    def points(self, i: int) -> tuple[float, float]:
        img = to_qimage(self._make(i))
        return img.width() * 72 / 150, img.height() * 72 / 150

    def page(self, i: int, box: QSize) -> QImage:
        img = to_qimage(self._make(i))
        if img.width() > box.width() or img.height() > box.height():
            img = img.scaled(box, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return img


class PhotoFile:
    """A picture file. on_paper: placed on the A4 sheet the way it prints."""

    def __init__(self, data: bytes, on_paper: bool = False):
        buf = QBuffer()
        buf.setData(QByteArray(data))
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        r = QImageReader(buf)
        self.full = r.size()
        if self.full.isValid() and max(self.full.width(), self.full.height()) > 2600:   # phone photos: enough for the screen
            r.setScaledSize(self.full.scaled(2600, 2600, Qt.AspectRatioMode.KeepAspectRatio))
        self.img = r.read()
        if self.img.isNull():
            raise PreviewError("This picture could not be read.")
        if not self.full.isValid():
            self.full = self.img.size()
        per_m = self.img.dotsPerMeterX() * 0.0254 or 150, self.img.dotsPerMeterY() * 0.0254 or 150
        self._pts = self.full.width() * 72 / max(1, per_m[0]), self.full.height() * 72 / max(1, per_m[1])
        self.count, self.on_paper = 1, on_paper

    def points(self, i: int) -> tuple[float, float]:
        return self._pts

    def page(self, i: int, box: QSize) -> QImage:
        if self.on_paper:
            return printers.photo_page(self.img, 25.4 * _fit(210, 297, box))
        if self.img.width() <= box.width() and self.img.height() <= box.height():
            return self.img
        return self.img.scaled(box, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


class Adjusted:
    """Another source as it prints with a preset, or in black and white."""

    def __init__(self, src, preset: dict | None, header: dict | None, colour: bool):
        self.src, self.header, self.colour = src, header, colour
        self.preset = {**preset, "colour": colour} if preset else None
        self.count = src.count

    def page(self, i: int, box: QSize) -> QImage:
        if self.preset is None:
            img = self.src.page(i, box)
            return img if self.colour else img.convertToFormat(QImage.Format.Format_Grayscale8)
        from ..modules import doc_presets as DP  # noqa: PLC0415
        dpi = 25.4 * _fit(*DP.page_mm(self.preset), box)
        return printers.preset_page(self.src.page(i, box), *self.src.points(i), i, self.preset, self.header, dpi)


def html_pdf(text: str, page_mm=(210, 297), margins_mm=(20, 20, 20, 20)) -> bytes:
    """Text with simple formatting, laid out on pages."""
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    w = QPdfWriter(buf)
    w.setResolution(150)
    w.setPageLayout(QPageLayout(QPageSize(QSizeF(*page_mm), QPageSize.Unit.Millimeter, "Page"),
                                QPageLayout.Orientation.Portrait, QMarginsF(*margins_mm), QPageLayout.Unit.Millimeter))
    doc = QTextDocument()
    doc.documentLayout().setPaintDevice(w)
    doc.setDocumentMargin(0)
    doc.setHtml(text)
    area = w.pageLayout().paintRectPixels(w.resolution())
    doc.setPageSize(QSizeF(area.width(), area.height()))
    p = QPainter(w)
    for i in range(doc.pageCount()):
        if i:
            w.newPage()
        p.save()
        p.translate(0, -i * area.height())
        doc.drawContents(p, QRectF(0, i * area.height(), area.width(), area.height()))
        p.restore()
    p.end()
    return bytes(buf.data())


def _docx_pdf(path: Path) -> bytes:
    from docx import Document  # noqa: PLC0415

    from ..modules import docx_qt as DQ  # noqa: PLC0415
    s = Document(str(path)).sections[0]
    mm = lambda v, d: v.mm if v is not None else d  # noqa: E731
    return html_pdf(DQ.to_html(path, view=True), (mm(s.page_width, 210), mm(s.page_height, 297)),
                    (mm(s.left_margin, 20), max(0.0, mm(s.top_margin, 20)), mm(s.right_margin, 20), max(0.0, mm(s.bottom_margin, 20))))


def _xlsx_pdf(path: Path, rows: int = 300, cols: int = 30) -> bytes:
    """A plain view of the first sheet. Totals that Excel has not worked out yet stay empty."""
    from openpyxl import load_workbook  # noqa: PLC0415
    wb = load_workbook(str(path), data_only=True)
    ws = wb.active if wb.active is not None else wb.worksheets[0]
    hidden, spans = set(), {}
    for m in ws.merged_cells.ranges:
        spans[(m.min_row, m.min_col)] = (m.max_row - m.min_row + 1, m.max_col - m.min_col + 1)
        hidden |= {(r, c) for r in range(m.min_row, min(m.max_row, rows) + 1)
                   for c in range(m.min_col, min(m.max_col, cols) + 1)} - {(m.min_row, m.min_col)}
    body = []
    for row in ws.iter_rows(max_row=min(ws.max_row, rows), max_col=min(ws.max_column, cols)):
        cells = []
        for c in row:
            at = (c.row, c.column)
            if at in hidden:
                continue
            v = "" if c.value is None else (f"{c.value:g}" if isinstance(c.value, float) else str(c.value))
            t = html.escape(v).replace("\n", "<br>") or "&nbsp;"
            if c.font is not None and c.font.b:
                t = f"<b>{t}</b>"
            fill = ""
            if c.fill is not None and c.fill.fill_type == "solid" and isinstance(c.fill.fgColor.rgb, str):
                fill = f' bgcolor="#{c.fill.fgColor.rgb[-6:]}"'
            if c.font is not None and c.font.color is not None and isinstance(c.font.color.rgb, str):
                t = f'<span style="color:#{c.font.color.rgb[-6:]}">{t}</span>'
            rs, cs = spans.get(at, (1, 1))
            al = c.alignment.horizontal if c.alignment is not None else None
            al = al if al in ("center", "right") else ("right" if isinstance(c.value, (int, float)) else "left")
            cells.append(f'<td rowspan="{rs}" colspan="{cs}" align="{al}"{fill}>{t}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    page = (297, 210) if ws.page_setup.orientation == "landscape" else (210, 297)
    return html_pdf('<html><body style="font-family:Calibri,Arial; font-size:9pt"><table border="1" cellspacing="0" '
                    'cellpadding="3" width="100%">' + "".join(body) + "</table></body></html>", page, (12, 12, 12, 12))


def quick_office(path: Path) -> bytes | None:
    """CopyDesk's own view of a Word or Excel file, or None when it can't read this one."""
    make = {".docx": _docx_pdf, ".xlsx": _xlsx_pdf}.get(path.suffix.lower())
    try:
        return make(path) if make and path.stat().st_size <= QUICK_BYTES else None
    except Exception:  # noqa: BLE001  (damaged or protected file)
        return None


def _text(data: bytes) -> str:
    data = data[:200_000]
    for enc in ("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


# ---------------------------------------------------------------- widgets

class PageView(QWidget):
    """Paints one page, scaled to the room there is. The page is made again when the room changes."""

    def __init__(self, high: int = 300):
        super().__init__()
        self.src, self.index, self.text = None, 0, ""
        self._img: QImage | None = None
        self._high = high
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._again = QTimer(self)
        self._again.setSingleShot(True)
        self._again.timeout.connect(self._make)

    def sizeHint(self):  # noqa: N802
        return QSize(260, self._high)

    def minimumSizeHint(self):  # noqa: N802
        return QSize(170, min(self._high, 200))

    def show_page(self, src, index: int, text: str = ""):
        self.src, self.index, self.text = src, index, text
        self._make()

    def _make(self):
        self._img = None
        if self.src is not None:
            r = self.devicePixelRatioF()
            box = QSize(max(40, int((self.width() - 12) * r)), max(40, int((self.height() - 12) * r)))
            try:
                self._img = self.src.page(self.index, box)
                self._img.setDevicePixelRatio(r)
            except Exception as e:  # noqa: BLE001  (a preview must never stop the counter)
                self.text = f"No preview: {e}"
        self.update()

    def resizeEvent(self, e):  # noqa: N802
        super().resizeEvent(e)
        if self.src is not None:
            self._again.start(60)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), T.BG)
        if self._img is None or self._img.isNull():
            p.setPen(T.MUTED)
            p.drawText(self.rect().adjusted(12, 12, -12, -12), int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), T._tr(self.text))
            return
        size = QSizeF(self._img.size()) / self._img.devicePixelRatio()
        room = QSizeF(self.width() - 12, self.height() - 12)
        if size.width() > room.width() or size.height() > room.height():
            size.scale(room, Qt.AspectRatioMode.KeepAspectRatio)
        at = QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2, size.width(), size.height())
        p.drawImage(at, self._img)
        p.setPen(T.LINE)
        p.drawRect(at)


class DocPreview(QWidget):
    """Preview with page buttons and a bigger view. Call show_file, show_pages, show_pdf or clear."""

    page_changed = Signal(int)
    shown = Signal()                       # something new is on show
    _read = Signal(int, object, str)       # job number, bytes or None, note (from the worker thread)

    def __init__(self, empty: str = "Nothing to show yet", high: int = 300):
        super().__init__()
        self.empty, self.src, self.index = empty, None, 0
        self._job = 0                      # newest request; answers to older ones are dropped
        self._ask: tuple | None = None
        self._made: OrderedDict[tuple, bytes] = OrderedDict()   # Office files already turned into pages
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.view = PageView(high)
        self.view.setCursor(Qt.CursorShape.PointingHandCursor)
        self.view.mouseReleaseEvent = lambda _e: self.bigger()
        lay.addWidget(self.view, 1)
        self.note = T.label("", "Muted", wrap=True)
        self.note.hide()
        lay.addWidget(self.note)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.b_prev = T.button("‹", "", lambda: self.go(self.index - 1), "Page before")
        self.b_next = T.button("›", "", lambda: self.go(self.index + 1), "Next page")
        self.where = T.label("", "Muted")
        self.b_big = T.button("🔍  Bigger", "ghost", self.bigger, "Show it large, with zoom")
        for b in (self.b_prev, self.b_next):
            b.setFixedWidth(38)
        row.addWidget(self.b_prev)
        row.addWidget(self.where)
        row.addWidget(self.b_next)
        row.addStretch(1)
        row.addWidget(self.b_big)
        lay.addLayout(row)
        self._read.connect(self._got)
        self.clear()

    # ---- what to show
    def clear(self, text: str | None = None):
        self._job += 1
        self._ask = None
        self._set(None, text=text if text is not None else self.empty)

    def show_pages(self, count: int, make, index: int = 0, note: str = ""):
        """make(i) gives page i as an OpenCV picture or QImage."""
        self._job += 1
        self._ask = None
        self._set(PicturePages(count, make) if count else None, index, note)

    def show_picture(self, img, note: str = ""):
        self.show_pages(1, lambda _i: img, 0, note)

    def show_pdf(self, data: bytes, note: str = "", keep_page: bool = False):
        self._job += 1
        self._ask = None
        try:
            self._set(PdfPages(data), self.index if keep_page else 0, note)
        except PreviewError as e:
            self._set(None, text=str(e))

    def show_file(self, path, preset: dict | None = None, header: dict | None = None, colour: bool = True,
                  on_paper: bool = False):
        """on_paper: pictures are shown on the sheet they print on. preset and colour: as they will print."""
        path = Path(path)
        same = self._ask is not None and self._ask[0] == path
        self._job += 1
        self._ask = (path, preset, header, colour, on_paper)
        self._keep = self.index if same else 0
        if not same:
            self._set(None, text="Opening…")
        threading.Thread(target=self._work, args=(self._job, path), daemon=True).start()

    # ---- reading (worker thread: plain bytes only, no Qt pictures)
    def _work(self, job: int, path: Path):
        def tell(data, note=""):
            try:
                self._read.emit(job, data, note)
            except RuntimeError:   # the screen is gone
                pass
        try:
            st = path.stat()
            if st.st_size > MAX_BYTES:
                tell(None, "This file is too big to preview. Use Open.")
                return
            if path.suffix.lower() not in printers.OFFICE - TEXT_TYPES:
                tell(path.read_bytes())
                return
            key = (str(path), st.st_mtime_ns, st.st_size)
            got = self._made.get(key)
            if got is None:
                tell(None, "quick")
                with _office:
                    if job != self._job:
                        return
                    got = self._convert(path)
                self._made[key] = got
                while len(self._made) > 5:
                    self._made.popitem(last=False)
            tell(got, "pages")
        except printers.PrintError:
            tell(None, "no office")
        except OSError:
            tell(None, "This file is no longer there.")

    @staticmethod
    def _convert(path: Path) -> bytes:
        base = config.workspace_dir() / "_convert"
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=base, ignore_cleanup_errors=True) as d:
            return printers.office_to_pdf(path, Path(d), quiet=True).read_bytes()

    def _got(self, job: int, data, note: str):
        if job != self._job or self._ask is None:
            return
        path, preset, header, colour, on_paper = self._ask
        ext = path.suffix.lower()
        say = ""
        try:
            if note == "quick":
                data = quick_office(path)
                if data is None:
                    self._set(None, text="Opening in Word or Excel…")
                    return
                say = "Quick view. The exact pages come in a moment…"
            elif note == "no office":
                if self.src is None:
                    self._set(None, text="Microsoft Office or LibreOffice is needed to show this file.")
                else:
                    self._say("Quick view. Lines may sit a little differently in Word or Excel.")
                return
            elif data is None:
                self._set(None, text=note)
                return
            if ext in printers.IMAGES:
                src = PhotoFile(data, on_paper and preset is None)
            elif ext in TEXT_TYPES:
                body = html.escape(_text(data))
                src = PdfPages(html_pdf(f'<html><body><pre style="font-family:Consolas,monospace; font-size:10pt; white-space:pre-wrap">{body}</pre></body></html>'))
            else:
                src = PdfPages(data)
        except PreviewError as e:
            self._set(None, text=str(e))
            return
        if preset is not None or not colour:
            src = Adjusted(src, preset, header, colour)
        self._set(src, self._keep, say)

    # ---- showing
    def _say(self, note: str):
        self.note.setText(note)
        self.note.setVisible(bool(note))

    def _set(self, src, index: int = 0, note: str = "", text: str = ""):
        self.src = src
        n = src.count if src is not None else 0
        self.index = max(0, min(index, n - 1))
        self._say(note)
        self.view.show_page(src, self.index, text)
        self._buttons()
        self.shown.emit()

    def _buttons(self):
        n = self.src.count if self.src is not None else 0
        for w in (self.b_prev, self.b_next, self.where):
            w.setVisible(n > 1)
        self.where.setText(f"{self.index + 1} / {n}")
        self.b_prev.setEnabled(self.index > 0)
        self.b_next.setEnabled(self.index < n - 1)
        self.b_big.setEnabled(n > 0)

    def go(self, i: int):
        if self.src is None or not 0 <= i < self.src.count or i == self.index:
            return
        self.index = i
        self.view.show_page(self.src, i)
        self._buttons()
        self.page_changed.emit(i)

    def bigger(self):
        if self.src is not None:
            BigPreview(self.src, self.index, self).show()


class BigPreview(QDialog):
    """The same pages in a large window, with zoom."""

    def __init__(self, src, index: int = 0, parent=None, title: str = "Preview", path: Path | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(title)
        self.src, self.index, self.zoom = src, index, 1.0
        room = self.screen().availableGeometry()
        self.resize(min(980, room.width() - 40), room.height() - 60)
        lay = QVBoxLayout(self)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.view = PageView(500)
        self.area.setWidget(self.view)
        lay.addWidget(self.area, 1)
        row = QHBoxLayout()
        self.b_prev = T.button("‹", "", lambda: self.go(self.index - 1), "Page before")
        self.where = T.label("", "Muted")
        self.b_next = T.button("›", "", lambda: self.go(self.index + 1), "Next page")
        row.addWidget(self.b_prev)
        row.addWidget(self.where)
        row.addWidget(self.b_next)
        row.addStretch(1)
        row.addWidget(T.button("−", "", lambda: self._zoom(self.zoom / 1.3), "Smaller"))
        row.addWidget(T.button("Whole page", "", lambda: self._zoom(1.0)))
        row.addWidget(T.button("＋", "", lambda: self._zoom(self.zoom * 1.3), "Bigger"))
        row.addStretch(1)
        if path is not None:
            from PySide6.QtCore import QUrl  # noqa: PLC0415
            from PySide6.QtGui import QDesktopServices  # noqa: PLC0415
            row.addWidget(T.button("Open", "", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))))
        row.addWidget(T.button("Close", "primary", self.close))
        lay.addLayout(row)
        self.go(index, True)
        if parent is not None:
            parent.installEventFilter(self)

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self.parent() and ev.type() == QEvent.Type.Hide and not ev.spontaneous():
            self.close()   # the screen was left or locked: an ID card must not stay on show
        return super().eventFilter(obj, ev)

    def go(self, i: int, first: bool = False):
        if not 0 <= i < self.src.count or (i == self.index and not first):
            return
        self.index = i
        self.view.show_page(self.src, i)
        self.area.verticalScrollBar().setValue(0)
        self.where.setText(f"{i + 1} / {self.src.count}")
        self.b_prev.setEnabled(i > 0)
        self.b_next.setEnabled(i < self.src.count - 1)

    def _zoom(self, z: float):
        self.zoom = max(1.0, min(5.0, z))
        room = self.area.viewport().size()
        self.view.setMinimumSize(room * self.zoom if self.zoom > 1 else QSize(0, 0))


def show_pdf_file(parent, path: Path, title: str = "Preview") -> None:
    """A report CopyDesk has just made, shown inside the app (with Open for the PC's own PDF program)."""
    try:
        BigPreview(PdfPages(Path(path).read_bytes()), 0, parent, title, Path(path)).show()
    except (OSError, PreviewError) as e:
        T.warn(parent, str(e))
