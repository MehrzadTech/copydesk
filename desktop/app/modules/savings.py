"""Time saved: how much counter time CopyDesk saved this shop, worked out from the work it really did.

Jobs are counted from the bills and day closings on this PC. The minutes per job are estimates the owner can
change, so the report always shows them. When in doubt it counts less: copies of one job never add time, and
work typed straight on the Counter (photocopies, lamination, binding) is left out because CopyDesk did not do it.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..i18n import tr

K_MINUTES = "savings_minutes"   # {kind: [by hand, with CopyDesk]}, only what the owner changed
WORTH_SAYING = 30               # minutes; below this a reminder says nothing about time saved


@dataclass(frozen=True)
class Kind:
    key: str
    name: str
    hand: float     # minutes for one job without CopyDesk (estimate)
    app: float      # minutes for one job with it (estimate)
    where: str      # which bill lines are this work (i = job_item)
    once: bool = True   # the same line twice on one token (a file saved again) is one job


KINDS = [
    Kind("id_copy", "ID card copies", 3, 1, "(i.service_code='id_copy' AND (i.source IN ('scanner','batch') "
         "OR i.label LIKE 'ID card copy × %') AND i.source<>'repeat')", False),
    Kind("passport", "Passport photo sheets", 10, 3, "(i.service_code LIKE 'passport_set%' AND i.source='webcam')", False),
    Kind("portal", "Portal upload packs", 8, 3, "(i.service_code='portal_pack' AND i.label LIKE 'Portal upload pack: %' "
         "AND i.source<>'repeat')"),
    Kind("scan_pdf", "Scans made into a PDF", 4, 2, "(i.service_code='scan_pdf' AND i.source='scanner')"),
    Kind("pvc", "PVC cards", 6, 2, "(i.service_code='pvc_card' AND i.source='scanner')"),
    Kind("bulk_cards", "Bulk ID cards (a whole list)", 30, 10, "(i.service_code='bulk_card' AND i.source='cards')"),
    Kind("forms", "Forms and applications", 15, 6, "(i.service_code='form_typing' AND i.label LIKE 'Form: %' "
         "AND i.source<>'repeat')"),
    Kind("cards", "Wedding and visiting cards", 40, 8, "(i.service_code='card_design' AND i.source='cards')"),
    Kind("templates", "Word and Excel templates", 8, 3, "(i.source='template')"),
    Kind("papers", "School papers typed", 40, 25, "(i.service_code='form_typing' AND i.source='paper')"),
    Kind("inbox", "Customer files printed", 2, 1, "(i.source='inbox')"),
    Kind("reprint", "Old jobs printed again", 3, 1, "(i.source='reprint')"),
    Kind("statement", "Customer statements", 10, 1, ""),
    Kind("cash", "Day closings", 15, 5, ""),
]


@dataclass
class Line:
    key: str
    name: str
    jobs: int
    hand: float
    app: float

    @property
    def saved(self) -> float:
        return self.jobs * max(0.0, self.hand - self.app)


@dataclass
class Report:
    lines: list[Line]
    days: int       # days with this work

    @property
    def jobs(self) -> int:
        return sum(x.jobs for x in self.lines)

    @property
    def minutes(self) -> float:
        return sum(x.saved for x in self.lines)


def minutes(db) -> dict[str, tuple[float, float]]:
    mine = db.get(K_MINUTES) or {}
    return {k.key: tuple(mine.get(k.key) or (k.hand, k.app)) for k in KINDS}


def set_minutes(db, values: dict[str, tuple[float, float]]) -> None:
    """Keeps only what differs from the standard estimates."""
    std = {k.key: (k.hand, k.app) for k in KINDS}
    db.set(K_MINUTES, {k: [float(h), float(a)] for k, (h, a) in values.items() if k in std and (h, a) != std[k]})


def report(db, start: str = "0000-01-01", end: str = "9999-12-31") -> Report:
    """Work done from start to end (dates, both included)."""
    each = minutes(db)
    days: set[str] = set()
    out = []
    for k in KINDS:
        if k.key == "cash":
            rows = db.q("SELECT day FROM cash_day WHERE closed_at IS NOT NULL AND day BETWEEN ? AND ?", (start, end))
        elif k.key == "statement":   # the same statement made twice in a day is one
            rows = db.q("SELECT DISTINCT substr(at,1,10) AS day, detail FROM audit_log WHERE action='export' "
                        "AND detail LIKE 'statement %' AND substr(at,1,10) BETWEEN ? AND ?", (start, end))
        else:
            what = "DISTINCT j.day AS day, i.job_id, i.label" if k.once else "j.day AS day, i.id"
            rows = db.q(f"SELECT {what} FROM job_item i JOIN job j ON j.id=i.job_id "
                        f"WHERE j.status<>'cancelled' AND j.day BETWEEN ? AND ? AND {k.where}", (start, end))
        days.update(r["day"] for r in rows)
        out.append(Line(k.key, k.name, len(rows), *each[k.key]))
    return Report(out, len(days))


def time_text(mins: float) -> str:
    """Hours and minutes, rounded down to 5 minutes: it is an estimate and must not look exact."""
    m = int(mins)
    if m >= 10:
        m -= m % 5
    h, m = divmod(m, 60)
    if h == 1:
        return tr("1 h {m} min").format(m=m) if m else tr("1 h")
    if h and m:
        return tr("{h} h {m} min").format(h=h, m=m)
    return tr("{h} h").format(h=h) if h else tr("{m} min").format(m=m)


def trial_message(db, status) -> str:
    """The line at the top of the screen when a free trial is about to end or has ended; empty for paid plans."""
    if (status.body or {}).get("plan") != "trial":
        return ""
    if status.state == "expired":
        first = tr("Your free trial has ended. The ledger, statements and backups stay open.")
    elif status.state == "valid":
        first = (tr("Your free trial ends today.") if status.days_left <= 0
                 else tr("Your free trial ends tomorrow.") if status.days_left == 1
                 else tr("Your free trial ends in {n} days.").format(n=status.days_left))
    else:
        return ""
    r = report(db)
    if r.minutes >= WORTH_SAYING:
        first += " " + tr("So far CopyDesk has saved you about {t} in {n} jobs.").format(t=time_text(r.minutes), n=r.jobs)
    return first + " " + tr("Choose a package on copydesk.mehrzad.pk to keep working.")
