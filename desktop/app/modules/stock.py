"""Stock alerts: paper, toner and lamination pouches.

The shop counts what it has (for example 4 reams). What was used since that count comes from the jobs
billed on this PC, so nobody types anything after a job. An item is "low" when what is left reaches its
alert level.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

DEFAULT_ITEMS = [
    # name, unit, per_unit, uses (service codes), alert_at
    ("A4 paper", "ream", 500, "bw_copy,bw_print,colour_print,id_copy,form_print,urdu_typing", 2),
    ("Black toner", "cartridge", 2000, "bw_copy,bw_print,id_copy,form_print,urdu_typing", 0.2),
    ("Colour ink", "set", 500, "colour_print", 0.2),
    ("Lamination pouches", "pack of 100", 100, "lamination", 0.3),
    ("PVC cards", "pack of 100", 100, "pvc_card", 0.2),
]


@dataclass
class StockLine:
    id: int
    name: str
    unit: str
    per_unit: float
    uses: list[str]
    counted: float
    counted_at: str
    used: float          # in units
    left: float          # in units
    alert_at: float

    @property
    def low(self) -> bool:
        return self.left <= self.alert_at

    def left_text(self) -> str:
        if self.per_unit >= 50 and self.left < 1:
            return f"about {max(0, round(self.left * self.per_unit))} sheets"
        return f"{max(0.0, self.left):.1f} {self.unit}".replace(".0 ", " ")


def _now() -> str:
    from ..storage.db import now_iso  # noqa: PLC0415  (same format as job.created_at)
    return now_iso()


def ensure_defaults(db) -> None:
    if db.val("SELECT COUNT(*) FROM stock_item", (), 0):
        return
    for name, unit, per, uses, alert in DEFAULT_ITEMS:
        db.exec("INSERT INTO stock_item(name, unit, per_unit, uses, counted_qty, counted_at, alert_at, active) VALUES (?,?,?,?,0,?,?,0)",
                (name, unit, per, uses, _now(), alert))


def _used_pieces(db, uses: list[str], since: str) -> float:
    if not uses:
        return 0.0
    marks = ",".join("?" * len(uses))
    # paper-quality rates ("bw_print.premium") count with their service
    return float(db.val("SELECT COALESCE(SUM(i.qty),0) FROM job_item i JOIN job j ON j.id = i.job_id "
                        f"WHERE (i.service_code IN ({marks}) OR substr(i.service_code, 1, instr(i.service_code || '.', '.') - 1) IN ({marks})) "
                        "AND j.created_at >= ? AND j.status <> 'cancelled'",
                        (*uses, *uses, since), 0) or 0)


def lines(db, active_only: bool = True) -> list[StockLine]:
    ensure_defaults(db)
    out = []
    q = "SELECT * FROM stock_item" + (" WHERE active=1" if active_only else "") + " ORDER BY id"
    for r in db.q(q):
        uses = [u.strip() for u in (r["uses"] or "").split(",") if u.strip()]
        used = _used_pieces(db, uses, r["counted_at"]) / max(1.0, float(r["per_unit"]))
        out.append(StockLine(r["id"], r["name"], r["unit"], float(r["per_unit"]), uses, float(r["counted_qty"]),
                             r["counted_at"], used, float(r["counted_qty"]) - used, float(r["alert_at"])))
    return out


def low(db) -> list[StockLine]:
    return [x for x in lines(db) if x.low]


def count(db, item_id: int, qty: float) -> None:
    """The shop counted what it has now (for example after buying paper)."""
    db.exec("UPDATE stock_item SET counted_qty=?, counted_at=?, active=1 WHERE id=?", (max(0.0, float(qty)), _now(), item_id))


def save(db, item_id: int | None, name: str, unit: str, per_unit: float, uses: str, alert_at: float, active: bool = True) -> int:
    name = name.strip()[:40]
    if not name:
        raise ValueError("Give the item a name.")
    if item_id:
        db.exec("UPDATE stock_item SET name=?, unit=?, per_unit=?, uses=?, alert_at=?, active=? WHERE id=?",
                (name, unit.strip()[:20] or "piece", max(1.0, float(per_unit)), uses, max(0.0, float(alert_at)), 1 if active else 0, item_id))
        return item_id
    return db.exec("INSERT INTO stock_item(name, unit, per_unit, uses, counted_qty, counted_at, alert_at, active) VALUES (?,?,?,?,0,?,?,?)",
                   (name, unit.strip()[:20] or "piece", max(1.0, float(per_unit)), uses, _now(), max(0.0, float(alert_at)), 1 if active else 0))


def cloud_low(db) -> list[dict]:
    """What goes to the owner's phone: item name, what is left and its unit. Nothing else."""
    return [{"name": x.name, "left": round(x.left * x.per_unit) if x.left < 1 else round(x.left), "unit": "sheets" if x.left < 1 else x.unit}
            for x in low(db)]


def pages_on(db, day: str) -> int:
    """Pages printed or copied on a day (page-priced items)."""
    return int(db.val("SELECT COALESCE(SUM(i.qty),0) FROM job_item i JOIN job j ON j.id=i.job_id JOIN price_item p ON p.service_code=i.service_code "
                      "WHERE j.day=? AND p.unit='page' AND j.status <> 'cancelled'", (day,), 0) or 0)
