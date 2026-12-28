"""ID batch: several customers' cards at once, each with its own number of copies.

From the phone: the operator scans customer 1 front and back, customer 2 front and back, and so on;
each photo arrives tagged with the batch, the customer number and the copies wanted. From a scanner:
several cards on the glass in one scan are split into separate cards (detect.process_many).
On the PC every customer becomes a token with "ID card copy × copies", and one PDF per customer is
laid out at true size, ready to print one after another.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path

from . import detect as D
from . import layout as L


@dataclass
class BatchCustomer:
    batch: str
    no: int
    copies: int = 1
    name: str = ""
    front: Path | None = None
    back: Path | None = None
    front_img: object = None   # processed card (numpy BGR)
    back_img: object = None
    found: bool = True
    turned: int | None = None  # how the front was turned upright; the back is turned the same way
    job_id: int | None = None
    pdf: Path | None = None
    printed: bool = False

    @property
    def ready(self) -> bool:
        return self.front_img is not None

    @property
    def label(self) -> str:
        return self.name or f"Customer {self.no}"


@dataclass
class IdBatch:
    customers: dict[tuple[str, int], BatchCustomer] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add_photo(self, path: Path, side: str, batch: str, no: int, copies: int, name: str = "") -> BatchCustomer:
        img = D.load_image(str(path))
        with self.lock:
            c = self.customers.get((batch, no))
            hint = c.turned if c and side == "back" else None
        res = D.process_card(img, kind="ID-1", turned=hint)
        with self.lock:
            c = self.customers.get((batch, no))
            if c is None:
                c = self.customers[(batch, no)] = BatchCustomer(batch, no, copies, name)
            c.copies = copies
            if name:
                c.name = name
            if side == "back":
                c.back, c.back_img = path, res.image
            else:
                c.front, c.front_img, c.turned = path, res.image, res.turned
            c.found = c.found and res.found
        return c

    def add_scan(self, path: Path, copies: int = 1) -> list[BatchCustomer]:
        """Several cards on the scanner glass: each card becomes a customer (fronts only)."""
        img = D.load_image(str(path))
        cards = D.process_many(img)
        out = []
        with self.lock:
            batch = f"scan-{path.stem[-8:]}"
            for i, r in enumerate(cards, start=1):
                c = BatchCustomer(batch, i, copies, "", path, None, r.image, None, True)
                self.customers[(batch, i)] = c
                out.append(c)
        return out

    def list(self) -> list[BatchCustomer]:
        with self.lock:
            return sorted(self.customers.values(), key=lambda c: (c.batch, c.no))

    def remove(self, c: BatchCustomer) -> None:
        with self.lock:
            self.customers.pop((c.batch, c.no), None)

    def clear_done(self) -> None:
        with self.lock:
            for k in [k for k, c in self.customers.items() if c.printed]:
                self.customers.pop(k)


def sheets(c: BatchCustomer, duplex_mode: str = "same_page", ox: float = 0.0, oy: float = 0.0) -> L.Layout:
    """Every page to print for one customer: front (and back) × copies at true size on A4."""
    size = D.CARD_SIZES_MM["ID-1"]
    two = c.back_img is not None
    per = sheet_capacity(two, duplex_mode)
    pages = []
    left = c.copies
    mode = "same_page"
    while left > 0:
        n = min(left, per)
        if two and duplex_mode != "same_page":
            lay = L.duplex_layout(n, size, duplex_mode, ox, oy)
            mode = lay.mode
        elif not two:
            lay = L.fronts_layout(n, size)
        else:
            lay = L.same_page_layout(n, size)
        pages += lay.pages
        left -= n
    return L.Layout(pages=pages, mode=mode)


def render(c: BatchCustomer, out_dir: Path, duplex_mode: str = "same_page", stamp: str = "",
           ox: float = 0.0, oy: float = 0.0) -> Path:
    """One PDF for one customer, laid out by sheets()."""
    out_dir.mkdir(parents=True, exist_ok=True)
    front = c.front_img
    back = c.back_img
    if stamp:
        front = L.apply_stamp(front, stamp)
        if back is not None:
            back = L.apply_stamp(back, stamp)
    out = out_dir / f"id-batch-{c.batch}-{c.no:02d}.pdf"
    L.render_pdf(sheets(c, duplex_mode, ox, oy), front, back, out)
    c.pdf = out
    return out


def sheet_capacity(has_back: bool, duplex_mode: str) -> int:
    """Copies of one card that fit on one A4 sheet (front and back side by side takes two places)."""
    if not has_back or duplex_mode != "same_page":
        return L.MAX_PER_SIDE
    return L.MAX_PER_SIDE // 2
