"""Counter logic: prices, tokens, job tickets, payments, udhaar ledger and cash close.

Pure functions over ShopDB so they can be tested without the UI.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from ...storage.db import ShopDB, now_iso, today_iso

METHODS = ["cash", "jazzcash", "easypaisa", "raast", "bank"]
METHOD_NAMES = {"cash": "Cash", "jazzcash": "JazzCash", "easypaisa": "Easypaisa", "raast": "Raast", "bank": "Bank"}
STATUSES = ["waiting", "working", "ready", "delivered", "cancelled"]


class CounterError(Exception):
    pass


def money(x: float) -> str:
    return f"Rs {x:,.0f}" if abs(x - round(x)) < 0.005 else f"Rs {x:,.2f}"


# ---------------------------------------------------------------- prices

def price_row(db: ShopDB, code: str):
    r = db.one("SELECT * FROM price_item WHERE service_code=? AND active=1", (code,))
    if r is None:
        raise CounterError(f"No price set for '{code}'. Add it in Settings > Prices.")
    return r


def unit_price(db: ShopDB, code: str, qty: float) -> float:
    r = price_row(db, code)
    if r["bulk_price"] is not None and r["bulk_from_qty"] and qty >= r["bulk_from_qty"]:
        return float(r["bulk_price"])
    return float(r["unit_price"])


# ---------------------------------------------------------------- jobs

def next_token(db: ShopDB, day: str | None = None) -> int:
    day = day or today_iso()
    return int(db.val("SELECT COALESCE(MAX(token_no),0) FROM job WHERE day=?", (day,), 0)) + 1


def new_job(db: ShopDB, staff_id: int | None, customer_id: int | None = None, purpose: str = "",
            day: str | None = None) -> int:
    day = day or today_iso()
    with db.tx():
        tok = next_token(db, day)
        return db.exec("INSERT INTO job(token_no,day,customer_id,staff_id,purpose_stamp,created_at) "
                       "VALUES(?,?,?,?,?,?)", (tok, day, customer_id, staff_id, purpose, now_iso()))


def job(db: ShopDB, job_id: int):
    r = db.one("SELECT j.*, c.display_name AS customer_name FROM job j LEFT JOIN customer c "
               "ON c.id=j.customer_id WHERE j.id=?", (job_id,))
    if r is None:
        raise CounterError("Token not found")
    return r


def jobs_for_day(db: ShopDB, day: str | None = None, include_done: bool = True):
    day = day or today_iso()
    sql = ("SELECT j.*, c.display_name AS customer_name FROM job j LEFT JOIN customer c ON c.id=j.customer_id "
           "WHERE j.day=?")
    if not include_done:
        sql += " AND j.status NOT IN ('delivered','cancelled')"
    return db.q(sql + " ORDER BY j.token_no", (day,))


def items(db: ShopDB, job_id: int):
    return db.q("SELECT * FROM job_item WHERE job_id=? ORDER BY id", (job_id,))


def _recalc(db: ShopDB, job_id: int) -> float:
    total = float(db.val("SELECT COALESCE(SUM(line_total),0) FROM job_item WHERE job_id=?", (job_id,), 0))
    db.exec("UPDATE job SET total=? WHERE id=?", (round(total, 2), job_id))
    return total


def _ensure_open(db: ShopDB, job_id: int) -> None:
    st = job(db, job_id)["status"]
    if st in ("delivered", "cancelled"):
        raise CounterError(f"This token is {st}; open a new token for more work.")


def add_item(db: ShopDB, job_id: int, code: str, qty: float = 1, label: str | None = None,
             price: float | None = None, source: str = "counter") -> int:
    if qty <= 0:
        raise CounterError("Quantity must be more than zero")
    _ensure_open(db, job_id)
    r = price_row(db, code)
    up = float(price) if price is not None else unit_price(db, code, qty)
    iid = db.exec("INSERT INTO job_item(job_id,service_code,label,qty,unit_price,line_total,source) "
                  "VALUES(?,?,?,?,?,?,?)", (job_id, code, label or r["label_en"], qty, up, round(up * qty, 2), source))
    if job(db, job_id)["status"] == "waiting":
        db.exec("UPDATE job SET status='working' WHERE id=?", (job_id,))
    _recalc(db, job_id)
    return iid


def remove_item(db: ShopDB, item_id: int) -> None:
    r = db.one("SELECT job_id FROM job_item WHERE id=?", (item_id,))
    if r:
        _ensure_open(db, r["job_id"])
        db.exec("DELETE FROM job_item WHERE id=?", (item_id,))
        _recalc(db, r["job_id"])


def set_status(db: ShopDB, job_id: int, status: str) -> None:
    if status not in STATUSES:
        raise CounterError("Unknown status")
    if status == "delivered":
        if due(db, job_id) > 0.004:
            raise CounterError("Take payment or move the rest to udhaar before marking delivered.")
        db.exec("UPDATE job SET status=?, delivered_at=? WHERE id=?", (status, now_iso(), job_id))
    else:
        db.exec("UPDATE job SET status=? WHERE id=?", (status, job_id))


def set_customer(db: ShopDB, job_id: int, customer_id: int | None) -> None:
    db.exec("UPDATE job SET customer_id=? WHERE id=?", (customer_id, job_id))


def set_purpose(db: ShopDB, job_id: int, purpose: str) -> None:
    db.exec("UPDATE job SET purpose_stamp=? WHERE id=?", (purpose.strip(), job_id))


def udhaar_for_job(db: ShopDB, job_id: int) -> float:
    return float(db.val("SELECT COALESCE(SUM(amount),0) FROM ledger_entry WHERE job_id=? AND type='credit'",
                        (job_id,), 0))


def due(db: ShopDB, job_id: int) -> float:
    j = job(db, job_id)
    return round(float(j["total"]) - float(j["paid"]) - udhaar_for_job(db, job_id), 2)


def take_payment(db: ShopDB, job_id: int, amount: float, method: str, staff_id: int | None) -> float:
    """Record money received for a token. Returns change to give back (cash only)."""
    if method not in METHODS:
        raise CounterError("Unknown payment method")
    if amount <= 0:
        raise CounterError("Amount must be more than zero")
    d = due(db, job_id)
    if d <= 0:
        raise CounterError("Nothing is due on this token")
    applied = min(amount, d)
    change = round(amount - applied, 2) if method == "cash" else 0.0
    if amount > d and method != "cash":
        raise CounterError(f"Only {money(d)} is due; digital payments must match the amount due.")
    with db.tx():
        db.conn.execute("INSERT INTO payment(job_id,amount,method,created_at,staff_id) VALUES(?,?,?,?,?)",
                        (job_id, applied, method, now_iso(), staff_id))
        db.conn.execute("UPDATE job SET paid=paid+? WHERE id=?", (applied, job_id))
    return change


def move_to_udhaar(db: ShopDB, job_id: int, customer_id: int, staff_id: int | None) -> float:
    d = due(db, job_id)
    if d <= 0:
        raise CounterError("Nothing is due on this token")
    c = db.one("SELECT * FROM customer WHERE id=?", (customer_id,))
    if c is None:
        raise CounterError("Customer not found")
    if c["credit_limit"] and balance(db, customer_id) + d > float(c["credit_limit"]) + 0.004:
        raise CounterError(f"{c['display_name']}'s credit limit is {money(c['credit_limit'])}; "
                           f"the balance would be {money(balance(db, customer_id) + d)}.")
    with db.tx():
        db.conn.execute("UPDATE job SET customer_id=? WHERE id=?", (customer_id, job_id))
        db.conn.execute("INSERT INTO ledger_entry(customer_id,job_id,type,amount,method,created_at,staff_id,note) "
                        "VALUES(?,?,?,?,?,?,?,?)", (customer_id, job_id, "credit", d, "", now_iso(), staff_id,
                                                    f"Token {job(db, job_id)['token_no']}"))
    return d


def cancel_job(db: ShopDB, job_id: int) -> None:
    if float(job(db, job_id)["paid"]) > 0 or udhaar_for_job(db, job_id) > 0:
        raise CounterError("This token has payments or udhaar; ask the owner to adjust it instead.")
    db.exec("UPDATE job SET status='cancelled' WHERE id=?", (job_id,))


# ---------------------------------------------------------------- customers and ledger

def add_customer(db: ShopDB, name: str, phone: str = "", kind: str = "regular", credit_limit: float = 0) -> int:
    if not name.strip():
        raise CounterError("Name is needed")
    return db.exec("INSERT INTO customer(display_name,phone,kind,credit_limit,created_at) VALUES(?,?,?,?,?)",
                   (name.strip(), phone.strip(), kind, credit_limit, now_iso()))


def balance(db: ShopDB, customer_id: int) -> float:
    r = db.one("SELECT COALESCE(SUM(CASE type WHEN 'credit' THEN amount WHEN 'adjustment' THEN amount "
               "ELSE -amount END),0) FROM ledger_entry WHERE customer_id=?", (customer_id,))
    return round(float(r[0]), 2)


def customers_with_balance(db: ShopDB, search: str = ""):
    rows = db.q("SELECT c.*, COALESCE(SUM(CASE l.type WHEN 'credit' THEN l.amount WHEN 'adjustment' THEN l.amount "
                "WHEN 'payment' THEN -l.amount END),0) AS balance, MAX(l.created_at) AS last_at "
                "FROM customer c LEFT JOIN ledger_entry l ON l.customer_id=c.id "
                "WHERE c.display_name LIKE ? OR c.phone LIKE ? GROUP BY c.id ORDER BY balance DESC, c.display_name",
                (f"%{search}%", f"%{search}%"))
    return rows


def ledger_payment(db: ShopDB, customer_id: int, amount: float, method: str, staff_id: int | None,
                   note: str = "") -> int:
    if amount <= 0:
        raise CounterError("Amount must be more than zero")
    if method not in METHODS:
        raise CounterError("Unknown payment method")
    return db.exec("INSERT INTO ledger_entry(customer_id,type,amount,method,created_at,staff_id,note) "
                   "VALUES(?,?,?,?,?,?,?)", (customer_id, "payment", amount, method, now_iso(), staff_id, note))


def ledger_credit(db: ShopDB, customer_id: int, amount: float, staff_id: int | None, note: str = "") -> int:
    if amount <= 0:
        raise CounterError("Amount must be more than zero")
    return db.exec("INSERT INTO ledger_entry(customer_id,type,amount,method,created_at,staff_id,note) "
                   "VALUES(?,?,?,?,?,?,?)", (customer_id, "credit", amount, "", now_iso(), staff_id, note))


def ledger_adjustment(db: ShopDB, customer_id: int, amount: float, owner_id: int, note: str) -> int:
    """Owner only. Positive raises the balance, negative lowers it (e.g. a discount)."""
    if not note.strip():
        raise CounterError("Write why the balance is adjusted")
    eid = db.exec("INSERT INTO ledger_entry(customer_id,type,amount,method,created_at,staff_id,note) "
                  "VALUES(?,?,?,?,?,?,?)", (customer_id, "adjustment", amount, "", now_iso(), owner_id, note))
    db.audit("ledger_adjustment", owner_id, f"customer {customer_id}: {amount} ({note})")
    return eid


def statement(db: ShopDB, customer_id: int, start: str | None = None, end: str | None = None):
    """Entries with running balance. Returns (opening, rows[dict], closing)."""
    start = start or "0000-01-01"
    end = end or "9999-12-31"
    op = db.one("SELECT COALESCE(SUM(CASE type WHEN 'payment' THEN -amount ELSE amount END),0) FROM ledger_entry "
                "WHERE customer_id=? AND substr(created_at,1,10) < ?", (customer_id, start))[0]
    run = float(op)
    out = []
    for r in db.q("SELECT * FROM ledger_entry WHERE customer_id=? AND substr(created_at,1,10) BETWEEN ? AND ? "
                  "ORDER BY created_at, id", (customer_id, start, end)):
        amt = float(r["amount"])
        run += -amt if r["type"] == "payment" else amt
        out.append({**dict(r), "running": round(run, 2)})
    return round(float(op), 2), out, round(run, 2)


# ---------------------------------------------------------------- cash close

@dataclass
class DaySummary:
    day: str
    jobs: int
    delivered: int
    billed: float
    cash_in: float
    digital_in: float
    digital_by_method: dict
    new_udhaar: float
    udhaar_received: float
    cash_out: float
    opening: float
    expected: float
    closed: bool
    counted: float = 0.0


def opening_cash(db: ShopDB, day: str) -> float:
    r = db.one("SELECT closing FROM cash_day WHERE day < ? AND closed_at IS NOT NULL ORDER BY day DESC LIMIT 1", (day,))
    if r is not None:
        return float(r["closing"])
    return float(db.get("opening_cash", 0) or 0)


def add_cash_out(db: ShopDB, amount: float, note: str, staff_id: int | None, day: str | None = None) -> int:
    if amount <= 0:
        raise CounterError("Amount must be more than zero")
    return db.exec("INSERT INTO cash_out(day,amount,note,staff_id,created_at) VALUES(?,?,?,?,?)",
                   (day or today_iso(), amount, note, staff_id, now_iso()))


def day_summary(db: ShopDB, day: str | None = None) -> DaySummary:
    day = day or today_iso()
    jobs = db.q("SELECT status, total FROM job WHERE day=? AND status!='cancelled'", (day,))
    pay = db.q("SELECT method, SUM(amount) s FROM payment WHERE substr(created_at,1,10)=? GROUP BY method", (day,))
    lpay = db.q("SELECT method, SUM(amount) s FROM ledger_entry WHERE type='payment' AND substr(created_at,1,10)=? "
                "GROUP BY method", (day,))
    by: dict[str, float] = {}
    for r in list(pay) + list(lpay):
        by[r["method"]] = by.get(r["method"], 0.0) + float(r["s"] or 0)
    cash_in = by.pop("cash", 0.0)
    udhaar_received = float(sum(float(r["s"] or 0) for r in lpay))
    new_udhaar = float(db.val("SELECT COALESCE(SUM(amount),0) FROM ledger_entry WHERE type='credit' AND "
                              "substr(created_at,1,10)=?", (day,), 0))
    out = float(db.val("SELECT COALESCE(SUM(amount),0) FROM cash_out WHERE day=?", (day,), 0))
    opening = opening_cash(db, day)
    closed = db.one("SELECT * FROM cash_day WHERE day=? AND closed_at IS NOT NULL", (day,))
    return DaySummary(day=day, jobs=len(jobs), delivered=sum(1 for j in jobs if j["status"] == "delivered"),
                      billed=round(sum(float(j["total"]) for j in jobs), 2), cash_in=round(cash_in, 2),
                      digital_in=round(sum(by.values()), 2), digital_by_method={k: round(v, 2) for k, v in by.items()},
                      new_udhaar=round(new_udhaar, 2), udhaar_received=round(udhaar_received, 2),
                      cash_out=round(out, 2), opening=round(opening, 2),
                      expected=round(opening + cash_in - out, 2), closed=closed is not None,
                      counted=float(closed["counted"]) if closed else 0.0)


def close_day(db: ShopDB, counted: float, owner_id: int, day: str | None = None) -> DaySummary:
    s = day_summary(db, day)
    if s.closed:
        raise CounterError(f"{s.day} is already closed")
    db.exec("INSERT INTO cash_day(day,opening,cash_in,cash_out,digital_in,new_udhaar,expected,counted,closing,"
            "closed_by,closed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET "
            "opening=excluded.opening, cash_in=excluded.cash_in, cash_out=excluded.cash_out, "
            "digital_in=excluded.digital_in, new_udhaar=excluded.new_udhaar, expected=excluded.expected, "
            "counted=excluded.counted, closing=excluded.closing, closed_by=excluded.closed_by, "
            "closed_at=excluded.closed_at",
            (s.day, s.opening, s.cash_in, s.cash_out, s.digital_in, s.new_udhaar, s.expected, counted, counted,
             owner_id, now_iso()))
    db.audit("cash_close", owner_id, f"{s.day}: expected {s.expected}, counted {counted}")
    s.closed = True
    s.counted = counted
    return s


def is_today_locked_for_new_jobs(db: ShopDB) -> bool:
    return db.one("SELECT 1 FROM cash_day WHERE day=? AND closed_at IS NOT NULL", (date.today().isoformat(),)) is not None


def ticket_kinds(db: ShopDB, job_id: int) -> list[str]:
    return sorted({r["label"] for r in items(db, job_id)})


def stamp_text(purpose: str, when: datetime | None = None) -> str:
    when = when or datetime.now()
    return f"For {purpose.strip()} only, {when:%d-%m-%Y}" if purpose.strip() else ""
