"""Rates by paper quality and the shop's printers.

Every service has one rate (its code, like "bw_print"). A service can also have a rate per paper
quality: "bw_print.premium" is B&W print on premium 80 gsm paper. When the worker picks a paper at
print time, billing takes that paper's rate if the shop has one, else the normal rate.

Printers: the shop says which printer does B&W work and which does colour, so the print window
starts on the right one.

Only the shop's Main PC changes rates and shop settings; the other PCs take them from the shop's
shared setup. A shop with one PC (or no cloud licence yet) changes them on that PC.
"""
from __future__ import annotations

K_PAPERS = "paper_types"
K_PRINTERS = "printer_roles"
K_PC_NO = "pc_no"

DEFAULT_PAPERS = [
    {"code": "", "name": "Normal paper (70 gsm)"},
    {"code": "premium", "name": "Premium paper (80 gsm)"},
    {"code": "legal", "name": "Legal size paper"},
    {"code": "glossy", "name": "Glossy / photo paper"},
]

# Extra default rates added to shops that set up before paper rates existed.
PAPER_RATES = [
    ("bw_copy.premium", "B&W photocopy A4, premium 80 gsm", "سیاہ و سفید فوٹو کاپی (اچھا کاغذ)", "page", 10),
    ("bw_copy.legal", "B&W photocopy, Legal size", "فوٹو کاپی لیگل سائز", "page", 8),
    ("bw_print.premium", "B&W print A4, premium 80 gsm", "سیاہ و سفید پرنٹ (اچھا کاغذ)", "page", 15),
    ("colour_print.premium", "Colour print A4, premium 80 gsm", "رنگین پرنٹ (اچھا کاغذ)", "page", 60),
    ("colour_print.glossy", "Colour print on glossy photo paper", "رنگین پرنٹ فوٹو پیپر", "page", 100),
]


def papers(db) -> list[dict]:
    v = db.get(K_PAPERS)
    if isinstance(v, list) and v:
        return v
    return [dict(p) for p in DEFAULT_PAPERS]


def save_papers(db, rows: list[dict]) -> None:
    out, seen = [], set()
    for r in rows:
        code = "".join(ch for ch in str(r.get("code", "")).lower() if ch.isalnum())[:20]
        name = str(r.get("name", "")).strip()[:40]
        if code in seen or not name:
            continue
        seen.add(code)
        out.append({"code": code, "name": name})
    if "" not in seen:
        out.insert(0, dict(DEFAULT_PAPERS[0]))
    db.set(K_PAPERS, out)


def code_for(db, base: str, paper: str = "") -> str:
    """The rate code to bill: the paper's own rate when the shop has one, else the normal rate."""
    if paper:
        c = f"{base}.{paper}"
        if db.val("SELECT 1 FROM price_item WHERE service_code=? AND active=1", (c,), None):
            return c
    return base


def papers_for(db, base: str) -> list[dict]:
    """Papers that have their own rate for this service (normal paper always first)."""
    have = {r[0].split(".", 1)[1] for r in db.q("SELECT service_code FROM price_item WHERE service_code LIKE ? AND active=1", (base + ".%",))}
    return [p for p in papers(db) if p["code"] == "" or p["code"] in have]


def base_of(code: str) -> str:
    return code.split(".", 1)[0]


def add_paper_rates(db, factor: float = 1.0) -> int:
    """Adds the paper-quality rates a shop doesn't have yet; never changes a rate the shop set."""
    from ..storage.db import round_to  # noqa: PLC0415
    n = 0
    for code, en, ur, unit, price in PAPER_RATES:
        p = round_to(price * factor, 1 if price * factor < 10 else 5)
        if db.val("SELECT 1 FROM price_item WHERE service_code=?", (code,), None):
            continue
        db.exec("INSERT INTO price_item(service_code,label_en,label_ur,unit,unit_price) VALUES(?,?,?,?,?)", (code, en, ur, unit, p))
        n += 1
    return n


def printer_roles(db) -> dict:
    v = db.get(K_PRINTERS)
    return v if isinstance(v, dict) else {}


def printer_for(db, colour: bool) -> str:
    r = printer_roles(db)
    return (r.get("colour") if colour else r.get("bw")) or db.get("default_printer") or ""


def is_main_pc(db) -> bool:
    """True on the shop's Main PC, on a 1-PC shop and on a PC not yet linked to a licence."""
    try:
        return int(db.get(K_PC_NO) or 0) <= 1
    except (TypeError, ValueError):
        return True


def main_pc_note(db) -> str:
    shop = db.shop()
    name = shop["name"] if shop else "the shop"
    return (f"Rates and shop settings are changed on {name} Main PC. This PC takes them from there "
            "automatically, a few minutes after each change.")
