"""Missed billing: pages printed against pages billed, for a day.

Printed comes from the Windows print queue (devices/page_meter.py). For a printer whose own counter was
typed in Page count check, that counter is used instead, because it also knows the copies made at its glass.

To compare like with like:
* an ID card copy, photo sheet or PVC card is one page to bill, on one side or two;
* a typed form, Urdu page or scan is billed by its own rate, so only extra copies need a page bill;
* tickets and test pages need no bill;
* photocopies from a machine that isn't connected are left out, unless its counter was typed.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

K_DAY = "page_meter_day"              # last day the queue was watched
K_SEPARATE = "copies_separate"        # photocopies come from a machine this PC can't count (default on)
WARN_FROM = 10                        # a few spoiled pages a day are normal

NOT_PAGES = {"lamination", "scan_pdf", "urdu_typing"}   # priced per page, but no page to compare
ONE_PAGE = {"passport_set", "pvc_card"}                 # not priced per page, but one page each


@dataclass(frozen=True)
class Check:
    printed: int
    billed: int
    copies_left_out: int    # photocopies billed but not compared

    @property
    def missed(self) -> int:
        return max(0, self.printed - self.billed)

    @property
    def warn(self) -> bool:
        return self.missed >= WARN_FROM


def mark_running(db) -> None:
    today = date.today().isoformat()
    if db.get(K_DAY) != today:
        db.set(K_DAY, today)


def counters(db, day: str) -> dict[str, int]:
    """Pages by printer, where both of the day's counters were typed."""
    return {r["printer"]: r["end_count"] - r["start_count"] for r in
            db.q("SELECT * FROM printer_count WHERE day=? AND start_count IS NOT NULL AND end_count >= start_count", (day,))}


def queue(db, day: str) -> dict[str, int]:
    return {r[0]: int(r[1]) for r in db.q("SELECT printer, SUM(pages) FROM print_log WHERE day=? GROUP BY printer", (day,))}


def billed(db, day: str, with_copies: bool) -> tuple[int, int]:
    """(pages billed, photocopies left out)."""
    n = left_out = 0
    for r in db.q("SELECT i.service_code, i.source, i.qty, p.unit FROM job_item i JOIN job j ON j.id=i.job_id "
                  "LEFT JOIN price_item p ON p.service_code=i.service_code WHERE j.day=? AND j.status <> 'cancelled'", (day,)):
        base = r["service_code"].split(".", 1)[0]
        if base in NOT_PAGES or not (r["unit"] == "page" or base in ONE_PAGE):
            continue
        if not with_copies and (base == "bw_copy" or r["source"] == "copier"):
            left_out += int(r["qty"])
        else:
            n += int(r["qty"])
    return n, left_out


def for_day(db, day: str | None = None) -> Check | None:
    """None when nothing counted the pages that day."""
    day = day or date.today().isoformat()
    typed, seen = counters(db, day), queue(db, day)
    if not typed and not seen and db.get(K_DAY) != day:
        return None
    printed = sum({**seen, **typed}.values())
    n, left_out = billed(db, day, bool(typed) or not db.get(K_SEPARATE, True))
    return Check(printed, n, left_out)


def extra_copies(pdf, copies: int) -> int:
    """Pages to bill when the first copy is already on the ticket under its own rate."""
    if copies <= 1:
        return 0
    from pypdf import PdfReader  # noqa: PLC0415
    return len(PdfReader(str(pdf)).pages) * (copies - 1)
