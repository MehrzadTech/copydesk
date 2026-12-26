"""Customer forms service: details a customer agrees to have kept on this PC so the next form is faster.

Off until the owner switches it on in Settings. Every profile needs the customer's OK, recorded with who
took it. Profiles stay on this PC only: they are not sent to the cloud, to the owner's phone, or to the
shop's other PCs, and they are deleted after 90 days without use.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

K_ENABLED = "customer_forms_enabled"
KEEP_DAYS = 90
FIELDS = [("name", "Name"), ("father_name", "Father / husband name"), ("cnic", "CNIC number"), ("phone", "Mobile"),
          ("dob", "Date of birth"), ("address", "Address"), ("qualification", "Qualification"), ("email", "Email")]


class ProfileError(Exception):
    pass


def enabled(db) -> bool:
    return bool(db.get(K_ENABLED, False))


def _now() -> str:
    from ..storage.db import now_iso  # noqa: PLC0415  (same format as job.created_at)
    return now_iso()


def clean_cnic(v: str) -> str:
    d = re.sub(r"\D", "", v or "")
    if not d:
        return ""
    if len(d) != 13:
        raise ProfileError("A CNIC number has 13 digits.")
    return f"{d[:5]}-{d[5:12]}-{d[12]}"


def masked(cnic: str) -> str:
    return (cnic[:5] + "-*******-" + cnic[-1]) if len(cnic) == 15 else cnic


def purge_old(db) -> int:
    cut = (datetime.now() - timedelta(days=KEEP_DAYS)).replace(microsecond=0).isoformat(sep=" ")
    n = db.val("SELECT COUNT(*) FROM customer_profile WHERE last_used < ?", (cut,), 0) or 0
    if n:
        db.exec("DELETE FROM customer_profile WHERE last_used < ?", (cut,))
    return int(n)


def search(db, text: str = "") -> list:
    purge_old(db)
    t = f"%{(text or '').strip()}%"
    return db.q("SELECT * FROM customer_profile WHERE name LIKE ? OR phone LIKE ? OR cnic LIKE ? ORDER BY last_used DESC LIMIT 200", (t, t, t))


def save(db, values: dict, consent: bool, staff_id: int | None, profile_id: int | None = None) -> int:
    if not enabled(db):
        raise ProfileError("The customer forms service is off. The owner can switch it on in Settings.")
    if not consent:
        raise ProfileError("Ask the customer first: tick that they agreed to keep their details on this PC.")
    v = {k: str(values.get(k, "") or "").strip()[:200] for k, _ in FIELDS}
    if not v["name"]:
        raise ProfileError("Type the customer's name.")
    v["cnic"] = clean_cnic(v["cnic"])
    t = _now()
    if profile_id:
        db.exec("UPDATE customer_profile SET name=?, father_name=?, cnic=?, phone=?, dob=?, address=?, qualification=?, email=?, "
                "consent_at=?, consent_by=?, last_used=? WHERE id=?",
                (*[v[k] for k, _ in FIELDS], t, staff_id, t, profile_id))
        db.audit("customer_profile", staff_id, f"updated profile {profile_id}")
        return profile_id
    pid = db.exec("INSERT INTO customer_profile(name, father_name, cnic, phone, dob, address, qualification, email, consent_at, consent_by, last_used, created_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (*[v[k] for k, _ in FIELDS], t, staff_id, t, t))
    db.audit("customer_profile", staff_id, f"saved profile {pid} with the customer's OK")
    return pid


def touch(db, profile_id: int) -> None:
    db.exec("UPDATE customer_profile SET last_used=? WHERE id=?", (_now(), profile_id))


def delete(db, profile_id: int, staff_id: int | None) -> None:
    db.exec("DELETE FROM customer_profile WHERE id=?", (profile_id,))
    db.audit("customer_profile", staff_id, f"deleted profile {profile_id}")


def delete_all(db, staff_id: int | None) -> int:
    n = int(db.val("SELECT COUNT(*) FROM customer_profile", (), 0) or 0)
    db.exec("DELETE FROM customer_profile")
    db.audit("customer_profile", staff_id, f"deleted all {n} profiles")
    return n
