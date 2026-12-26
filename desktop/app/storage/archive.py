"""Daily job folders on the shop's own drive.

Every file a job makes is also kept in <shop files>/Jobs/<day>/Token NNN <customer>/, so a customer
can come back for a reprint. ID card copies there are deleted after id_keep_days (30 unless the shop
changes it), other files after other_keep_days (0 = keep until deleted), unless the job is kept for
the customer. The counter can delete a job's files at once when the customer asks.
The working copies in the CopyDesk workspace are still deleted within hours, as before.
"""
from __future__ import annotations

import re
import shutil
from datetime import date, timedelta
from pathlib import Path

from . import shopfiles
from .db import now_iso

K_ON = "archive_on"
K_ID_DAYS = "id_keep_days"
K_OTHER_DAYS = "other_keep_days"
ID_KINDS = {"id_scan"}


def enabled(db) -> bool:
    return bool(db.get(K_ON, True))


def id_days(db) -> int:
    return max(1, min(365, int(db.get(K_ID_DAYS) or 30)))


def other_days(db) -> int:
    return max(0, min(3650, int(db.get(K_OTHER_DAYS) or 0)))


def _is_id(db, job_id, path: Path, kind: str) -> bool:
    if kind in ID_KINDS or path.name.lower().startswith(("id-", "id_", "cnic")):
        return True
    return bool(job_id and db.val("SELECT 1 FROM job_item WHERE job_id=? AND service_code LIKE 'id_copy%'", (job_id,), None)
                and kind in ("pdf", "print", "scan"))


def _delete_after(db, job_id, path: Path, kind: str) -> str | None:
    if job_id and db.val("SELECT keep FROM job WHERE id=?", (job_id,), 0):
        return None
    days = id_days(db) if _is_id(db, job_id, path, kind) else other_days(db)
    return (date.today() + timedelta(days=days)).isoformat() if days else None


def job_dir(db, job_id: int | None) -> Path:
    if not job_id:
        return shopfiles.jobs_dir(db, date.today().isoformat()) / "No token"
    j = db.one("SELECT j.day, j.token_no, c.display_name FROM job j LEFT JOIN customer c ON c.id=j.customer_id WHERE j.id=?", (job_id,))
    name = re.sub(r"[^\w\- ]+", "", (j["display_name"] or "")).strip()[:40] if j else ""
    p = shopfiles.jobs_dir(db, j["day"]) / (f"Token {j['token_no']:03d}" + (f" {name}" if name else ""))
    p.mkdir(parents=True, exist_ok=True)
    return p


def copy_in(db, job_id: int | None, path: Path, kind: str) -> Path | None:
    if not enabled(db) or not path.is_file():
        return None
    folder = job_dir(db, job_id)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / path.name
    n = 1
    while dest.exists():
        dest = folder / f"{path.stem} ({n}){path.suffix}"
        n += 1
    try:
        shutil.copy2(path, dest)
    except OSError:
        return None
    day = db.val("SELECT day FROM job WHERE id=?", (job_id,), date.today().isoformat()) if job_id else date.today().isoformat()
    db.exec("INSERT INTO archive_file(job_id, day, kind, path, created_at, delete_after) VALUES(?,?,?,?,?,?)",
            (job_id, day, kind, str(dest), now_iso(), _delete_after(db, job_id, path, kind)))
    return dest


def files(db, job_id: int) -> list:
    return [r for r in db.q("SELECT * FROM archive_file WHERE job_id=? AND deleted_at IS NULL ORDER BY id", (job_id,))
            if Path(r["path"]).exists()]


def keep(db, job_id: int, on: bool = True) -> None:
    """Keep this job's files for the customer (never deleted by date), or go back to the shop's rule."""
    db.exec("UPDATE job SET keep=? WHERE id=?", (1 if on else 0, job_id))
    for r in db.q("SELECT id, path, kind FROM archive_file WHERE job_id=? AND deleted_at IS NULL", (job_id,)):
        db.exec("UPDATE archive_file SET delete_after=? WHERE id=?", (_delete_after(db, job_id, Path(r["path"]), r["kind"]), r["id"]))


def delete_now(db, job_id: int, staff_id=None) -> int:
    n = 0
    for r in db.q("SELECT id, path FROM archive_file WHERE job_id=? AND deleted_at IS NULL", (job_id,)):
        p = Path(r["path"])
        try:
            p.unlink(missing_ok=True)
        except OSError:
            continue
        db.exec("UPDATE archive_file SET deleted_at=? WHERE id=?", (now_iso(), r["id"]))
        n += 1
        try:
            p.parent.rmdir()
        except OSError:
            pass
    if n:
        db.audit("purge", staff_id, f"job folder deleted on request ({n} files)")
    return n


def purge_due(db, today: date | None = None) -> int:
    today = (today or date.today()).isoformat()
    n = 0
    for r in db.q("SELECT a.id, a.path FROM archive_file a LEFT JOIN job j ON j.id=a.job_id WHERE a.deleted_at IS NULL "
                  "AND a.delete_after IS NOT NULL AND a.delete_after <= ? AND COALESCE(j.keep,0)=0", (today,)):
        try:
            Path(r["path"]).unlink(missing_ok=True)
        except OSError:
            continue
        db.exec("UPDATE archive_file SET deleted_at=? WHERE id=?", (now_iso(), r["id"]))
        n += 1
    if n:
        db.audit("purge", None, f"job folders: {n} files past their date")
    return n
