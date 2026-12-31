"""Job workspace: every file a job makes lives here and is purged on schedule.

Layout: workspace/<YYYY-MM-DD>/token-<NNN>/<file>
Each file is registered in job_file with purge_at = created_at + purge_hours (1..72, default 24).
"""
from __future__ import annotations

import hashlib
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from .. import config
from .db import ShopDB, now_iso


def purge_hours(db: ShopDB) -> int:
    h = int(db.get("purge_hours", config.PURGE_DEFAULT_HOURS))
    return max(config.PURGE_MIN_HOURS, min(config.PURGE_MAX_HOURS, h))


def set_purge_hours(db: ShopDB, hours: int) -> int:
    """Owner may shorten or lengthen within 1..72 hours. Purge can never be switched off."""
    h = max(config.PURGE_MIN_HOURS, min(config.PURGE_MAX_HOURS, int(hours)))
    db.set("purge_hours", h)
    return h


def job_folder(db: ShopDB, job_id: int | None, root: Path | None = None) -> Path:
    root = root or config.workspace_dir()
    if job_id:
        r = db.one("SELECT day, token_no FROM job WHERE id=?", (job_id,))
        if r:
            p = root / r["day"] / f"token-{r['token_no']:03d}"
            p.mkdir(parents=True, exist_ok=True)
            return p
    p = root / datetime.now().date().isoformat() / "no-token"
    p.mkdir(parents=True, exist_ok=True)
    return p


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def register_file(db: ShopDB, job_id: int | None, path: Path, kind: str,
                  staff_id: int | None = None, created: datetime | None = None) -> int:
    created = created or datetime.now()
    purge_at = created + timedelta(hours=purge_hours(db))
    fid = db.exec("INSERT INTO job_file(job_id,kind,path,sha256,created_at,purge_at) VALUES(?,?,?,?,?,?)",
                  (job_id, kind, str(path), sha256_file(path) if path.exists() else "",
                   created.replace(microsecond=0).isoformat(sep=" "),
                   purge_at.replace(microsecond=0).isoformat(sep=" ")))
    if kind in ("id_scan", "photo", "scan"):
        db.audit("scan", staff_id, f"{kind} saved", fid)
    from . import archive  # noqa: PLC0415
    archive.copy_in(db, job_id, path, kind)
    return fid


def _shred(path: Path) -> None:
    """Overwrite then delete. SSDs may keep old blocks; this still stops casual recovery."""
    try:
        size = path.stat().st_size
        with open(path, "r+b") as f:
            f.write(os.urandom(min(size, 1 << 20)))
            if size > (1 << 20):
                f.seek(size - 1)
                f.write(b"\0")
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def purge_due(db: ShopDB, now: datetime | None = None, root: Path | None = None) -> int:
    """Delete every workspace file whose purge time has passed. Returns files purged."""
    now = now or datetime.now()
    stamp = now.replace(microsecond=0).isoformat(sep=" ")
    rows = db.q("SELECT id, path FROM job_file WHERE purged_at IS NULL AND purge_at <= ?", (stamp,))
    for r in rows:
        p = Path(r["path"])
        if p.is_file():
            _shred(p)
        db.exec("UPDATE job_file SET purged_at=? WHERE id=?", (stamp, r["id"]))
        db.audit("purge", None, "auto purge", r["id"])
    # Untracked leftovers (e.g. phone uploads never used) older than the purge window.
    root = root or config.workspace_dir()
    limit = now - timedelta(hours=purge_hours(db))
    for f in root.rglob("*"):
        if f.is_file():
            try:
                if datetime.fromtimestamp(f.stat().st_mtime) < limit:
                    _shred(f)
            except OSError:
                pass
    from ..modules.cards import cards  # noqa: PLC0415
    cards.recent(db, now)   # wedding and visiting cards kept for corrections go after the same hours
    # Remove empty folders.
    for d in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass
    return len(rows)


def purge_now_for_job(db: ShopDB, job_id: int, staff_id: int | None = None) -> int:
    from . import archive  # noqa: PLC0415
    archive.delete_now(db, job_id, staff_id)
    rows = db.q("SELECT id, path FROM job_file WHERE job_id=? AND purged_at IS NULL", (job_id,))
    for r in rows:
        p = Path(r["path"])
        if p.is_file():
            _shred(p)
        db.exec("UPDATE job_file SET purged_at=? WHERE id=?", (now_iso(), r["id"]))
        db.audit("purge", staff_id, "purged early by staff", r["id"])
    return len(rows)


def export_copy(db: ShopDB, src: Path, dest_dir: Path, staff_id: int | None, owner_ok: bool) -> Path:
    """Copy a workspace file out of the token folder. Needs owner approval; always audited."""
    if not owner_ok:
        raise PermissionError("Owner PIN needed to export outside the token folder")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    shutil.copy2(src, dest)
    db.audit("export", staff_id, f"{src.name} -> {dest_dir}")
    return dest
