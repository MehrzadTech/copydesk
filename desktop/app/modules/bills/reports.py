"""Printable PDFs: job ticket (A6), customer statement (A4) and cash-close summary (A4)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from reportlab.lib.pagesizes import A4, A6
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from ...storage.db import ShopDB
from . import counter as C

CONSENT = ("Copied today: {kinds}. ID card copies are deleted from this PC within {hours} hours. "
           "We keep your ID number only if you agree.")


def _wrap(c: canvas.Canvas, text: str, x: float, y: float, width: float, font="Helvetica", size=7.5,
          leading=9.5) -> float:
    words, line = text.split(), ""
    c.setFont(font, size)
    for w in words:
        t = (line + " " + w).strip()
        if c.stringWidth(t, font, size) > width and line:
            c.drawString(x, y, line)
            y -= leading
            line = w
        else:
            line = t
    if line:
        c.drawString(x, y, line)
        y -= leading
    return y


def ticket_pdf(db: ShopDB, job_id: int, out: Path, purge_hours: int = 24) -> Path:
    shop = db.shop()
    j = C.job(db, job_id)
    its = C.items(db, job_id)
    W, H = A6
    c = canvas.Canvas(str(out), pagesize=A6)
    y = H - 12 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(W / 2, y, shop["name"] if shop else "CopyDesk")
    y -= 5 * mm
    c.setFont("Helvetica", 8)
    if shop and shop["city"]:
        c.drawCentredString(W / 2, y, shop["city"])
        y -= 5 * mm
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(W / 2, y - 4 * mm, f"Token {j['token_no']}")
    y -= 11 * mm
    c.setFont("Helvetica", 8)
    c.drawString(8 * mm, y, f"{j['day']}  {j['created_at'][11:16]}")
    if j["customer_name"]:
        c.drawRightString(W - 8 * mm, y, j["customer_name"])
    y -= 4 * mm
    c.line(8 * mm, y, W - 8 * mm, y)
    y -= 5 * mm
    for it in its:
        c.drawString(8 * mm, y, f"{it['label'][:34]}")
        c.drawRightString(W - 30 * mm, y, f"{it['qty']:g} x {it['unit_price']:g}")
        c.drawRightString(W - 8 * mm, y, f"{it['line_total']:,.0f}")
        y -= 4.5 * mm
        if y < 40 * mm:
            c.showPage()
            y = H - 12 * mm
            c.setFont("Helvetica", 8)
    c.line(8 * mm, y, W - 8 * mm, y)
    y -= 5 * mm
    ud = C.udhaar_for_job(db, job_id)
    for label, val, bold in (("Total", j["total"], True), ("Paid", j["paid"], False),
                             ("Udhaar", ud, False), ("Due", C.due(db, job_id), True)):
        if label == "Udhaar" and not ud:
            continue
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 9)
        c.drawString(8 * mm, y, label)
        c.drawRightString(W - 8 * mm, y, C.money(float(val)))
        y -= 5 * mm
    y -= 2 * mm
    kinds = ", ".join(C.ticket_kinds(db, job_id)) or "nothing"
    y = _wrap(c, CONSENT.format(kinds=kinds, hours=purge_hours), 8 * mm, y, W - 16 * mm)
    c.setFont("Helvetica-Oblique", 6.5)
    c.drawCentredString(W / 2, 8 * mm, "CopyDesk by Mehrzad Technologies")
    c.save()
    db.exec("UPDATE job SET consent_shown=1 WHERE id=?", (job_id,))
    return out


def statement_pdf(db: ShopDB, customer_id: int, out: Path, start: str | None = None, end: str | None = None) -> Path:
    shop = db.shop()
    cust = db.one("SELECT * FROM customer WHERE id=?", (customer_id,))
    opening, rows, closing = C.statement(db, customer_id, start, end)
    W, H = A4
    c = canvas.Canvas(str(out), pagesize=A4)

    def header(y):
        c.setFont("Helvetica-Bold", 15)
        c.drawString(18 * mm, y, shop["name"] if shop else "CopyDesk")
        c.setFont("Helvetica", 9)
        c.drawRightString(W - 18 * mm, y, f"Printed {datetime.now():%d %b %Y %H:%M}")
        y -= 8 * mm
        c.setFont("Helvetica-Bold", 12)
        c.drawString(18 * mm, y, f"Account statement: {cust['display_name']}")
        y -= 5 * mm
        c.setFont("Helvetica", 9)
        rng = f"{start or 'start'} to {end or 'today'}"
        c.drawString(18 * mm, y, f"Period: {rng}    Phone: {cust['phone'] or '-'}")
        y -= 8 * mm
        c.setFont("Helvetica-Bold", 9)
        for x, t in ((18, "Date"), (48, "Details"), (120, "Udhaar"), (148, "Paid"), (176, "Balance")):
            c.drawString(x * mm, y, t)
        y -= 2.5 * mm
        c.line(18 * mm, y, W - 18 * mm, y)
        return y - 5 * mm

    y = header(H - 20 * mm)
    c.setFont("Helvetica", 9)
    c.drawString(48 * mm, y, "Opening balance")
    c.drawRightString(192 * mm, y, f"{opening:,.0f}")
    y -= 5.5 * mm
    for r in rows:
        if y < 25 * mm:
            c.showPage()
            y = header(H - 20 * mm)
            c.setFont("Helvetica", 9)
        c.drawString(18 * mm, y, r["created_at"][:10])
        detail = (r["note"] or r["type"]).strip()
        if r["type"] == "payment":
            detail = f"Payment ({C.METHOD_NAMES.get(r['method'], r['method'])}) {r['note']}".strip()
        c.drawString(48 * mm, y, detail[:42])
        amt = float(r["amount"])
        if r["type"] == "payment":
            c.drawRightString(162 * mm, y, f"{amt:,.0f}")
        else:
            c.drawRightString(134 * mm, y, f"{amt:,.0f}")
        c.drawRightString(192 * mm, y, f"{r['running']:,.0f}")
        y -= 5.5 * mm
    c.line(18 * mm, y + 2 * mm, W - 18 * mm, y + 2 * mm)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(48 * mm, y - 3 * mm, "Balance due")
    c.drawRightString(192 * mm, y - 3 * mm, C.money(closing))
    c.save()
    return out


def cash_close_pdf(db: ShopDB, s: C.DaySummary, out: Path, closed_by: str = "") -> Path:
    shop = db.shop()
    W, H = A4
    c = canvas.Canvas(str(out), pagesize=A4)
    y = H - 22 * mm
    c.setFont("Helvetica-Bold", 16)
    c.drawString(20 * mm, y, f"Cash close: {s.day}")
    c.setFont("Helvetica", 10)
    c.drawRightString(W - 20 * mm, y, shop["name"] if shop else "")
    y -= 12 * mm
    lines = [
        ("Tokens", f"{s.jobs} ({s.delivered} delivered)"),
        ("Work billed", C.money(s.billed)),
        ("Opening cash", C.money(s.opening)),
        ("Cash received", C.money(s.cash_in)),
        ("Cash paid out", C.money(s.cash_out)),
        ("Expected cash in drawer", C.money(s.expected)),
        ("Counted cash", C.money(s.counted)),
        ("Difference", C.money(s.counted - s.expected)),
        ("Digital payments", C.money(s.digital_in)),
    ]
    for m, v in sorted(s.digital_by_method.items()):
        lines.append((f"   {C.METHOD_NAMES.get(m, m)}", C.money(v)))
    lines += [("New udhaar given", C.money(s.new_udhaar)), ("Udhaar received", C.money(s.udhaar_received))]
    for label, v in lines:
        c.setFont("Helvetica-Bold" if label in ("Expected cash in drawer", "Difference") else "Helvetica", 11)
        c.drawString(20 * mm, y, label)
        c.drawRightString(W - 20 * mm, y, v)
        y -= 8 * mm
    y -= 6 * mm
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, y, f"Closed by {closed_by} at {datetime.now():%H:%M}. Backup started after close.")
    c.save()
    return out
