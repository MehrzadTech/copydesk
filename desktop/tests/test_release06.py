"""Shared shop setup, stock, customer forms service, exports, Job Portal cache and job payloads."""
from __future__ import annotations

import json
from datetime import date

import pytest

from app.modules import customer_profiles as CP
from app.modules import stock as ST
from app.modules.bills import counter as C
from app.sync import cloud as CL
from app.sync import content as CT
from app.sync import setup as SU


class FakeServer:
    """The server's shop-setup rules, in memory: rev per shop, applied only on the matching base rev."""
    def __init__(self):
        self.items: dict[str, dict] = {}
        self.rev = 0

    def call(self, method, path, body=None, token=None):
        if method == "GET" and path.startswith("/v1/desktop/setup"):
            since = int(path.split("since=")[1])
            return {"rev": self.rev, "items": [dict(key=k, **v) for k, v in self.items.items() if v["rev"] > since]}
        if method == "POST" and path == "/v1/desktop/setup":
            res = []
            for c in body["changes"]:
                cur = self.items.get(c["key"])
                ok = (cur is None and c["base_rev"] == 0) or (cur is not None and cur["rev"] == c["base_rev"])
                if ok:
                    self.rev += 1
                    self.items[c["key"]] = {"value": json.loads(json.dumps(c["value"])), "rev": self.rev, "by": token}
                res.append({"key": c["key"], "applied": ok, "rev": self.rev if ok else None})
            since = body.get("since", 0)
            return {"results": res, "rev": self.rev, "items": [dict(key=k, **v) for k, v in self.items.items() if v["rev"] > since]}
        if method == "GET" and path == "/v1/jobs":
            return {"version": "v1", "jobs": [{"id": "job_1", "kind": "job", "title": "Clerk", "last_date": "2099-01-01", "files": []},
                                              {"id": "job_2", "kind": "job", "title": "Old", "last_date": "2000-01-01", "files": []}],
                    "provinces": ["Sindh"]}
        raise AssertionError(path)


def _price(db, code):
    return db.val("SELECT unit_price FROM price_item WHERE service_code=?", (code,))


def test_shared_setup_new_pc_takes_the_shop_setup_and_newer_change_wins(db, tmp_path):
    from app.storage.db import ShopDB
    other = ShopDB(tmp_path / "pc2.db")
    other.save_shop("Test Photostate", "Karachi", "urban", "en")
    other.seed_prices("urban")
    srv = FakeServer()
    db.exec("UPDATE price_item SET unit_price=12 WHERE service_code='bw_copy'")
    res = SU.sync(db, srv, "pc1")
    assert "rate_list" in res["sent"]
    # A new PC joins: it takes the shop's prices.
    res2 = SU.sync(other, srv, "pc2")
    assert "rate_list" in res2["taken"] and _price(other, "bw_copy") == 12
    # Both change the price while offline; PC2 syncs first, so PC1 gets PC2's price and is told.
    other.exec("UPDATE price_item SET unit_price=14 WHERE service_code='bw_copy'")
    db.exec("UPDATE price_item SET unit_price=15 WHERE service_code='bw_copy'")
    SU.sync(other, srv, "pc2")
    res1 = SU.sync(db, srv, "pc1")
    assert "rate_list" in res1["replaced"]
    assert _price(db, "bw_copy") == 14
    assert "first" in SU.describe(res1)
    # Nothing changed: nothing is sent.
    assert SU.sync(db, srv, "pc1")["sent"] == []


def test_certificate_logos_travel_with_the_header(db, tmp_path, monkeypatch):
    from app.modules import doc_presets as DP
    from app.storage.db import ShopDB
    monkeypatch.setattr(DP, "branding_dir", lambda: (tmp_path / "b1").mkdir(exist_ok=True) or (tmp_path / "b1"))
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG fake logo")
    DP.save_header(db, {"title": "Govt Boys School", "left_logo": str(logo)})
    v = SU.export_item(db, "cert_header")
    assert v["left_logo"]["name"] == "left_logo.png"
    other = ShopDB(tmp_path / "pc2.db")
    monkeypatch.setattr(DP, "branding_dir", lambda: (tmp_path / "b2").mkdir(exist_ok=True) or (tmp_path / "b2"))
    SU.import_item(other, "cert_header", v)
    h = DP.header(other)
    assert h["title"] == "Govt Boys School"
    assert open(h["left_logo"], "rb").read() == b"\x89PNG fake logo"


def test_stock_counts_down_from_jobs(db):
    ST.ensure_defaults(db)
    paper = next(x for x in ST.lines(db, active_only=False) if x.name == "A4 paper")
    ST.count(db, paper.id, 3)
    j = C.new_job(db, None)
    C.add_item(db, j, "bw_copy", 1200)
    line = next(x for x in ST.lines(db) if x.name == "A4 paper")
    assert round(line.used, 1) == 2.4 and round(line.left, 1) == 0.6
    assert line.low
    assert ST.cloud_low(db)[0] == {"name": "A4 paper", "left": 300, "unit": "sheets"}
    assert ST.pages_on(db, date.today().isoformat()) == 1200


def test_customer_forms_service_needs_the_switch_and_consent_and_stays_off_the_cloud(db):
    with pytest.raises(CP.ProfileError):
        CP.save(db, {"name": "Ali"}, consent=True, staff_id=None)
    db.set(CP.K_ENABLED, True)
    with pytest.raises(CP.ProfileError):
        CP.save(db, {"name": "Ali"}, consent=False, staff_id=None)
    with pytest.raises(CP.ProfileError):
        CP.save(db, {"name": "Ali", "cnic": "123"}, consent=True, staff_id=None)
    pid = CP.save(db, {"name": "Ali Raza", "cnic": "4130212345671", "phone": "03001234567"}, consent=True, staff_id=None)
    row = CP.search(db, "Ali")[0]
    assert row["cnic"] == "41302-1234567-1" and CP.masked(row["cnic"]) == "41302-*******-1"
    payload = json.dumps(CL.day_payload(db, date.today().isoformat(), with_names=True))
    assert "41302" not in payload and "03001234567" not in payload
    for k in SU.KEYS:
        assert "41302" not in json.dumps(SU.export_item(db, k))
    db.exec("UPDATE customer_profile SET last_used='2000-01-01 00:00:00' WHERE id=?", (pid,))
    assert CP.purge_old(db) == 1


def test_job_payload_pages_and_payment(db):
    j = C.new_job(db, None)
    C.add_item(db, j, "bw_copy", 10)
    C.take_payment(db, j, C.due(db, j), "jazzcash", None)
    d = CL.day_payload(db, date.today().isoformat())
    t = d["tokens"][0]
    assert t["pages"] == 10 and t["pay"] == "digital" and t["customer"] == ""
    assert d["totals"]["pages"] == 10


def test_exports(tmp_path):
    from app import export as EX
    rows = [["bw_copy", "B&W copy", 10], ["colour_print", "Colour", 50]]
    for ext in ("xlsx", "pdf", "docx"):
        p = EX.save_table(tmp_path / f"rates.{ext}", "Rate list", ["Code", "Item", "Rs"], rows, "Test Photostate")
        assert p.stat().st_size > 500
    from openpyxl import load_workbook
    ws = load_workbook(tmp_path / "rates.xlsx").active
    assert [c.value for c in ws[4]] == ["Code", "Item", "Rs"] and ws["C6"].value == 50


def test_jobs_cache_hides_ended_posts(db):
    out = CT.refresh(db, FakeServer())
    assert len(out["jobs"]) == 2
    assert [j["id"] for j in CT.live(CT.cached(db)["jobs"])] == ["job_1"]
    assert "Last date" not in CT.share_text({"id": "x", "kind": "notice", "title": "Results"})
