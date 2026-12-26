"""Crash reports, feedback and the desktop update check.

Crash reports: any unexpected error is written to data_dir/crashes and sent to Mehrzad Technologies at
the next online moment, with the app version, Windows version and the error's traceback. Paths under the
user's folder are shortened and nothing from the shop's database (customers, jobs, scans) is included.

Updates: the admin publishes a version, an https installer link and its SHA-256 on /admin. The PC offers
it; the download is checked against the SHA-256 before the installer runs.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
import threading
import time
import traceback
import urllib.request
from pathlib import Path

from . import config

_installed = False


def crash_dir() -> Path:
    p = config.data_dir() / "crashes"
    p.mkdir(parents=True, exist_ok=True)
    return p


def os_name() -> str:
    try:
        return f"{platform.system()} {platform.release()} ({platform.version()[:20]})"
    except Exception:  # noqa: BLE001
        return sys.platform


def _scrub(text: str) -> str:
    home = str(Path.home())
    text = text.replace(home, "~")
    # 13-digit numbers that look like CNICs and phone numbers never leave the PC
    text = re.sub(r"\b\d{5}-?\d{7}-?\d\b", "[number]", text)
    text = re.sub(r"\b(?:\+?92|0)3\d{2}[- ]?\d{7}\b", "[phone]", text)
    return text[-7000:]


def record_crash(exc_type, exc, tb) -> Path | None:
    try:
        detail = _scrub("".join(traceback.format_exception(exc_type, exc, tb)))
        rep = {"message": _scrub(f"{exc_type.__name__}: {exc}")[:300], "detail": detail, "app_version": config.APP_VERSION,
               "os": os_name(), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        p = crash_dir() / f"crash-{int(time.time() * 1000)}.json"
        p.write_text(json.dumps(rep), encoding="utf-8")
        return p
    except Exception:  # noqa: BLE001  (a crash while recording a crash must not hide the first one)
        return None


def install_crash_handler() -> None:
    global _installed
    if _installed:
        return
    _installed = True
    prev = sys.excepthook

    def hook(t, e, tb):
        record_crash(t, e, tb)
        prev(t, e, tb)
    sys.excepthook = hook

    def thook(args):
        if args.exc_type is not SystemExit:
            record_crash(args.exc_type, args.exc_value, args.exc_traceback)
    threading.excepthook = thook


def _post(path: str, body: dict, device_key: str | None = None, timeout: float = 20) -> dict:
    req = urllib.request.Request(config.cloud_url().rstrip("/") + path, data=json.dumps(body).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", f"CopyDesk-Desktop/{config.APP_VERSION}")
    if device_key:
        req.add_header("Authorization", "Bearer " + device_key)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8") or "{}")


def send_pending_crashes(device_key: str | None = None, limit: int = 5) -> int:
    """Sends saved crash reports; each is deleted once the server has it. Returns how many went."""
    sent = 0
    for p in sorted(crash_dir().glob("crash-*.json"))[:limit]:
        try:
            rep = json.loads(p.read_text(encoding="utf-8"))
            _post("/v1/reports/crash", {**rep, "app": "desktop"}, device_key)
            p.unlink(missing_ok=True)
            sent += 1
        except (OSError, ValueError):
            break
    return sent


def send_feedback(message: str, contact: str = "", screenshot_jpeg: bytes | None = None, device_key: str | None = None) -> str:
    import base64  # noqa: PLC0415
    body = {"message": message.strip()[:2000], "contact": contact.strip()[:80], "app": "desktop", "app_version": config.APP_VERSION, "os": os_name()}
    if screenshot_jpeg:
        body["screenshot"] = base64.b64encode(screenshot_jpeg).decode("ascii")
    return _post("/v1/reports/feedback", body, device_key, timeout=60).get("message", "Sent.")


# ---------------------------------------------------------------- updates

def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "0")[:3])


def check_update() -> dict | None:
    """The published release if it is newer than this app, else None."""
    req = urllib.request.Request(config.cloud_url().rstrip("/") + "/v1/app/latest", headers={"User-Agent": f"CopyDesk-Desktop/{config.APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=15) as r:
        d = json.loads(r.read().decode("utf-8") or "{}").get("desktop")
    if d and _ver(d.get("version", "")) > _ver(config.APP_VERSION) and str(d.get("url", "")).startswith("https://"):
        return d
    return None


class UpdateError(Exception):
    pass


def download_update(rel: dict, progress=None) -> Path:
    """Downloads the installer and checks its SHA-256 against what the admin published."""
    dest = config.data_dir() / "updates" / f"CopyDesk-Setup-{rel['version']}.exe"
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    req = urllib.request.Request(rel["url"], headers={"User-Agent": f"CopyDesk-Desktop/{config.APP_VERSION}"})
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            got += len(chunk)
            if progress:
                progress(got, total)
    if h.hexdigest() != str(rel.get("sha256", "")).lower():
        tmp.unlink(missing_ok=True)
        raise UpdateError("The downloaded installer doesn't match the published check (SHA-256), so it was not run. Try again later.")
    tmp.replace(dest)
    return dest


def run_installer(path: Path) -> None:
    import subprocess  # noqa: PLC0415
    if sys.platform != "win32":
        raise UpdateError("Updates install on Windows.")
    subprocess.Popen([str(path), "/SILENT", "/CLOSEAPPLICATIONS"], close_fds=True)
