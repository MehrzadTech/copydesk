"""Print inbox source: files that customers send to WhatsApp Desktop, USB drives or a hot folder.

Polling keeps this simple and reliable on network/USB paths; watchdog, when installed, only
triggers an earlier rescan.
"""
from __future__ import annotations

import os
import string
import sys
import time
from dataclasses import dataclass
from pathlib import Path

PRINTABLE = {".pdf", ".jpg", ".jpeg", ".png", ".bmp", ".webp", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".txt"}
IGNORE_PREFIX = ("~$", ".", "Thumbs.db")


@dataclass
class InboxFile:
    path: Path
    size: int
    mtime: float
    pages: int | None  # None = unknown (Office files): operator enters it

    @property
    def kind(self) -> str:
        ext = self.path.suffix.lower()
        if ext == ".pdf":
            return "PDF"
        if ext in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
            return "Image"
        if ext in (".docx", ".doc"):
            return "Word"
        if ext in (".xlsx", ".xls"):
            return "Excel"
        if ext == ".pptx":
            return "PowerPoint"
        return ext.lstrip(".").upper()


def page_count(path: Path) -> int | None:
    ext = path.suffix.lower()
    if ext in (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".txt"):
        return 1
    if ext == ".pdf":
        try:
            from pypdf import PdfReader  # noqa: PLC0415
            return len(PdfReader(str(path)).pages)
        except Exception:  # noqa: BLE001  (damaged or password-protected PDF)
            return None
    return None


def scan_folders(folders: list[str], since: float, recursive: bool = False, limit: int = 300) -> list[InboxFile]:
    """Printable files changed after `since` (epoch seconds), newest first."""
    out: list[InboxFile] = []
    now = time.time()
    for folder in folders:
        root = Path(folder)
        if not root.is_dir():
            continue
        it = root.rglob("*") if recursive else root.iterdir()
        try:
            for p in it:
                if not p.is_file() or p.name.startswith(IGNORE_PREFIX) or p.suffix.lower() not in PRINTABLE:
                    continue
                st = p.stat()
                if st.st_mtime < since or now - st.st_mtime < 1.5:  # skip files still being written
                    continue
                out.append(InboxFile(p, st.st_size, st.st_mtime, None))
        except OSError:
            continue
    out.sort(key=lambda f: f.mtime, reverse=True)
    out = out[:limit]
    for f in out:
        f.pages = page_count(f.path)
    return out


def removable_drives() -> list[str]:
    """USB drives on Windows (drive type 2)."""
    if not sys.platform.startswith("win"):
        return []
    try:
        import ctypes  # noqa: PLC0415
        drives = []
        mask = ctypes.windll.kernel32.GetLogicalDrives()  # type: ignore[attr-defined]
        for i, letter in enumerate(string.ascii_uppercase):
            if mask & (1 << i):
                root = f"{letter}:\\"
                if ctypes.windll.kernel32.GetDriveTypeW(root) == 2 and os.path.exists(root):  # type: ignore[attr-defined]
                    drives.append(root)
        return drives
    except Exception:  # noqa: BLE001
        return []


def group_by_arrival(files: list[InboxFile], gap_s: int = 120) -> list[list[InboxFile]]:
    """Files that arrived close together usually belong to one customer."""
    groups: list[list[InboxFile]] = []
    for f in sorted(files, key=lambda x: x.mtime):
        if groups and f.mtime - groups[-1][-1].mtime <= gap_s:
            groups[-1].append(f)
        else:
            groups.append([f])
    return list(reversed(groups))
