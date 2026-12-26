"""Licence safety: PC clock set back, edited records, signed server time and the offline limit."""
import base64
import json
from datetime import date, datetime, timedelta, timezone

from app.licence import licence as L
from app.licence.timeguard import K_ANCHOR, K_TICKET, TimeGuard, second_paths

M = "ABCD-EFGH-IJKL-MNOP"
UTC = timezone.utc


def ticket(issuer, at: datetime, machine=M):
    body = {"kind": "time", "machine_fingerprint": machine, "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"), "issuer_key_id": issuer.key_id}
    return {"body": body, "signature": base64.b64encode(issuer.key.sign(L.canonical(body))).decode()}


def svc(db, issuer, tmp_path):
    return L.LicenceService(db, tmp_path / "licence.mzl", issuer.keys_path, machine=M)


def test_clock_set_back_is_refused(issuer, db, tmp_path):
    s = svc(db, issuer, tmp_path)
    assert s.install(issuer.licence(M)).can_work
    now = datetime.now(UTC)
    assert s.status(now=now).can_work
    st = s.status(now=now - timedelta(days=3))
    assert st.state == "clock" and not st.can_work
    assert s.status(now=now - timedelta(hours=2)).can_work   # small drift is fine
    assert s.status(now=now).can_work                         # back to the right time: works again


def test_edited_anchor_is_noticed_and_a_server_ticket_repairs_it(issuer, db, tmp_path):
    s = svc(db, issuer, tmp_path)
    s.install(issuer.licence(M))
    v = json.loads(db.get(K_ANCHOR))
    v["t"] = "2020-01-01T00:00:00Z"            # someone winds the saved time back
    db.set(K_ANCHOR, json.dumps(v))
    st = s.status()
    assert st.state == "clock" and "changed" in st.message
    assert s.guard.accept_ticket(ticket(issuer, datetime.now(UTC)))
    assert s.status().can_work


def test_deleting_local_copies_still_leaves_the_second_copy_and_records(issuer, db, tmp_path):
    s = svc(db, issuer, tmp_path)
    s.install(issuer.licence(M))
    future = datetime.now(UTC) + timedelta(days=10)
    assert s.status(now=future).can_work           # PC once ran 10 days ahead
    db.set(K_ANCHOR, None)                         # delete the database copy
    assert s.status(now=datetime.now(UTC)).state == "clock", "the second copy still remembers"
    for p in second_paths():
        p.unlink()
    db.exec("UPDATE audit_log SET at = '2020-01-01 00:00:00'")
    assert s.status(now=datetime.now(UTC)).can_work   # all copies gone: only then the clock is trusted again


def test_forged_or_foreign_tickets_are_ignored(issuer, db, tmp_path):
    from tests.conftest import Issuer
    s = svc(db, issuer, tmp_path)
    (tmp_path / "other").mkdir()
    other = Issuer(tmp_path / "other", key_id="test-key")   # same key name, different key
    assert not s.guard.accept_ticket(ticket(other, datetime.now(UTC)))
    assert not s.guard.accept_ticket(ticket(issuer, datetime.now(UTC), machine="ZZZZ-ZZZZ-ZZZZ-ZZZZ"))
    t = ticket(issuer, datetime.now(UTC))
    t["body"]["at"] = "2099-01-01T00:00:00Z"
    assert not s.guard.accept_ticket(t)
    assert db.get(K_TICKET) is None


def test_cloud_licence_needs_an_online_check_every_30_days(issuer, db, tmp_path):
    s = svc(db, issuer, tmp_path)
    issued = date.today() - timedelta(days=40)
    lic = issuer.licence(M, issued=issued, until=date.today() + timedelta(days=300), licence_id="lic_1", max_offline_days=30)
    s.path.write_text(json.dumps(lic))
    st = s.status()
    assert st.state == "offline" and not st.can_work and "30 days" in st.message
    # An online check gives a signed server time; work goes on.
    assert s.guard.accept_ticket(ticket(issuer, datetime.now(UTC) - timedelta(days=25)))
    st = s.status()
    assert st.can_work and "within 5 day(s)" in st.message
    assert s.guard.accept_ticket(ticket(issuer, datetime.now(UTC)))
    st = s.status()
    assert st.can_work and "internet" not in st.message


def test_licence_without_the_offline_rule_keeps_working_offline(issuer, db, tmp_path):
    s = svc(db, issuer, tmp_path)
    s.path.write_text(json.dumps(issuer.licence(M, issued=date.today() - timedelta(days=200))))
    assert s.status().can_work


def test_guard_alone(db, issuer, tmp_path):
    g = TimeGuard(db, M, L.load_issuer_keys(issuer.keys_path), paths=[tmp_path / "s.dat"], use_registry=False)
    now = datetime.now(UTC)
    assert g.check(now).ok
    assert (tmp_path / "s.dat").exists()
    assert g.check(now - timedelta(days=1)).state == "clock"
