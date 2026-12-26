"""Payments recorded from the counter phone.

The counter phone sees every PC's tokens through the cloud. When the counter takes money for a token
that was made on this PC (or puts it on udhaar), the cloud passes the request here; this PC records it
in its own books, so cash close, reports and the ledger stay right, and tells the phone it's done.
"""
from __future__ import annotations

from ..modules.bills import counter as C

METHOD_MAP = {"card": "bank"}


def apply(db, cmd: dict) -> tuple[bool, str]:
    if cmd.get("kind") != "collect":
        return False, "Unknown request"
    day, no = str(cmd.get("day", "")), int(cmd.get("token_no") or 0)
    j = db.one("SELECT id FROM job WHERE day=? AND token_no=?", (day, no))
    if not j:
        return False, f"Token {no} of {day} is not on this PC"
    amount = float(cmd.get("amount") or 0)
    method = METHOD_MAP.get(cmd.get("method", "cash"), cmd.get("method", "cash"))
    by = str(cmd.get("by") or "counter phone")
    try:
        due = C.due(db, j["id"])
        if due <= 0:
            return False, f"Token {no} has nothing due"
        if method == "udhaar":
            name = str(cmd.get("customer") or "").strip()
            c = db.one("SELECT id FROM customer WHERE lower(display_name)=lower(?)", (name,))
            cid = c["id"] if c else C.add_customer(db, name)
            moved = C.move_to_udhaar(db, j["id"], cid, None)
            db.audit("phone_collect", None, f"token {no} udhaar {moved} for {name} by {by}")
            return True, f"Token {no}: {C.money(moved)} on {name}'s udhaar"
        amt = min(amount, due) if method != "cash" else amount
        C.take_payment(db, j["id"], amt, method, None)
        db.audit("phone_collect", None, f"token {no} {method} {amt} by {by}")
        return True, f"Token {no}: {C.money(min(amt, due))} {C.METHOD_NAMES.get(method, method)}"
    except C.CounterError as e:
        return False, str(e)


def run(db, client, device_key: str) -> list[str]:
    done = []
    got = client.call("GET", "/v1/desktop/commands", token=device_key)
    for cmd in got.get("commands", []):
        ok, msg = apply(db, cmd)
        client.call("POST", f"/v1/desktop/commands/{cmd['id']}/done", {"ok": ok, "message": msg}, token=device_key)
        done.append(msg)
    return done
