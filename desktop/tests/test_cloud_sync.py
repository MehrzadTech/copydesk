"""Cloud link: activation, check-in, renewal, revocation, totals, ledger sync and privacy.

A small fake of the CopyDesk cloud (backend/src/worker.js) records everything the PC sends.
"""
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.licence.licence import LicenceService
from app.modules.bills import counter as C
from app.sync import cloud as CL

M = "ABCD-EFGH-IJKL-MNOP"


class FakeCloud:
    def __init__(self, issuer):
        self.issuer = issuer
        self.requests = []
        self.checkin_reply = {"status": "ok"}
        self.device_key = "cdk_test"
        self.online = True
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                fake.requests.append((self.path, self.headers.get("authorization"), body))
                code, out = fake.answer(self.path, self.headers.get("authorization"), body)
                data = json.dumps(out).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def answer(self, path, auth, body):
        if path == "/v1/desktop/activate":
            if body["activation_key"].replace("-", "") != "A" * 25:
                return 404, {"error": {"code": "bad_key", "message": "This activation key was not found."}}
            return 200, {"status": "activated", "licence": self.issuer.licence(body["machine_code"]),
                         "device_key": self.device_key}
        if path == "/v1/desktop/checkin":
            out = dict(self.checkin_reply)
            if auth != "Bearer " + self.device_key:
                out["device_key"] = self.device_key
            return 200, out
        if path == "/v1/desktop/sync":
            if auth != "Bearer " + self.device_key:
                return 401, {"error": {"code": "no_device_key", "message": "no key"}}
            return 200, {"ok": True, "saved": [d["day"] for d in body["days"]]}
        return 404, {"error": {"code": "not_found", "message": "no"}}

    def sent(self, path):
        return [b for p, _, b in self.requests if p == path]

    def close(self):
        self.server.shutdown()


@pytest.fixture
def cloud(issuer):
    c = FakeCloud(issuer)
    yield c
    c.close()


def service(db, issuer, home):
    return LicenceService(db, path=home / "licence.mzl", keys_path=issuer.keys_path, machine=M)


def make_day(db):
    cust = C.add_customer(db, "Al-Noor Academy", phone="03001234567", kind="school")
    j1 = C.new_job(db, 1, purpose="Bank account opening")
    C.add_item(db, j1, "id_copy", 2)
    C.take_payment(db, j1, 40, "cash", 1)
    j2 = C.new_job(db, 1, customer_id=cust)
    C.add_item(db, j2, "bw_copy", 30)
    C.move_to_udhaar(db, j2, cust, 1)
    return cust


def test_activation_installs_licence_and_device_key(db, issuer, home, cloud):
    lic = service(db, issuer, home)
    sync = CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5))
    bad = sync.activate("BBBBB-BBBBB-BBBBB-BBBBB-BBBBB")
    assert not bad.ok and "not found" in bad.message
    res = sync.activate("AAAAA-AAAAA-AAAAA-AAAAA-AAAAA")
    assert res.ok and res.licence_changed
    assert lic.status().state == "valid"
    assert db.get(CL.K_DEVICE_KEY) == "cdk_test"
    assert cloud.sent("/v1/desktop/activate")[0]["machine_code"] == M


def test_daily_pass_sends_totals_without_customer_data(db, issuer, home, cloud):
    lic = service(db, issuer, home)
    lic.install(issuer.licence(M))
    make_day(db)
    res = CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5)).run()
    assert res.ok, res.message
    assert date.today().isoformat() in res.sent_days
    ci = cloud.sent("/v1/desktop/checkin")[0]
    assert ci["machine_code"] == M and ci["licence"]["body"]["shop_id"] == "T-1"
    payload = cloud.sent("/v1/desktop/sync")[0]
    today = next(d for d in payload["days"] if d["day"] == date.today().isoformat())
    assert today["totals"]["jobs"] == 2 and today["totals"]["cash_in"] == 40
    assert today["totals"]["udhaar_total"] == 300
    assert [t["token_no"] for t in today["tokens"]] == [1, 2]
    assert "ID card copy" in today["tokens"][0]["services"]
    assert payload["ledger_sync"] is False and "ledger" not in payload
    text = json.dumps(cloud.requests)
    for private in ("03001234567", "Bank account opening", "Al-Noor"):
        assert private not in text
    # Second pass the same day with nothing new: no second check-in, nothing sent again.
    CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5)).run()
    assert len(cloud.sent("/v1/desktop/checkin")) == 1
    assert len(cloud.sent("/v1/desktop/sync")) == 1
    # A new job goes up at the next pass.
    C.add_item(db, C.new_job(db, 1), "bw_copy", 2)
    CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5)).run()
    assert len(cloud.sent("/v1/desktop/sync")) == 2


def test_ledger_sync_is_opt_in_and_names_only(db, issuer, home, cloud):
    lic = service(db, issuer, home)
    lic.install(issuer.licence(M))
    make_day(db)
    db.set(CL.K_LEDGER, True)
    CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5)).run()
    p = cloud.sent("/v1/desktop/sync")[-1]
    assert p["ledger_sync"] is True
    assert p["ledger"] == [{"name": "Al-Noor Academy", "balance": 300}]
    assert "03001234567" not in json.dumps(p)


def test_totals_off_still_checks_in(db, issuer, home, cloud):
    lic = service(db, issuer, home)
    lic.install(issuer.licence(M))
    db.set(CL.K_ENABLED, False)
    CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5)).run()
    assert len(cloud.sent("/v1/desktop/checkin")) == 1
    assert cloud.sent("/v1/desktop/sync") == []


def test_renewal_from_cloud_is_installed(db, issuer, home, cloud):
    from datetime import timedelta
    lic = service(db, issuer, home)
    lic.install(issuer.licence(M, until=date.today() + timedelta(days=5)))
    cloud.checkin_reply = {"status": "renewed", "licence": issuer.licence(M, plan="pro", until=date.today() + timedelta(days=400))}
    res = CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5)).run()
    assert res.ok and res.licence_changed
    st = lic.status()
    assert st.state == "valid" and st.body["plan"] == "pro" and st.days_left >= 399


def test_revoked_licence_locks_new_jobs_until_a_new_licence(db, issuer, home, cloud):
    lic = service(db, issuer, home)
    lic.install(issuer.licence(M))
    cloud.checkin_reply = {"status": "revoked", "message": "This licence has moved to another PC."}
    res = CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5)).run()
    assert res.revoked and not res.ok
    st = lic.status()
    assert st.state == "invalid" and not st.can_work and st.body["plan"] == "counter"
    assert cloud.sent("/v1/desktop/sync") == []
    # A new licence (other signature) works again.
    lic.install(issuer.licence(M, plan="pro"))
    assert lic.status().can_work


def test_offline_is_quiet_and_keeps_working(db, issuer, home):
    lic = service(db, issuer, home)
    lic.install(issuer.licence(M))
    res = CL.CloudSync(db, lic, CL.CloudClient("http://127.0.0.1:9", timeout=2)).run()
    assert not res.ok and "internet" in res.message
    assert lic.status().can_work
    assert db.get(CL.K_STATUS)["ok"] is False


def test_lost_device_key_is_replaced_at_check_in(db, issuer, home, cloud):
    lic = service(db, issuer, home)
    lic.install(issuer.licence(M))
    db.set(CL.K_DEVICE_KEY, "cdk_old")
    db.set(CL.K_LAST_CHECKIN, date.today().isoformat())
    res = CL.CloudSync(db, lic, CL.CloudClient(cloud.url, timeout=5)).run()
    assert res.ok, res.message
    assert db.get(CL.K_DEVICE_KEY) == "cdk_test"


def test_cloud_signed_licence_from_the_worker_verifies(tmp_path):
    """A licence signed by backend/src/worker.js (fixture made by its test run) passes the desktop check."""
    import base64
    from pathlib import Path
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from app.licence import licence as L
    fx = json.loads((Path(__file__).parent / "fixtures" / "cloud-licence.json").read_text())
    keys = {"mt-cloud-2027": Ed25519PublicKey.from_public_bytes(base64.b64decode(fx["public_key"]))}
    for k in ("signed", "renewed"):
        assert L.verify_signature(fx[k], keys) == (True, "")
    assert L.from_code(fx["code"]) == fx["signed"]
    st = L.evaluate(fx["signed"], fx["signed"]["body"]["machine_fingerprint"], date.fromisoformat(fx["signed"]["body"]["issued_on"]), None, keys)
    assert st.state == "valid"


def test_settings_cloud_controls(home, issuer, monkeypatch, qapp, tmp_path):
    from app.ui import theme as T
    monkeypatch.setattr(T, "warn", lambda *a, **k: None)
    monkeypatch.setattr(T, "info", lambda *a, **k: None)
    from app.storage.db import ShopDB
    from app.ui.context import AppContext
    from app.ui.screens.settings import SettingsScreen
    db = ShopDB()
    db.save_shop("Test Photostate", "Jacobabad", "urban", "en")
    lic = LicenceService(db, keys_path=issuer.keys_path)
    lic.install(issuer.licence(lic.machine))
    ctx = AppContext(db=db, licence=lic)
    scr = SettingsScreen(ctx, lambda *a, **k: None)
    scr.resize(1180, 760)
    scr.show()
    scr.tabs.setCurrentIndex(6)
    qapp.processEvents()
    assert scr.cl_totals.isChecked() and not scr.cl_ledger.isChecked()
    scr.cl_ledger.setChecked(True)
    assert db.get(CL.K_LEDGER) is True
    scr.cl_totals.setChecked(False)
    assert db.get(CL.K_ENABLED) is False and not scr.cl_ledger.isEnabled()
    scr.cl_totals.setChecked(True)
    import os
    out = os.environ.get("COPYDESK_SHOT")
    if out:
        scr.grab().save(out)
