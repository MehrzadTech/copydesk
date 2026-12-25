import json
from datetime import date, timedelta

from app.licence import licence as L
from app.licence.machine import code_from_ids

M = "ABCD-EFGH-IJKL-MNOP"


def keys(issuer):
    return L.load_issuer_keys(issuer.keys_path)


def test_machine_code_format_and_stability():
    a = code_from_ids(("board-1", "uuid-2"))
    assert a == code_from_ids(("board-1", "uuid-2"))
    assert a != code_from_ids(("board-1", "uuid-3"))
    assert len(a) == 19 and a.count("-") == 3


def test_valid_licence(issuer):
    st = L.evaluate(issuer.licence(M), M, date.today(), None, keys(issuer))
    assert st.state == "valid" and st.can_work and st.has("ledger")


def test_edited_licence_is_rejected(issuer):
    lic = issuer.licence(M, plan="id_desk")
    lic["body"]["plan"] = "pro"
    st = L.evaluate(lic, M, date.today(), None, keys(issuer))
    assert st.state == "invalid" and "signature" in st.message


def test_other_machine_rejected(issuer):
    st = L.evaluate(issuer.licence(M), "ZZZZ-ZZZZ-ZZZZ-ZZZZ", date.today(), None, keys(issuer))
    assert st.state == "invalid"


def test_unknown_key_rejected(issuer, tmp_path):
    from conftest import Issuer
    other = Issuer(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, "other")
    st = L.evaluate(other.licence(M), M, date.today(), None, keys(issuer))
    assert st.state == "invalid"


def test_grace_then_expired(issuer):
    until = date(2027, 1, 31)
    lic = issuer.licence(M, until=until, issued=date(2026, 2, 1))
    k = keys(issuer)
    assert L.evaluate(lic, M, until, None, k).state == "valid"
    g = L.evaluate(lic, M, until + timedelta(days=10), None, k)
    assert g.state == "grace" and g.can_work and g.days_left == 5
    e = L.evaluate(lic, M, until + timedelta(days=16), None, k)
    assert e.state == "expired" and not e.can_work and e.modules == []


def test_clock_going_back(issuer):
    lic = issuer.licence(M)
    k = keys(issuer)
    today = date.today()
    assert L.evaluate(lic, M, today - timedelta(days=1), today, k).state == "valid"   # 1 day back is tolerated
    assert L.evaluate(lic, M, today - timedelta(days=3), today, k).state == "clock"


def test_code_round_trip(issuer):
    lic = issuer.licence(M, plan="pro")
    code = L.to_code(lic)
    assert code.startswith("CDL1-")
    assert L.from_code(code.lower().replace("-", "- ")) == lic


def test_service_install_and_last_seen(issuer, db, tmp_path):
    svc = L.LicenceService(db, tmp_path / "licence.mzl", issuer.keys_path, machine=M)
    assert svc.status().state == "none"
    assert svc.install(issuer.licence(M)).state == "valid"
    assert svc.status().state == "valid"
    assert db.get("last_seen_date") == date.today().isoformat()
    # tampering with the stored file breaks it
    data = json.loads((tmp_path / "licence.mzl").read_text())
    data["body"]["valid_until"] = "2099-01-01"
    (tmp_path / "licence.mzl").write_text(json.dumps(data))
    assert svc.status().state == "invalid"
