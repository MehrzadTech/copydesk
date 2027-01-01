"""CopyDesk cloud link: online activation, licence check-in and the owner's daily totals.

Only runs when the PC is online, and nothing in the shop's work depends on it. What goes up:
  * activation and check-in: the signed licence, the machine code and the app version;
  * the day's totals (jobs, cash, digital payments, udhaar, pages printed and billed) and token lines (token number, time,
    services from the price list, total, paid, status);
  * only if the owner switches on ledger sync: each customer's display name and balance.
Never sent: scans, photos, ID numbers, form values, customer phone numbers, job purposes or notes.
Server side: backend/ (docs/BACKEND_ARCHITECTURE.md).
"""
from __future__ import annotations

import hashlib
import time

import json
import socket
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from .. import config
from ..licence.licence import LicenceService
from ..modules.bills import counter as C
from ..storage.db import ShopDB

# settings keys in the shop database
K_ENABLED = "cloud_enabled"            # send totals to the owner's phone (default on)
K_LEDGER = "cloud_ledger_sync"         # also send customer names and balances (default off)
K_DEVICE_KEY = "cloud_device_key"      # this PC's key for /desktop/sync, from activation or check-in
K_LAST_CHECKIN = "cloud_last_checkin"  # date of the last successful check-in
K_LAST_CHECKIN_AT = "cloud_last_checkin_at"  # UTC time of the last successful check-in
CHECKIN_EVERY_HOURS = 3  # renewals, stops and PC changes made on the website or by the admin arrive this fast
K_SYNCED_THROUGH = "cloud_synced_through"  # last day whose totals reached the cloud
K_REVOKED = "cloud_revoked_signature"  # signature of a licence the cloud says was stopped
K_STATUS = "cloud_status"              # {"at", "ok", "message"} for the settings screen
K_PC_NAME = "pc_name"                  # this PC's name, given by the server from the subscription
K_SENT_TOKENS = "cloud_sent_tokens"    # {"day": ..., "hashes": {token_no: hash}} so only changed jobs go up
K_LAST_SETUP = "setup_sync_message"

BACKLOG_DAYS = 14


class CloudError(Exception):
    def __init__(self, message: str, status: int = 0, code: str = ""):
        super().__init__(message)
        self.status = status
        self.code = code


class Offline(CloudError):
    pass


class CloudClient:
    """Small JSON client over urllib (no extra dependencies)."""

    def __init__(self, base_url: str | None = None, timeout: float = 15.0):
        self.base = (base_url or config.cloud_url()).rstrip("/")
        self.timeout = timeout

    def call(self, method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", f"CopyDesk-Desktop/{config.APP_VERSION}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode("utf-8")).get("error", {})
            except (ValueError, AttributeError, OSError):
                err = {}
            raise CloudError(err.get("message") or f"The CopyDesk server answered {e.code}.", e.code,
                             err.get("code", "")) from e
        except (urllib.error.URLError, socket.timeout, ssl.SSLError, ConnectionError, OSError) as e:
            raise Offline("No internet connection to the CopyDesk server.") from e
        except ValueError as e:
            raise CloudError("The CopyDesk server sent an unreadable answer.") from e

    def activate(self, key: str, machine: str, device_name: str) -> dict:
        return self.call("POST", "/v1/desktop/activate", {"activation_key": key, "machine_code": machine,
                                                          "app_version": config.APP_VERSION,
                                                          "device_name": device_name})

    def checkin(self, licence: dict, machine: str, device_name: str, device_key: str | None) -> dict:
        return self.call("POST", "/v1/desktop/checkin", {"licence": licence, "machine_code": machine,
                                                         "app_version": config.APP_VERSION,
                                                         "device_name": device_name}, token=device_key)

    def sync(self, device_key: str, payload: dict) -> dict:
        return self.call("POST", "/v1/desktop/sync", payload, token=device_key)

    def shop_day(self, device_key: str, day: str) -> dict:
        return self.call("GET", f"/v1/desktop/shop-day?day={day}", token=device_key)


# ---------------------------------------------------------------- what is sent

def _rs(x) -> int:
    return int(round(float(x or 0)))


def udhaar_total(db: ShopDB) -> int:
    return _rs(db.val("SELECT COALESCE(SUM(CASE type WHEN 'credit' THEN amount WHEN 'adjustment' THEN amount "
                      "WHEN 'payment' THEN -amount END),0) FROM ledger_entry", (), 0))


def _pay_kind(db: ShopDB, job_id: int, total: float, paid: float) -> str:
    methods = {r[0] for r in db.q("SELECT DISTINCT method FROM payment WHERE job_id=?", (job_id,))}
    udhaar = C.udhaar_for_job(db, job_id) > 0
    kinds = set()
    if "cash" in methods:
        kinds.add("cash")
    if methods - {"cash"}:
        kinds.add("digital")
    if udhaar:
        kinds.add("udhaar")
    return "mixed" if len(kinds) > 1 else (kinds.pop() if kinds else "")


def day_payload(db: ShopDB, day: str, with_names: bool = False) -> dict:
    """Totals and token lines for one day. Services come from the price list. A customer's display name
    goes only when the owner switched ledger sync on; never phone numbers, ID numbers or notes."""
    from ..modules import print_check as PC  # noqa: PLC0415
    from ..modules import stock as ST  # noqa: PLC0415
    s = C.day_summary(db, day)
    totals = {"jobs": s.jobs, "delivered": s.delivered, "billed": _rs(s.billed), "opening": _rs(s.opening),
              "cash_in": _rs(s.cash_in), "cash_out": _rs(s.cash_out), "digital_in": _rs(s.digital_in),
              "new_udhaar": _rs(s.new_udhaar), "udhaar_received": _rs(s.udhaar_received),
              "udhaar_total": udhaar_total(db), "closed": bool(s.closed),
              "counted": _rs(s.counted) if s.closed else None,
              "pages": ST.pages_on(db, day)}
    chk = PC.for_day(db, day)
    if chk:   # pages printed against pages billed; the owner's app shows the difference
        totals["printed"], totals["printed_billed"] = chk.printed, chk.billed
    if day == date.today().isoformat():
        try:
            totals["stock"] = ST.cloud_low(db)
        except Exception:  # noqa: BLE001  (stock never blocks the totals)
            totals["stock"] = []
    tokens = []
    for j in db.q("SELECT j.id, j.token_no, j.created_at, j.total, j.paid, j.status, c.display_name, s.name AS staff_name FROM job j "
                  "LEFT JOIN customer c ON c.id = j.customer_id LEFT JOIN staff s ON s.id = j.staff_id WHERE j.day=? ORDER BY j.token_no", (day,)):
        labels: dict[str, float] = {}
        for it in db.q("SELECT label, qty FROM job_item WHERE job_id=? ORDER BY id", (j["id"],)):
            labels[it["label"]] = labels.get(it["label"], 0) + float(it["qty"])
        services = ", ".join(f"{k} ×{v:g}" if v != 1 else k for k, v in labels.items())
        pages = db.val("SELECT COALESCE(SUM(i.qty),0) FROM job_item i JOIN price_item p ON p.service_code=i.service_code "
                       "WHERE i.job_id=? AND p.unit='page'", (j["id"],), 0) or 0
        tokens.append({"token_no": int(j["token_no"]), "time": (j["created_at"] or "")[11:16],
                       "services": services[:200], "total": _rs(j["total"]), "paid": _rs(j["paid"]),
                       "status": j["status"], "pages": int(pages), "pay": _pay_kind(db, j["id"], j["total"], j["paid"]),
                       "customer": ((j["display_name"] or "")[:60] if with_names else ""),
                       "staff": (j["staff_name"] or "")[:40]})
    return {"day": day, "totals": totals, "tokens": tokens}


def ledger_payload(db: ShopDB) -> list[dict]:
    """Display names and balances only (no phone numbers), for owners who switched ledger sync on."""
    return [{"name": (r["display_name"] or "")[:60], "balance": _rs(r["balance"])}
            for r in C.customers_with_balance(db) if _rs(r["balance"]) != 0]


def capture_devices(db: ShopDB) -> list[dict]:
    try:
        rows = db.q("SELECT * FROM capture_device ORDER BY 1 LIMIT 5")
    except Exception:  # noqa: BLE001 - table shape differs between versions
        return []
    out = []
    for r in rows:
        keys = r.keys()
        name = next((r[k] for k in ("name", "device_name", "label") if k in keys and r[k]), None)
        seen = next((r[k] for k in ("last_seen", "last_seen_at", "paired_at", "created_at") if k in keys and r[k]), None)
        if name:
            out.append({"name": str(name)[:60], "last_seen": seen})
    return out


def days_to_send(db: ShopDB, today: date) -> list[str]:
    """Today, yesterday (a late cash close), and any earlier day with jobs since the last good sync."""
    through = db.get(K_SYNCED_THROUGH)
    start = today - timedelta(days=BACKLOG_DAYS - 1)
    if through:
        try:
            start = max(start, date.fromisoformat(through) - timedelta(days=1))
        except ValueError:
            pass
    have = {r[0] for r in db.q("SELECT DISTINCT day FROM job WHERE day>=? UNION SELECT day FROM cash_day WHERE day>=?",
                                (start.isoformat(), start.isoformat()))}
    days = sorted(d for d in have if d <= today.isoformat())
    for d in ((today - timedelta(days=1)).isoformat(), today.isoformat()):
        if d not in days and d >= start.isoformat():
            days.append(d)
    return sorted(set(days))[-BACKLOG_DAYS:]


# ---------------------------------------------------------------- the sync job

@dataclass
class SyncResult:
    ok: bool
    message: str
    licence_changed: bool = False
    revoked: bool = False
    sent_days: list[str] = field(default_factory=list)


def _status(db: ShopDB, ok: bool, message: str) -> None:
    db.set(K_STATUS, {"at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "ok": ok, "message": message})


def device_name(db: ShopDB) -> str:
    return db.get("pc_name") or "Shop PC"


class CloudSync:
    """One pass: check in once a day, then send totals. Safe to call from a worker thread
    (ShopDB serialises access with its own lock)."""

    def __init__(self, db: ShopDB, licence: LicenceService, client: CloudClient | None = None):
        self.db = db
        self.licence = licence
        self.client = client or CloudClient()

    # -- activation with the 25-character key
    def activate(self, key: str) -> SyncResult:
        try:
            r = self.client.activate(key, self.licence.machine, device_name(self.db))
        except Offline as e:
            return SyncResult(False, f"{e} Check the internet and try again, or ask for a licence code on WhatsApp.")
        except CloudError as e:
            return SyncResult(False, str(e))
        self.licence.guard.accept_ticket(r.get("time_ticket"))
        st = self.licence.install(r["licence"])
        if not st.can_work:
            return SyncResult(False, st.message)
        self.db.set(K_DEVICE_KEY, r.get("device_key"))
        if r.get("pc_name"):
            self.db.set(K_PC_NAME, r["pc_name"])
        if r.get("pc_no") is not None:
            self.db.set("pc_no", int(r.get("pc_no") or 0))
        self.db.set(K_LAST_CHECKIN, date.today().isoformat())
        self.db.set(K_REVOKED, None)
        msg = f"Activated online: {st.plan_name}. {st.message}"
        _status(self.db, True, msg)
        return SyncResult(True, msg, licence_changed=True)

    # -- daily check-in
    def checkin(self, today: date | None = None, force: bool = False) -> SyncResult:
        today = today or date.today()
        lic = self.licence.current()
        if not lic or not lic.get("body"):
            return SyncResult(False, "No licence on this PC yet.")
        last_at = self.db.get(K_LAST_CHECKIN_AT)
        recent = False
        if last_at:
            try:
                recent = datetime.now(timezone.utc) - datetime.fromisoformat(last_at) < timedelta(hours=CHECKIN_EVERY_HOURS)
            except ValueError:
                recent = False
        if not force and recent and self.db.get(K_LAST_CHECKIN) == today.isoformat() and self.db.get(K_DEVICE_KEY):
            return SyncResult(True, "Checked in a short while ago.")
        r = self.client.checkin(lic, self.licence.machine, device_name(self.db), self.db.get(K_DEVICE_KEY))
        status = r.get("status")
        self.licence.guard.accept_ticket(r.get("time_ticket"))
        if r.get("device_key"):
            self.db.set(K_DEVICE_KEY, r["device_key"])
        if r.get("pc_name"):
            self.db.set(K_PC_NAME, r["pc_name"])
        if r.get("pc_no") is not None:
            self.db.set("pc_no", int(r.get("pc_no") or 0))
        if status == "revoked":
            self.db.set(K_REVOKED, lic.get("signature"))
            self.db.audit("settings_change", None, "cloud: licence stopped")
            return SyncResult(False, r.get("message") or "The licence was stopped.", licence_changed=True, revoked=True)
        changed = False
        if self.db.get(K_REVOKED):
            self.db.set(K_REVOKED, None)
            changed = True
        if status == "renewed" and r.get("licence"):
            st = self.licence.install(r["licence"], today)
            if not st.can_work:
                return SyncResult(False, "The renewed licence could not be installed: " + st.message)
            changed = True
        self.db.set(K_LAST_CHECKIN, today.isoformat())
        self.db.set(K_LAST_CHECKIN_AT, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        if status == "unknown":
            return SyncResult(True, r.get("message") or "Licence works offline.", licence_changed=changed)
        return SyncResult(True, r.get("message") or "Licence checked.", licence_changed=changed)

    # -- totals for the owner's phone
    def send_totals(self, today: date | None = None) -> SyncResult:
        today = today or date.today()
        key = self.db.get(K_DEVICE_KEY)
        if not key:
            return SyncResult(False, "This PC has no cloud key yet. It gets one at the next licence check-in.")
        days = days_to_send(self.db, today)
        ledger_on = bool(self.db.get(K_LEDGER, False))
        day_list = [day_payload(self.db, d, ledger_on) for d in days]
        # Only the jobs that changed since the last send go up for today (fewer database writes).
        sent = self.db.get(K_SENT_TOKENS) or {}
        new_hashes: dict[str, str] = {}
        for d in day_list:
            if d["day"] != today.isoformat():
                continue
            hashes = {str(t["token_no"]): json.dumps(t, sort_keys=True) for t in d["tokens"]}
            new_hashes = hashes
            if sent.get("day") == d["day"] and sent.get("names") == ledger_on:
                old = sent.get("hashes", {})
                if set(old) <= set(hashes):
                    d["tokens"] = [t for t in d["tokens"] if old.get(str(t["token_no"])) != hashes[str(t["token_no"])]]
                    d["tokens_mode"] = "upsert"
        payload: dict = {"days": day_list, "ledger_sync": ledger_on,
                         "capture_devices": capture_devices(self.db)}
        # Nothing changed since the last send: skip it (the sync runs every minute), but send at least
        # every 15 minutes so the shop sees this PC is on.
        whole = hashlib.sha256(json.dumps([new_hashes, [d["totals"] for d in day_list], ledger_on], sort_keys=True, default=str).encode()).hexdigest()
        if sent.get("whole") == whole and time.time() - float(sent.get("at") or 0) < 15 * 60:
            return SyncResult(True, "", sent_days=[])
        if ledger_on:
            payload["ledger"] = ledger_payload(self.db)
        try:
            self.client.sync(key, payload)
        except CloudError as e:
            if e.status == 401:
                self.db.set(K_DEVICE_KEY, None)
                self.db.set(K_LAST_CHECKIN, None)
            raise
        if days:
            self.db.set(K_SYNCED_THROUGH, max(days))
        self.db.set(K_SENT_TOKENS, {"day": today.isoformat(), "names": ledger_on, "hashes": new_hashes, "whole": whole, "at": time.time()})
        return SyncResult(True, f"Sent totals for {len(days)} day(s).", sent_days=days)

    # -- shared shop setup and the jobs portal
    def share_setup(self) -> str:
        from . import setup as SU  # noqa: PLC0415
        key = self.db.get(K_DEVICE_KEY)
        if not key:
            return ""
        res = SU.sync(self.db, self.client, key)
        msg = SU.describe(res)
        if msg:
            self.db.set(K_LAST_SETUP, {"at": datetime.now().isoformat(timespec="seconds"), "message": msg})
        return msg

    def refresh_jobs(self) -> int:
        from . import content as CT  # noqa: PLC0415
        return CT.refresh(self.db, self.client).get("new_count", 0)

    def run(self, today: date | None = None, force_checkin: bool = False) -> SyncResult:
        today = today or date.today()
        try:
            ci = self.checkin(today, force=force_checkin)
            if ci.revoked:
                _status(self.db, False, ci.message)
                return ci
            if self.db.get(K_ENABLED, True) and self.licence.current():
                try:
                    st = self.send_totals(today)
                except CloudError as e:
                    if e.status != 401:
                        raise
                    ci = self.checkin(today, force=True)
                    st = self.send_totals(today)
                extra = []
                try:
                    extra.append(self.share_setup())
                except CloudError as e:
                    extra.append("Shop setup not shared: " + str(e))
                try:
                    from . import commands as CM  # noqa: PLC0415
                    got = CM.run(self.db, self.client, self.db.get(K_DEVICE_KEY))
                    if got:
                        extra.append("From the counter phone: " + "; ".join(got) + ".")
                        self.send_totals(today)
                except CloudError:
                    pass
                slow = time.time() - float(self.db.get("cloud_slow_at") or 0) > 30 * 60
                if slow:
                    self.db.set("cloud_slow_at", time.time())
                    try:
                        from .. import support  # noqa: PLC0415
                        support.send_pending_crashes(self.db.get(K_DEVICE_KEY))
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        n = self.refresh_jobs()
                        if n:
                            extra.append(f"{n} new post(s) in Govt jobs.")
                    except CloudError:
                        pass
                    try:
                        from ..modules import templates as TP  # noqa: PLC0415
                        TP.refresh(self.db, self.client)
                    except (CloudError, OSError, ValueError):
                        pass
                msg = " ".join(x for x in [ci.message, st.message, *extra] if x).strip()
                _status(self.db, True, msg)
                return SyncResult(True, msg, licence_changed=ci.licence_changed, sent_days=st.sent_days)
            _status(self.db, ci.ok, ci.message)
            return ci
        except Offline as e:
            _status(self.db, False, str(e) + " CopyDesk keeps working; it tries again later.")
            return SyncResult(False, str(e))
        except CloudError as e:
            _status(self.db, False, str(e))
            return SyncResult(False, str(e))
