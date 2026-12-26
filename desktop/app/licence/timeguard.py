"""Licence safety against a PC clock set back, and a limit on time without an online check.

CopyDesk works offline, so it can't simply ask the internet for the date. Instead it keeps the newest
time it has ever seen and refuses to run new jobs when the PC clock is set earlier than that. That
time comes from four places, and the newest one wins:

1. the server's time, signed by Mehrzad Technologies at every online check-in (a "time ticket");
   it can't be made or moved forward without the private key, which never leaves the server;
2. a sealed copy in the shop database;
3. a sealed copy in a second file outside the CopyDesk data folder (and in the Windows registry);
4. the newest entry in the shop's own activity log.

The sealed copies carry a check value tied to this PC's machine code, so an edited copy is noticed.
Deleting them all only removes the local copies: the signed ticket and the shop's own records remain,
and a cloud licence also needs one online check at least every `max_offline_days` (30) days, counted
from the newest server time this PC holds.

What an offline user can still do is described in docs/LICENCE_SAFETY.md.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .. import config

K_ANCHOR = "time_anchor"
K_TICKET = "time_ticket"
PKT = timezone(timedelta(hours=5))
REG_PATH = r"Software\Mehrzad Technologies\CopyDesk"


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_utc(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:  # local wall-clock time from the shop's own records
        d = d.astimezone()
    return d.astimezone(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def second_paths() -> list[Path]:
    """Where the second sealed copy lives: outside the CopyDesk data folder."""
    env = os.environ.get("COPYDESK_HOME")
    if env:
        return [Path(env).parent / ".copydesk-state"]
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return [base / "Mehrzad Technologies" / "CopyDesk" / "state.dat"]
    return [Path.home() / ".config" / "copydesk" / "state.dat"]


@dataclass
class TimeCheck:
    ok: bool
    state: str = "ok"            # ok, clock, tampered, offline
    message: str = ""
    floor: datetime | None = None
    last_online: datetime | None = None
    offline_days: int = 0
    days_left: int | None = None  # days left before an online check is needed


class TimeGuard:
    def __init__(self, db, machine: str, keys: dict[str, Ed25519PublicKey], paths: list[Path] | None = None,
                 use_registry: bool | None = None):
        self.db = db
        self.machine = machine
        self.keys = keys
        self.paths = paths if paths is not None else second_paths()
        self.use_registry = sys.platform.startswith("win") and not os.environ.get("COPYDESK_HOME") \
            if use_registry is None else use_registry
        self._key = hashlib.sha256(("copydesk-anchor-v1|" + machine.replace("-", "").upper()).encode()).digest()

    # ---------------------------------------------------------------- sealing
    def _seal(self, d: datetime) -> str:
        t = _iso(d)
        mac = hmac.new(self._key, t.encode(), hashlib.sha256).hexdigest()[:32]
        return json.dumps({"t": t, "m": mac}, separators=(",", ":"))

    def _open(self, raw) -> tuple[datetime | None, bool]:
        """Returns (time, tampered)."""
        if raw in (None, ""):
            return None, False
        try:
            v = json.loads(raw) if isinstance(raw, str) else raw
            t, mac = str(v["t"]), str(v["m"])
        except (ValueError, KeyError, TypeError):
            return None, True
        want = hmac.new(self._key, t.encode(), hashlib.sha256).hexdigest()[:32]
        if not hmac.compare_digest(want, mac):
            return None, True
        return parse_utc(t), False

    def _reg_read(self) -> str | None:
        if not self.use_registry:
            return None
        try:
            import winreg  # noqa: PLC0415
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
                return winreg.QueryValueEx(k, "t")[0]
        except OSError:
            return None

    def _reg_write(self, value: str) -> None:
        if not self.use_registry:
            return
        try:
            import winreg  # noqa: PLC0415
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as k:
                winreg.SetValueEx(k, "t", 0, winreg.REG_SZ, value)
        except OSError:
            pass

    # ---------------------------------------------------------------- the signed server time
    def verify_ticket(self, ticket) -> datetime | None:
        if not isinstance(ticket, dict):
            return None
        body, sig = ticket.get("body"), ticket.get("signature")
        if not isinstance(body, dict) or not sig or body.get("kind") != "time":
            return None
        if str(body.get("machine_fingerprint", "")).replace("-", "").upper() != self.machine.replace("-", "").upper():
            return None
        key = self.keys.get(str(body.get("issuer_key_id", "")))
        if key is None:
            return None
        try:
            key.verify(base64.b64decode(sig), json.dumps(body, sort_keys=True, separators=(",", ":"),
                                                         ensure_ascii=False).encode())
        except (InvalidSignature, ValueError):
            return None
        return parse_utc(body.get("at"))

    def ticket_time(self) -> datetime | None:
        return self.verify_ticket(self.db.get(K_TICKET))

    def accept_ticket(self, ticket) -> bool:
        """Keep a server time ticket from a check-in. A fresh one also repairs the local copies."""
        at = self.verify_ticket(ticket)
        if at is None:
            return False
        old = self.ticket_time()
        if old is None or at >= old:
            self.db.set(K_TICKET, ticket)
        self._write_all(max(at, self._local_floor()[0] or at))
        return True

    # ---------------------------------------------------------------- floor and checks
    def _records_floor(self) -> datetime | None:
        try:
            r = self.db.one("SELECT MAX(at) AS at FROM audit_log")
        except Exception:  # noqa: BLE001
            return None
        return parse_utc(r["at"]) if r and r["at"] else None

    def _local_floor(self) -> tuple[datetime | None, bool]:
        tampered = False
        found = []
        for raw in [self.db.get(K_ANCHOR)] + [self._read_file(p) for p in self.paths] + [self._reg_read()]:
            t, bad = self._open(raw)
            tampered = tampered or bad
            if t:
                found.append(t)
        return (max(found) if found else None), tampered

    @staticmethod
    def _read_file(p: Path) -> str | None:
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            return None

    def _write_all(self, d: datetime) -> None:
        v = self._seal(d)
        self.db.set(K_ANCHOR, v)
        for p in self.paths:
            try:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(v, encoding="utf-8")
            except OSError:
                pass
        self._reg_write(v)

    def floor(self) -> tuple[datetime | None, bool]:
        local, tampered = self._local_floor()
        cands = [x for x in (local, self.ticket_time(), self._records_floor()) if x]
        return (max(cands) if cands else None), tampered

    def check(self, now: datetime | None = None, body: dict | None = None) -> TimeCheck:
        now = (now or utc_now()).astimezone(timezone.utc)
        floor, tampered = self.floor()
        last_online = self.ticket_time()
        if tampered:
            return TimeCheck(False, "tampered", "CopyDesk's date record on this PC was changed. Connect the PC to the "
                                                "internet once so CopyDesk can check the date online, then restart.",
                             floor, last_online)
        tol = timedelta(hours=config.CLOCK_TOLERANCE_HOURS)
        if floor and now < floor - tol:
            when = floor.astimezone(PKT).strftime("%d %b %Y %H:%M")
            return TimeCheck(False, "clock", f"The PC date and time are earlier than a time CopyDesk has already seen "
                                             f"({when}). Set the correct date and time, then restart.", floor, last_online)
        out = TimeCheck(True, "ok", "", floor, last_online)
        limit = int((body or {}).get("max_offline_days") or 0)
        if limit and (body or {}).get("licence_id"):
            start = last_online
            try:
                issued = datetime.combine(date.fromisoformat(str(body.get("issued_on"))), time(0), PKT).astimezone(timezone.utc)
                start = max(start, issued) if start else issued
            except ValueError:
                pass
            if start:
                days = max(0, (now - start).days)
                out.offline_days = days
                out.days_left = limit - days
                if days > limit:
                    return TimeCheck(False, "offline", f"CopyDesk needs to check the licence online once every {limit} days, "
                                                       f"and the last check was {days} days ago. Connect this PC to the "
                                                       f"internet and press Check licence and send now in Settings. The ledger stays open.",
                                     floor, last_online, days, limit - days)
        # Keep the newest time seen (written at most every few minutes).
        local, _ = self._local_floor()
        if local is None or now - local > timedelta(minutes=5):
            self._write_all(max(now, floor) if floor else now)
        return out
