"""Where the shop's own files live: the daily job folders and the shop's own templates.

Not on C: if the PC has another fixed drive (D:, E:…), CopyDesk uses <drive>:\\CopyDesk. A PC with only C:
uses the Desktop (CopyDesk Shop Files). The owner can pick another folder in Settings > Privacy.
"""
from __future__ import annotations

import os
import string
from pathlib import Path

from .. import config

K_ROOT = "shop_files_root"


def _fixed_drives() -> list[str]:
    if not config.IS_WINDOWS:
        return []
    try:
        import ctypes  # noqa: PLC0415
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        out = []
        for i, letter in enumerate(string.ascii_uppercase):
            if mask & (1 << i):
                root = f"{letter}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(root) == 3:  # DRIVE_FIXED
                    out.append(letter)
        return out
    except Exception:  # noqa: BLE001
        return []


def default_root() -> Path:
    system = (os.environ.get("SystemDrive", "C:")[:1] or "C").upper()
    for letter in _fixed_drives():
        if letter != system:
            return Path(f"{letter}:\\CopyDesk")
    if config.IS_WINDOWS:
        desk = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
        return desk / "CopyDesk Shop Files"
    return config.data_dir() / "Shop Files"


def root(db=None) -> Path:
    p = Path(db.get(K_ROOT)) if db is not None and db.get(K_ROOT) else default_root()
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        p = config.data_dir() / "Shop Files"
        p.mkdir(parents=True, exist_ok=True)
    return p


def jobs_dir(db, day: str) -> Path:
    p = root(db) / "Jobs" / day
    p.mkdir(parents=True, exist_ok=True)
    return p


def my_templates_dir(db) -> Path:
    p = root(db) / "My templates"
    p.mkdir(parents=True, exist_ok=True)
    return p
