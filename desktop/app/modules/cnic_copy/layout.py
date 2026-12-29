"""True-size card layouts on A4: duplex (front page 1, back page 2) or both sides on one page.

Coordinates are millimetres from the top-left of the page. For a long-edge flip a front at x
needs its back at 210 − x − w at the same y. In two columns, each face of the sheet carries fronts on
the left and backs on the right, so a row always shows both sides of the card and the same face
printed behind it completes both copies. Printer calibration offsets are added to back
pages only.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from ... import config

PAGE_W, PAGE_H = config.A4_W_MM, config.A4_H_MM
MAX_PER_SIDE = 10
ROW_GAP, COL_GAP = 10.0, 16.7  # millimetres between cards on a sheet of four rows


@dataclass
class Placement:
    x: float
    y: float
    w: float
    h: float


@dataclass
class Layout:
    pages: list[list[tuple[Placement, str, int]]] = field(default_factory=list)  # (place, side, card index)
    mode: str = "duplex"


def grid_positions(n: int, w: float, h: float, page_w: float = PAGE_W, page_h: float = PAGE_H,
                   margin: float = 6.0) -> list[Placement]:
    """Centre up to n cards in a grid on the page, keeping a printable margin."""
    if n < 1:
        return []
    cols = max(1, min(n, int((page_w - 2 * margin + 3) // (w + 3))))
    cols = min(cols, 2) if w < 100 else 1
    rows = math.ceil(n / cols)
    avail_h = page_h - 2 * margin
    gap = min(ROW_GAP, max(0.0, (avail_h - rows * h) / max(rows - 1, 1)))
    if rows * h + (rows - 1) * gap > avail_h + 0.01:
        raise ValueError(f"{n} cards of {w} x {h} mm do not fit on one page")
    gap_x = min(COL_GAP, max(3.0, page_w - 2 * margin - cols * w))
    total_w = cols * w + (cols - 1) * gap_x
    total_h = rows * h + (rows - 1) * gap
    x0 = (page_w - total_w) / 2
    # Fewer rows than a full sheet start where a full sheet of four starts, so the paper can be cut the same way.
    full = max(rows, 4)
    y0 = (page_h - total_h) / 2
    if full * h + (full - 1) * ROW_GAP <= avail_h:
        y0 = (page_h - full * h - (full - 1) * ROW_GAP) / 2
    elif rows <= 2:
        y0 = 20.0
    out = []
    for i in range(n):
        r, c = divmod(i, cols)
        out.append(Placement(round(x0 + c * (w + gap_x), 3), round(y0 + r * (h + gap), 3), w, h))
    return out


def mirror_for_back(p: Placement, duplex_mode: str = "auto_long", ox: float = 0.0, oy: float = 0.0,
                    page_w: float = PAGE_W, page_h: float = PAGE_H) -> Placement:
    if duplex_mode == "auto_short":
        return Placement(round(p.x + ox, 3), round(page_h - p.y - p.h + oy, 3), p.w, p.h)
    # long-edge flip and manual flip (operator turns the sheet over its long edge)
    return Placement(round(page_w - p.x - p.w + ox, 3), round(p.y + oy, 3), p.w, p.h)


def duplex_layout(copies: int, size_mm: tuple[float, float], duplex_mode: str = "auto_long",
                  ox: float = 0.0, oy: float = 0.0) -> Layout:
    if not 1 <= copies <= MAX_PER_SIDE:
        raise ValueError(f"Copies per side must be 1 to {MAX_PER_SIDE}")
    w, h = size_mm
    fronts = grid_positions(copies, w, h)
    backs = [mirror_for_back(p, duplex_mode, ox, oy) for p in fronts]
    left = min(p.x for p in fronts)
    side = ["front" if p.x == left else "back" for p in fronts]  # right column: back on this face, front behind it
    other = {"front": "back", "back": "front"}
    return Layout(pages=[[(p, s, i) for i, (p, s) in enumerate(zip(fronts, side))],
                         [(p, other[s], i) for i, (p, s) in enumerate(zip(backs, side))]], mode="duplex")


def fronts_layout(copies: int, size_mm: tuple[float, float]) -> Layout:
    """Only the front was captured: nothing is left empty for a back."""
    return Layout(pages=[[(p, "front", i) for i, p in enumerate(grid_positions(copies, *size_mm))]], mode="same_page")


def fits(size_mm: tuple[float, float], most: int) -> int:
    """How many cards of this size go on one A4 page, up to `most`."""
    for n in range(most, 0, -1):
        try:
            grid_positions(n, *size_mm)
            return n
        except ValueError:
            continue
    return 0


@dataclass
class Job:
    """Any number of copies: full sheets, all alike, then one sheet with what is left."""
    layout: Layout
    per_sheet: int
    sheets: int
    print_runs: list[tuple[list[int], int]]  # (pages of the file, times to print them)


def copies_job(copies: int, size_mm: tuple[float, float], mode: str = "same_page", has_back: bool = True,
               duplex_mode: str = "auto_long", ox: float = 0.0, oy: float = 0.0) -> Job:
    """mode: same_page (front beside back) or duplex (back behind front). Without a back, fronts only."""
    if copies < 1:
        raise ValueError("At least one copy")
    pairs = fits(size_mm, MAX_PER_SIDE) // 2
    per = pairs if has_back and mode == "same_page" else fits(size_mm, MAX_PER_SIDE)

    def sheet(n: int) -> Layout:
        if not has_back:
            return fronts_layout(n, size_mm)
        if mode == "duplex":
            return duplex_layout(n, size_mm, duplex_mode, ox, oy)
        if pairs:
            return same_page_layout(n, size_mm)
        place = grid_positions(1, *size_mm)[0]  # too big for both on one page: a page each
        return Layout(pages=[[(place, "front", 0)], [(place, "back", 0)]], mode="same_page")
    per = max(per, 1)
    full, rest = divmod(copies, per)
    pages: list = []
    runs = []
    if full:
        one = sheet(per).pages
        pages = one * full
        runs.append((list(range(len(one))), full))
    if rest:
        last = sheet(rest).pages
        runs.append((list(range(len(pages), len(pages) + len(last))), 1))
        pages = pages + last
    paper = len(pages) // 2 if has_back and mode == "duplex" else len(pages)
    return Job(Layout(pages=pages, mode="duplex" if has_back and mode == "duplex" else "same_page"), per, paper, runs)


def same_page_layout(copies: int, size_mm: tuple[float, float]) -> Layout:
    """Front and back side by side (one-sided copiers). copies = sets per page (max 5 for ID-1)."""
    w, h = size_mm
    pairs = grid_positions(copies * 2, w, h)  # big cards take one column: front above back
    page = []
    for i, p in enumerate(pairs):
        page.append((p, "front" if i % 2 == 0 else "back", i // 2))
    return Layout(pages=[page], mode="same_page")


# ------------------------------------------------------------------ stamp

def _font(size: int):
    for name in ("arialbd.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "FreeSansBold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def apply_stamp(img_bgr: np.ndarray, text: str) -> np.ndarray:
    """Print 'For <purpose> only, <date>' across the card (NADRA advice on misuse of copies)."""
    if not text:
        return img_bgr
    base = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)).convert("RGBA")
    W, H = base.size
    layer = Image.new("RGBA", (int(W * 1.5), int(H * 1.5)), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    size = max(14, int(H / 9))
    f = _font(size)
    tw = d.textlength(text, font=f)
    while tw > 0.72 * math.hypot(W, H) and size > 10:
        size -= 2
        f = _font(size)
        tw = d.textlength(text, font=f)
    d.text(((layer.size[0] - tw) / 2, (layer.size[1] - size) / 2), text, font=f, fill=(200, 20, 20, 150))
    angle = math.degrees(math.atan2(H, W))
    layer = layer.rotate(angle, resample=Image.BICUBIC)
    lx, ly = (layer.size[0] - W) // 2, (layer.size[1] - H) // 2
    base.alpha_composite(layer.crop((lx, ly, lx + W, ly + H)))
    return cv2.cvtColor(np.array(base.convert("RGB")), cv2.COLOR_RGB2BGR)


# ------------------------------------------------------------------ PDF and DOCX

def _reader(img_bgr: np.ndarray) -> ImageReader:
    ok, buf = cv2.imencode(".png", img_bgr)
    return ImageReader(io.BytesIO(buf.tobytes()))


def render_pdf(layout: Layout, front: np.ndarray, back: np.ndarray | None, out: Path,
               crop_marks: bool = True) -> Path:
    c = canvas.Canvas(str(out), pagesize=(PAGE_W * mm, PAGE_H * mm))
    c.setTitle("CopyDesk ID copy")
    rf = _reader(front)
    rb = _reader(back) if back is not None else None
    for page in layout.pages:
        for p, side, _ in page:
            r = rf if side == "front" else rb
            if r is None:
                continue
            x, y = p.x * mm, (PAGE_H - p.y - p.h) * mm
            c.drawImage(r, x, y, p.w * mm, p.h * mm)
            if crop_marks:
                _crop_marks(c, x, y, p.w * mm, p.h * mm)
        c.showPage()
    c.save()
    return out


def _crop_marks(c, x, y, w, h, L=3 * mm, g=1 * mm):
    c.setLineWidth(0.25)
    c.setStrokeGray(0.4)
    for cx, cy, dx, dy in ((x, y, -1, -1), (x + w, y, 1, -1), (x, y + h, -1, 1), (x + w, y + h, 1, 1)):
        c.line(cx + dx * g, cy, cx + dx * (g + L), cy)
        c.line(cx, cy + dy * g, cx, cy + dy * (g + L))


def render_docx(layout: Layout, front: np.ndarray, back: np.ndarray | None, out: Path) -> Path:
    """Editable .docx: each page is a fixed table whose cells sit at the exact millimetre positions."""
    from docx import Document  # noqa: PLC0415
    from docx.enum.section import WD_SECTION  # noqa: PLC0415
    from docx.oxml import OxmlElement  # noqa: PLC0415
    from docx.oxml.ns import qn  # noqa: PLC0415
    from docx.shared import Mm, Pt  # noqa: PLC0415

    made = {}

    def png(side):  # each side is encoded once, however many copies there are
        if side not in made:
            made[side] = cv2.imencode(".png", front if side == "front" else back)[1].tobytes()
        return io.BytesIO(made[side])

    doc = Document()
    for pi, page in enumerate(layout.pages):
        if pi == 0:
            sec = doc.sections[0]
            for p0 in list(doc.paragraphs):  # template's empty paragraph
                p0._p.getparent().remove(p0._p)
        else:
            sec = doc.add_section(WD_SECTION.NEW_PAGE)
        sec.page_width, sec.page_height = Mm(PAGE_W), Mm(PAGE_H)
        top = min(p.y for p, _, _ in page)
        sec.top_margin = Mm(max(0.0, top))
        sec.bottom_margin = Mm(0)
        sec.left_margin = Mm(0)
        sec.right_margin = Mm(0)
        sec.header_distance = Mm(0)
        sec.footer_distance = Mm(0)
        xs = sorted({round(p.x, 3) for p, _, _ in page})
        ys = sorted({round(p.y, 3) for p, _, _ in page})
        w, h = page[0][0].w, page[0][0].h
        # column widths: spacer, card, gap, card, ...
        cols, col_x = [], []
        cur = 0.0
        for x in xs:
            cols.append(x - cur)
            col_x.append(None)
            cols.append(w)
            col_x.append(x)
            cur = x + w
        rows, row_y = [], []
        cur = top
        for i, y in enumerate(ys):
            if i > 0:
                rows.append(y - cur)
                row_y.append(None)
            rows.append(h)
            row_y.append(y)
            cur = y + h
        table = doc.add_table(rows=len(rows), cols=len(cols))
        tbl = table._tbl
        tblPr = tbl.tblPr
        layout_el = OxmlElement("w:tblLayout")
        layout_el.set(qn("w:type"), "fixed")
        tblPr.append(layout_el)
        mar = OxmlElement("w:tblCellMar")
        for side in ("top", "left", "bottom", "right"):
            e = OxmlElement(f"w:{side}")
            e.set(qn("w:w"), "0")
            e.set(qn("w:type"), "dxa")
            mar.append(e)
        tblPr.append(mar)
        ind = OxmlElement("w:tblInd")
        ind.set(qn("w:w"), "0")
        ind.set(qn("w:type"), "dxa")
        tblPr.append(ind)
        table.autofit = False
        for ci, cw in enumerate(cols):
            table.columns[ci].width = Mm(max(cw, 0.1))
        lookup = {(round(p.x, 3), round(p.y, 3)): side for p, side, _ in page}
        for ri, rh in enumerate(rows):
            tr = table.rows[ri]
            tr.height = Mm(max(rh, 0.1))
            trPr = tr._tr.get_or_add_trPr()
            hr = OxmlElement("w:trHeight")
            hr.set(qn("w:val"), str(int(max(rh, 0.1) / 25.4 * 1440)))
            hr.set(qn("w:hRule"), "exact")
            for old in trPr.findall(qn("w:trHeight")):
                trPr.remove(old)
            trPr.append(hr)
            for ci, cw in enumerate(cols):
                cell = tr.cells[ci]
                cell.width = Mm(max(cw, 0.1))
                p = cell.paragraphs[0]
                pf = p.paragraph_format
                pf.space_before = pf.space_after = Mm(0)
                pf.line_spacing = 1.0
                if row_y[ri] is not None and col_x[ci] is not None:
                    side = lookup.get((col_x[ci], row_y[ri]))
                    img = front if side == "front" else back
                    if side and img is not None:
                        p.add_run().add_picture(png(side), width=Mm(w), height=Mm(h))
    # Word needs a paragraph after the last table; section-break paragraphs follow the others.
    doc.add_paragraph()
    for para in doc.paragraphs:
        pf = para.paragraph_format
        pf.space_before = pf.space_after = Mm(0)
        pf.line_spacing = Pt(1)
    doc.save(str(out))
    return out


def calibration_pdf(out: Path, duplex_mode: str = "auto_long") -> Path:
    """Two-page sheet with crosshairs. Print double-sided, hold to the light, measure the shift."""
    c = canvas.Canvas(str(out), pagesize=(PAGE_W * mm, PAGE_H * mm))
    marks = [(30, 30), (180, 30), (105, 148.5), (30, 267), (180, 267)]
    for page in ("front", "back"):
        for (x, y) in marks:
            if page == "back":
                p = mirror_for_back(Placement(x, y, 0, 0), duplex_mode)
                x, y = p.x, p.y
            cx, cy = x * mm, (PAGE_H - y) * mm
            c.setLineWidth(0.3)
            c.line(cx - 12 * mm, cy, cx + 12 * mm, cy)
            c.line(cx, cy - 12 * mm, cx, cy + 12 * mm)
            c.circle(cx, cy, 5 * mm)
            for t in range(-10, 11, 2):
                L = 2.5 if t % 10 == 0 else 1.2
                c.line(cx + t * mm, cy - L * mm, cx + t * mm, cy + L * mm)
                c.line(cx - L * mm, cy + t * mm, cx + L * mm, cy + t * mm)
        c.setFont("Helvetica-Bold", 12)
        c.drawCentredString(PAGE_W * mm / 2, (PAGE_H - 60) * mm, f"CopyDesk duplex calibration: {page.upper()}")
        c.setFont("Helvetica", 9)
        lines = ["Print this sheet double-sided, then hold it up to a light.",
                 "Each tick is 1 mm. If the back cross sits to the RIGHT of the front cross, enter a negative X;",
                 "if it sits LOWER, enter a negative Y. Enter the offsets in Settings > Printers."]
        for i, t in enumerate(lines):
            c.drawCentredString(PAGE_W * mm / 2, (PAGE_H - 70 - i * 5) * mm, t)
        c.showPage()
    c.save()
    return out


def preview_image(layout: Layout, front: np.ndarray, back: np.ndarray | None, page: int, px_per_mm: float = 3.0
                  ) -> np.ndarray:
    """Draw one A4 page as an image for the on-screen preview (exact proportions)."""
    W, H = int(PAGE_W * px_per_mm), int(PAGE_H * px_per_mm)
    canvas_img = np.full((H, W, 3), 255, np.uint8)
    for p, side, _ in layout.pages[page]:
        img = front if side == "front" else back
        if img is None:
            continue
        x, y = int(round(p.x * px_per_mm)), int(round(p.y * px_per_mm))
        w, h = int(round(p.w * px_per_mm)), int(round(p.h * px_per_mm))
        x, y = max(0, min(x, W - w)), max(0, min(y, H - h))
        canvas_img[y:y + h, x:x + w] = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
        cv2.rectangle(canvas_img, (x, y), (x + w - 1, y + h - 1), (200, 200, 200), 1)
    return canvas_img
