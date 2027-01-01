"""Offline page assembly. Original files are read-only, including when export fails."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas


@dataclass(frozen=True)
class Page:
    path: Path
    index: int
    rotation: int = 0


def _open(path):
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ValueError(f"{path.name} is protected. Choose an unlocked copy.")
    fields = reader.get_fields() or {}
    if any(f.get("/FT") == "/Sig" and f.get("/V") for f in fields.values()):
        raise ValueError(f"{path.name} is signed. Keep the signed original unchanged.")
    return reader


def pages(path):
    return [Page(path, n) for n in range(len(_open(path).pages))]


def _bytes(writer):
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def assemble(items):
    if not items:
        raise ValueError("Add at least one page.")
    writer, sources = PdfWriter(), {}
    for item in items:
        if item.path not in sources:
            reader = _open(item.path)
            if reader.get_fields():
                raise ValueError("Interactive forms need a print-ready PDF copy first. The original was not changed.")
            sources[item.path] = reader
        page = writer.add_page(sources[item.path].pages[item.index])
        if item.rotation:
            page.rotate(item.rotation)
    return _bytes(writer)


def booklet_order(count):
    """Left-bound, short-edge duplex. Each pair is one side of a landscape sheet."""
    padded = ((count + 3) // 4) * 4
    order = [i if i < count else None for i in range(padded)]
    for i in range(0, padded // 2, 2):
        yield order[-i - 1], order[i]
        yield order[i + 1], order[-i - 2]


def booklet(data):
    reader = PdfWriter(clone_from=PdfReader(BytesIO(data)))
    writer = PdfWriter()
    width, height = landscape(A4)
    for pair in booklet_order(len(reader.pages)):
        out = writer.add_blank_page(width, height)
        for side, n in enumerate(pair):
            if n is None:
                continue
            page = reader.pages[n]
            if page.rotation:
                page.transfer_rotation_to_content()
            box = page.cropbox
            w, h = float(box.width), float(box.height)
            k = min((width / 2 - 24) / w, (height - 24) / h)
            x = side * width / 2 + (width / 2 - w * k) / 2
            y = (height - h * k) / 2
            move = Transformation().translate(-float(box.left), -float(box.bottom)).scale(k).translate(x, y)
            out.merge_transformed_page(page, move)
    return _bytes(writer)


def _render(pdf, index, dpi):
    from PySide6.QtCore import QSize
    w, h = pdf.points(index)
    scale = min(dpi / 72, 3000 / max(w, h))
    return pdf.page(index, QSize(max(1, round(w * scale)), max(1, round(h * scale))))


def compress(data, kb):
    """Only rasterise when the user selects a target. Keep physical page dimensions."""
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
    from ..ui.preview import PdfPages
    target = kb * 1024
    if not kb or len(data) <= target:
        return data
    pdf = PdfPages(data)
    best = data
    for dpi, quality in [(180, 82), (150, 68), (120, 58), (96, 47), (72, 36), (60, 30), (50, 24)]:
        stream = BytesIO()
        canvas = Canvas(stream, pageCompression=1)
        for i in range(pdf.count):
            w, h = pdf.points(i)
            img = _render(pdf, i, dpi)
            raw = QByteArray()
            buf = QBuffer(raw)
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            if not img.save(buf, "JPEG", quality):
                raise ValueError("Cannot encode page as JPEG.")
            buf.close()
            canvas.setPageSize((w, h))
            canvas.drawImage(ImageReader(BytesIO(bytes(raw))), 0, 0, w, h)
            canvas.showPage()
        canvas.save()
        if len(stream.getvalue()) < len(best):
            best = stream.getvalue()
        if len(best) <= target:
            break
    return best


async def _recognise(image):
    from winrt.windows.media.ocr import OcrEngine
    import winrt.windows.globalization  # register language types
    import winrt.windows.foundation.collections
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter

    lang = next((lang for lang in OcrEngine.available_recognizer_languages
                 if lang.language_tag.lower().startswith("en")), None)
    if not lang:
        raise ValueError("Install the English OCR language pack in Windows settings.")
    engine = OcrEngine.try_create_from_language(lang)
    if engine is None:
        raise ValueError("English OCR is unavailable.")
    with DataWriter() as writer, SoftwareBitmap(BitmapPixelFormat.BGRA8, image.width(), image.height()) as bitmap:
        writer.write_bytes(bytes(image.constBits()))
        bitmap.copy_from_buffer(writer.detach_buffer())
        result = await engine.recognize_async(bitmap)
        return [(word.text, word.bounding_rect) for line in result.lines for word in line.words]


def searchable(data):
    """Keep visible pages intact and add an invisible text layer to image-only pages."""
    from ..ui.preview import PdfPages
    pdf = PdfPages(data)
    reader, writer = PdfReader(BytesIO(data)), PdfWriter()
    words = 0
    for i, source in enumerate(reader.pages):
        page = writer.add_page(source)
        if page.extract_text().strip():
            continue
        img = _render(pdf, i, 200)
        try:
            recognised = asyncio.run(_recognise(img))
        except ImportError as e:
            raise ValueError("Windows OCR components are missing. Install CopyDesk requirements.") from e
        if recognised:
            words += len(recognised)
            if page.rotation:
                page.transfer_rotation_to_content()
            box = page.cropbox
            w, h = float(box.width), float(box.height)
            sx, sy = w / img.width(), h / img.height()
            layer = BytesIO()
            canvas = Canvas(layer, pagesize=(w, h), pageCompression=1)
            for word, rect in recognised:
                size = max(1, rect.height * sy)
                text = canvas.beginText(rect.x * sx, h - (rect.y + rect.height) * sy)
                text.setFont("Helvetica", size)
                text.setTextRenderMode(3)
                text.setHorizScale(100 * rect.width * sx / max(1, canvas.stringWidth(word, "Helvetica", size)))
                text.textOut(word + " ")
                canvas.drawText(text)
            canvas.showPage()
            canvas.save()
            page.merge_translated_page(PdfReader(BytesIO(layer.getvalue())).pages[0], float(box.left), float(box.bottom))
    return _bytes(writer), words


def build(items, layout="normal", kb=0, ocr=False):
    data = assemble(items)
    data = compress(data, kb)
    count = 0
    if ocr:
        data, count = searchable(data)
    if layout == "booklet":
        data = booklet(data)
    return data, count



def split(data, folder):
    reader = PdfReader(BytesIO(data))
    folder.mkdir()
    for number, page in enumerate(reader.pages, 1):
        writer = PdfWriter()
        writer.add_page(page)
        (folder / f"Page-{number:03}.pdf").write_bytes(_bytes(writer))
