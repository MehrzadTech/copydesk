"""Machine code: a short code built from hashed hardware IDs. Nothing personal is shown."""
from __future__ import annotations

import base64
import hashlib
import platform
import subprocess
import sys
import uuid
from functools import lru_cache
from pathlib import Path


def _run(cmd: list[str]) -> str:
    try:
        flags = 0x08000000 if sys.platform.startswith("win") else 0  # CREATE_NO_WINDOW
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=8, creationflags=flags)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _windows_ids() -> list[str]:
    ps = ("$b=(Get-CimInstance Win32_BaseBoard).SerialNumber;"
          "$u=(Get-CimInstance Win32_ComputerSystemProduct).UUID;"
          "$d=(Get-CimInstance Win32_DiskDrive | Where-Object {$_.Index -eq 0}).SerialNumber;"
          "Write-Output \"$b|$u|$d\"")
    out = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
    ids = [x.strip() for x in out.split("|") if x.strip() and x.strip().lower() not in
           ("to be filled by o.e.m.", "default string", "none", "0")]
    try:
        import winreg  # noqa: PLC0415
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as k:
            ids.append(winreg.QueryValueEx(k, "MachineGuid")[0])
    except OSError:
        pass
    return ids


def _other_ids() -> list[str]:
    ids = []
    for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            ids.append(Path(p).read_text().strip())
            break
        except OSError:
            continue
    if sys.platform == "darwin":
        ids.append(_run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"])[-200:])
    return ids


@lru_cache(maxsize=1)
def hardware_ids() -> tuple[str, ...]:
    ids = _windows_ids() if sys.platform.startswith("win") else _other_ids()
    if not ids:
        ids = [hex(uuid.getnode()), platform.node()]
    return tuple(ids)


def code_from_ids(ids: tuple[str, ...] | list[str]) -> str:
    digest = hashlib.sha256(("copydesk-v1|" + "|".join(ids)).encode()).digest()
    b32 = base64.b32encode(digest[:10]).decode()  # 16 characters
    return "-".join(b32[i:i + 4] for i in range(0, 16, 4))


def machine_code() -> str:
    return code_from_ids(hardware_ids())
