"""Signed licence files (licence.mzl) and offline verification with Ed25519.

The app holds only public keys (issuer_keys.json). Mehrzad Technologies signs licences with
admin-tools/licence_tool.py, whose private key never ships with the app.
"""
from __future__ import annotations

import base64
import json
import zlib
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .. import config

PLANS = {
    "id_desk": ["id_copy", "pvc_copy", "passport", "portal", "scan_pdf"],
    "counter": ["id_copy", "pvc_copy", "passport", "portal", "scan_pdf",
                "print_inbox", "ledger", "forms", "urdu"],
    "pro": ["id_copy", "pvc_copy", "passport", "portal", "scan_pdf",
            "print_inbox", "ledger", "forms", "urdu", "phase2", "phase3"],
    "trial": ["id_copy", "pvc_copy", "passport", "portal", "scan_pdf",
              "print_inbox", "ledger", "forms", "urdu"],
}
PLAN_NAMES = {"id_desk": "ID Desk", "counter": "Counter", "pro": "Pro", "trial": "Free trial (Counter)"}

REQUIRED = ("shop_id", "shop_name", "machine_fingerprint", "plan", "modules", "issued_on",
            "valid_until", "grace_days", "issuer_key_id")

CODE_PREFIX = "CDL1-"


def canonical(body: dict) -> bytes:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def default_keys_path() -> Path:
    return Path(__file__).with_name("issuer_keys.json")


def load_issuer_keys(path: Path | None = None) -> dict[str, Ed25519PublicKey]:
    path = path or default_keys_path()
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for kid, b64 in data.get("keys", {}).items():
        out[kid] = Ed25519PublicKey.from_public_bytes(base64.b64decode(b64))
    return out


# ---------------------------------------------------------------- file and code encodings

def to_code(lic: dict) -> str:
    """Whole signed licence as pasteable text (for WhatsApp)."""
    raw = zlib.compress(json.dumps(lic, separators=(",", ":"), ensure_ascii=False).encode(), 9)
    b32 = base64.b32encode(raw).decode().rstrip("=")
    return CODE_PREFIX + "-".join(b32[i:i + 5] for i in range(0, len(b32), 5))


def from_code(code: str) -> dict:
    s = "".join(code.split()).upper()
    if not s.startswith(CODE_PREFIX):
        raise ValueError("This is not a CopyDesk licence code (it should start with CDL1-)")
    s = s[len(CODE_PREFIX):].replace("-", "")
    s += "=" * (-len(s) % 8)
    try:
        return json.loads(zlib.decompress(base64.b32decode(s)).decode())
    except Exception as e:  # noqa: BLE001
        raise ValueError("The licence code is incomplete or mistyped") from e


def read_file(path: Path) -> dict:
    text = Path(path).read_text(encoding="utf-8").strip()
    if text.upper().startswith(CODE_PREFIX):
        return from_code(text)
    return json.loads(text)


# ---------------------------------------------------------------- verification

@dataclass
class LicenceStatus:
    state: str  # none, invalid, clock, offline, valid, grace, expired
    message: str = ""
    body: dict = field(default_factory=dict)
    days_left: int = 0

    @property
    def can_work(self) -> bool:
        return self.state in ("valid", "grace")

    @property
    def modules(self) -> list[str]:
        if not self.can_work:
            return []
        return list(self.body.get("modules") or PLANS.get(self.body.get("plan", ""), []))

    def has(self, module: str) -> bool:
        return module in self.modules

    @property
    def plan_name(self) -> str:
        return PLAN_NAMES.get(self.body.get("plan", ""), self.body.get("plan", "—"))


def verify_signature(lic: dict, keys: dict[str, Ed25519PublicKey]) -> tuple[bool, str]:
    body = lic.get("body")
    sig = lic.get("signature")
    if not isinstance(body, dict) or not sig:
        return False, "The licence file is damaged."
    missing = [k for k in REQUIRED if k not in body]
    if missing:
        return False, "The licence file is missing: " + ", ".join(missing)
    key = keys.get(body["issuer_key_id"])
    if key is None:
        return False, "This licence was signed by a key this copy of CopyDesk does not trust."
    try:
        key.verify(base64.b64decode(sig), canonical(body))
    except (InvalidSignature, ValueError):
        return False, "The licence signature does not match. The file may have been edited."
    return True, ""


def evaluate(lic: dict | None, machine: str, today: date, last_seen: date | None,
             keys: dict[str, Ed25519PublicKey]) -> LicenceStatus:
    if not lic:
        return LicenceStatus("none", "No licence is loaded yet.")
    ok, why = verify_signature(lic, keys)
    if not ok:
        return LicenceStatus("invalid", why)
    body = lic["body"]
    if body["machine_fingerprint"].replace("-", "").upper() != machine.replace("-", "").upper():
        return LicenceStatus("invalid", "This licence is for another PC. Send this PC's machine code to "
                                        "Mehrzad Technologies for a transfer.", body)
    if last_seen and today < last_seen - timedelta(days=config.CLOCK_TOLERANCE_DAYS):
        return LicenceStatus("clock", f"The PC date ({today}) is earlier than a date already seen "
                                      f"({last_seen}). Set the correct date and restart.", body)
    try:
        issued = date.fromisoformat(body["issued_on"])
        until = date.fromisoformat(body["valid_until"])
    except ValueError:
        return LicenceStatus("invalid", "The licence dates are not readable.", body)
    if today < issued - timedelta(days=config.CLOCK_TOLERANCE_DAYS):
        return LicenceStatus("clock", "The PC date is before the licence issue date. Set the correct date.", body)
    grace = int(body.get("grace_days", config.GRACE_DAYS_DEFAULT))
    if today <= until:
        return LicenceStatus("valid", f"Valid until {until:%d %b %Y}.", body, (until - today).days)
    if today <= until + timedelta(days=grace):
        left = (until + timedelta(days=grace) - today).days
        return LicenceStatus("grace", f"Your licence ended on {until:%d %b %Y}. CopyDesk keeps working for "
                                      f"{left} more day(s). Renew to avoid a lock.", body, left)
    return LicenceStatus("expired", f"Your licence ended on {until:%d %b %Y}. New jobs are locked; the ledger, "
                                    f"statements and backups stay open. Renew to unlock.", body)


class LicenceService:
    """Loads, stores and checks the licence for this PC."""

    def __init__(self, shop_db, path: Path | None = None, keys_path: Path | None = None,
                 machine: str | None = None):
        from .machine import machine_code  # noqa: PLC0415
        from .timeguard import TimeGuard  # noqa: PLC0415
        self.db = shop_db
        self.path = path or config.licence_path()
        self.keys = load_issuer_keys(keys_path)
        self.machine = machine or machine_code()
        self.guard = TimeGuard(shop_db, self.machine, self.keys)

    def current(self) -> dict | None:
        if not self.path.exists():
            return None
        try:
            return read_file(self.path)
        except (ValueError, OSError, json.JSONDecodeError):
            return {"body": None, "signature": None}

    def status(self, today: date | None = None, now=None) -> LicenceStatus:
        today = today or date.today()
        seen = self.db.get("last_seen_date")
        last_seen = date.fromisoformat(seen) if seen else None
        lic = self.current()
        st = evaluate(lic, self.machine, today, last_seen, self.keys)
        if st.state != "clock" and (last_seen is None or today > last_seen):
            self.db.set("last_seen_date", today.isoformat())
        revoked = self.db.get("cloud_revoked_signature")
        if revoked and lic and lic.get("signature") == revoked and st.state in ("valid", "grace"):
            return LicenceStatus("invalid", "Mehrzad Technologies stopped this licence, or it moved to another PC. "
                                            "New jobs are locked; the ledger, statements and backups stay open.",
                                 st.body)
        return self._guarded(st, now)

    def _guarded(self, st: LicenceStatus, now=None) -> LicenceStatus:
        """Clock and offline checks on top of the signed licence (see timeguard.py)."""
        if not st.can_work:
            return st
        g = self.guard.check(now, st.body)
        if not g.ok:
            return LicenceStatus("offline" if g.state == "offline" else "clock", g.message, st.body)
        if g.days_left is not None and g.days_left <= config.OFFLINE_WARN_DAYS:
            st.message += (f" Connect this PC to the internet within {max(g.days_left, 0)} day(s) so CopyDesk can "
                           f"check the licence online.")
        return st

    def install(self, lic: dict, today: date | None = None) -> LicenceStatus:
        today = today or date.today()
        seen = self.db.get("last_seen_date")
        st = evaluate(lic, self.machine, today, date.fromisoformat(seen) if seen else None, self.keys)
        if st.can_work:
            st = self._guarded(st)
        if st.state in ("valid", "grace"):
            self.path.write_text(json.dumps(lic, ensure_ascii=False, indent=1), encoding="utf-8")
            self.db.audit("settings_change", None, f"licence installed: {st.body.get('plan')} "
                                                   f"until {st.body.get('valid_until')}")
        return st
