"""Daily job folders on the shop's own drive.

Every file a job makes is also kept in <shop files>/Jobs/<day>/Token NNN <customer>/, so a customer
can come back for a reprint. ID card copies there follow the published privacy policy: they are deleted
with the working copies, purge_hours after they were made (24 unless the shop changes it, 72 at most),
even when the job is kept for the customer. Other files go after other_keep_days (0 = keep until deleted)
unless the job is kept. The counter can delete a job's files at once when the customer asks.
"""
from __future__ import annotations

import re
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

from . import shopfiles
from . import workspace as ws
from .db import now_iso

K_ON = "archive_on"
K_OTHER_DAYS = "other_keep_days"
K_ID_RULE = "id_copies_within_hours"      # set once copies made under the old rule (up to 365 days, or kept) have a new time
K_ID_NOTICE = "id_copies_notice"          # how many of those there were, until the shop has been told
ID_KINDS = {"id_scan"}


def enabled(db) -> bool:
    return bool(db.get(K_ON, True))


def other_days(db) -> int:
    return max(0, min(3650, int(db.get(K_OTHER_DAYS) or 0)))


def _is_id(path: Path, kind: str) -> bool:
    """Made by the ID copy or ID batch screen."""
    return kind in ID_KINDS or path.name.lower().startswith(("id-", "id_", "cnic"))


def _may_be_id(db, job_id, kind: str) -> bool:
    """A scan or PDF on a token that also has an ID copy: treated as an ID copy unless the job is kept."""
    return bool(job_id and kind in ("pdf", "print", "scan")
                and db.val("SELECT 1 FROM job_item WHERE job_id=? AND service_code LIKE 'id_copy%'", (job_id,), None))


def _id_delete_after(db, made: datetime) -> str:
    return (made + timedelta(hours=ws.purge_hours(db))).replace(microsecond=0).isoformat(sep=" ")


def _delete_after(db, job_id, path: Path, kind: str, created_at: str) -> str | None:
    """A date and time for ID card copies, a date (or nothing) for other files."""
    made = datetime.fromisoformat(created_at)
    if _is_id(path, kind):
        return _id_delete_after(db, made)
    if job_id and db.val("SELECT keep FROM job WHERE id=?", (job_id,), 0):
        return None
    if _may_be_id(db, job_id, kind):
        return _id_delete_after(db, made)
    days = other_days(db)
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
    made = now_iso()
    db.exec("INSERT INTO archive_file(job_id, day, kind, path, created_at, delete_after) VALUES(?,?,?,?,?,?)",
            (job_id, day, kind, str(dest), made, _delete_after(db, job_id, path, kind, made)))
    return dest


def files(db, job_id: int) -> list:
    return [r for r in db.q("SELECT * FROM archive_file WHERE job_id=? AND deleted_at IS NULL ORDER BY id", (job_id,))
            if Path(r["path"]).exists()]


def keep(db, job_id: int, on: bool = True) -> None:
    """Keep this job's files for the customer (never deleted by date), or go back to the shop's rule.
    ID card copies are never kept: they go on time either way."""
    db.exec("UPDATE job SET keep=? WHERE id=?", (1 if on else 0, job_id))
    for r in db.q("SELECT id, path, kind, created_at, delete_after FROM archive_file WHERE job_id=? AND deleted_at IS NULL", (job_id,)):
        if _timed(r["delete_after"]) and _is_id(Path(r["path"]), r["kind"]):
            continue
        db.exec("UPDATE archive_file SET delete_after=? WHERE id=?",
                (_delete_after(db, job_id, Path(r["path"]), r["kind"], r["created_at"]), r["id"]))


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


def _timed(delete_after: str | None) -> bool:
    """True once a file has an ID copy's date and time (other files have only a date, or nothing)."""
    return len(delete_after or "") > 10


def _time_id_copies(db, now: datetime) -> None:
    """Give every ID copy its delete time. Catches files saved before the token got its ID copy line, and, once
    after the update, copies made under the old rule: those go purge_hours from now, so the shop can be told first."""
    first = not db.get(K_ID_RULE)
    n = 0
    for r in db.q("SELECT a.id, a.job_id, a.kind, a.path, a.created_at, COALESCE(j.keep,0) AS keep FROM archive_file a "
                  "LEFT JOIN job j ON j.id=a.job_id WHERE a.deleted_at IS NULL "
                  "AND (a.delete_after IS NULL OR length(a.delete_after) <= 10)"):
        if _is_id(Path(r["path"]), r["kind"]) or (not r["keep"] and _may_be_id(db, r["job_id"], r["kind"])):
            db.exec("UPDATE archive_file SET delete_after=? WHERE id=?",
                    (_id_delete_after(db, now if first else datetime.fromisoformat(r["created_at"])), r["id"]))
            n += 1
    if first:
        db.set(K_ID_RULE, True)
        if n:
            db.set(K_ID_NOTICE, n)
            db.audit("purge", None, f"job folders: {n} older ID card copies will be deleted within {ws.purge_hours(db)} hours")


def purge_due(db, now: datetime | None = None) -> int:
    now = now or datetime.now()
    _time_id_copies(db, now)
    n = 0
    for r in db.q("SELECT id, path FROM archive_file WHERE deleted_at IS NULL AND delete_after IS NOT NULL AND delete_after <= ?",
                  (now.replace(microsecond=0).isoformat(sep=" "),)):
        p = Path(r["path"])
        if p.anchor and not Path(p.anchor).exists():
            continue  # the drive is not connected: try again on the next run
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
        db.audit("purge", None, f"job folders: {n} files past their time")
    return n
