"""Paths and constants for CopyDesk desktop.

The app keeps all shop data in one per-user folder:
    Windows: %LOCALAPPDATA%\\CopyDesk
    other:   ~/.copydesk
Set COPYDESK_HOME to use another folder (tests and demos do this).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "CopyDesk"
APP_VERSION = "0.6.0"
PUBLISHER = "Mehrzad Technologies"
NOT_AFFILIATED = "CopyDesk is not affiliated with any government body."

IS_WINDOWS = sys.platform.startswith("win")

# A4 and card sizes in millimetres
A4_W_MM = 210.0
A4_H_MM = 297.0
LEGAL_W_MM = 215.9
LEGAL_H_MM = 355.6
ID1_W_MM = 85.6
ID1_H_MM = 54.0

# Privacy: auto-purge of the job workspace
PURGE_DEFAULT_HOURS = 24
PURGE_MIN_HOURS = 1
PURGE_MAX_HOURS = 72
PURGE_INTERVAL_MS = 5 * 60 * 1000

# Licence rules
GRACE_DAYS_DEFAULT = 3
CLOCK_TOLERANCE_DAYS = 2
CLOCK_TOLERANCE_HOURS = 6   # the PC clock may run this far behind the newest time seen
OFFLINE_WARN_DAYS = 7       # warn this many days before an online check is due

BACKUPS_KEPT = 14
PHONE_SERVER_PORT = 8765

# CopyDesk cloud (licence check-in and the owner's daily totals). Used only when online.
CLOUD_URL = "https://copydesk-api.mehrzad.pk"
CLOUD_SYNC_INTERVAL_MS = 60 * 1000  # only changed jobs go up; the check-in itself stays every 3 hours


def cloud_url() -> str:
    return os.environ.get("COPYDESK_CLOUD_URL", CLOUD_URL)


def bundle_root() -> Path:
    """Folder that holds app/, assets/ (the desktop folder, or PyInstaller's temp dir)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def assets_dir() -> Path:
    return bundle_root() / "assets"


def shared_dir() -> Path:
    """shared/ from the monorepo when running from source, bundled copy when frozen."""
    frozen = bundle_root() / "shared"
    if frozen.exists():
        return frozen
    return bundle_root().parent / "shared"


def data_dir() -> Path:
    env = os.environ.get("COPYDESK_HOME")
    if env:
        base = Path(env)
    elif IS_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
    else:
        base = Path.home() / ".copydesk"
    base.mkdir(parents=True, exist_ok=True)
    return base


def shop_db_path() -> Path:
    return data_dir() / "shop.db"


def catalog_db_path() -> Path:
    return data_dir() / "catalog.db"


def workspace_dir() -> Path:
    p = data_dir() / "workspace"
    p.mkdir(parents=True, exist_ok=True)
    return p


def phone_docs_dir() -> Path:
    """Files the CopyDesk phone app sends (PDF, Word, pictures from WhatsApp). Purged like the workspace."""
    p = workspace_dir() / "_from_phone"
    p.mkdir(parents=True, exist_ok=True)
    return p


def bluetooth_dirs() -> list[Path]:
    """Where Windows' "Receive files over Bluetooth" saves (it asks; these are its usual places)."""
    home = Path.home()
    out = [home / "Documents" / "Bluetooth Exchange Folder", home / "Documents", home / "Downloads"]
    one = os.environ.get("OneDrive")
    if one:
        out.append(Path(one) / "Documents")
    return out


def backups_dir() -> Path:
    p = data_dir() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def licence_path() -> Path:
    return data_dir() / "licence.mzl"


def backup_key_path() -> Path:
    return data_dir() / "backup.key"


def default_watch_folders() -> list[str]:
    """Where WhatsApp Desktop and browsers usually save customers' files."""
    home = Path.home()
    cands = [home / "Downloads", home / "Documents" / "WhatsApp", home / "Downloads" / "WhatsApp"]
    return [str(p) for p in cands if p.exists()][:2]
