"""Encrypted backups of shop.db (never the workspace: ID images are not backed up).

Key: 32 random bytes made at setup, kept in backup.key in the app folder and shown once to
the owner as a recovery code. A new PC restores with that code.
File format: b"CDBK1" + Fernet token of the SQLite file.
"""
from __future__ import annotations

import base64
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .. import config

MAGIC = b"CDBK1"


def new_key() -> bytes:
    return Fernet.generate_key()


def load_or_create_key(path: Path | None = None) -> bytes:
    path = path or config.backup_key_path()
    if path.exists():
        return path.read_bytes().strip()
    key = new_key()
    path.write_bytes(key)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


def recovery_code(key: bytes) -> str:
    """Show the key as groups of 4 for the owner to write down."""
    raw = base64.urlsafe_b64decode(key)
    b32 = base64.b32encode(raw).decode().rstrip("=")
    return "-".join(b32[i:i + 4] for i in range(0, len(b32), 4))


def key_from_recovery_code(code: str) -> bytes:
    s = code.replace("-", "").replace(" ", "").upper()
    s += "=" * (-len(s) % 8)
    raw = base64.b32decode(s)
    if len(raw) != 32:
        raise ValueError("Recovery code is not complete")
    return base64.urlsafe_b64encode(raw)


def make_backup(db_path: Path, dest_dir: Path, key: bytes, keep: int = config.BACKUPS_KEPT,
                stamp: datetime | None = None) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now()
    with tempfile.TemporaryDirectory() as td:
        snap = Path(td) / "snap.db"
        src = sqlite3.connect(str(db_path))
        dst = sqlite3.connect(str(snap))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        token = Fernet(key).encrypt(snap.read_bytes())
    out = dest_dir / f"copydesk-backup-{stamp:%Y%m%d-%H%M%S}.cdbk"
    out.write_bytes(MAGIC + token)
    prune(dest_dir, keep)
    return out


def prune(dest_dir: Path, keep: int) -> list[Path]:
    files = sorted(dest_dir.glob("copydesk-backup-*.cdbk"))
    removed = files[:-keep] if len(files) > keep else []
    for f in removed:
        f.unlink(missing_ok=True)
    return removed


def decrypt_backup(path: Path, key: bytes) -> bytes:
    data = path.read_bytes()
    if not data.startswith(MAGIC):
        raise ValueError("Not a CopyDesk backup file")
    try:
        return Fernet(key).decrypt(data[len(MAGIC):])
    except InvalidToken as e:
        raise ValueError("Wrong recovery code or damaged backup") from e


def restore_backup(path: Path, key: bytes, target_db: Path) -> None:
    raw = decrypt_backup(path, key)
    tmp = target_db.with_suffix(".restoring")
    tmp.write_bytes(raw)
    # sanity check
    c = sqlite3.connect(str(tmp))
    try:
        c.execute("SELECT count(*) FROM job").fetchone()
    finally:
        c.close()
    for ext in ("-wal", "-shm"):
        Path(str(target_db) + ext).unlink(missing_ok=True)
    os.replace(tmp, target_db)
