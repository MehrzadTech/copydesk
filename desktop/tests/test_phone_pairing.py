"""Phone pairing v2: QR key or 6-digit code gives a lasting token; Wi-Fi discovery answers."""
import json
import socket
import urllib.error
import urllib.request

import pytest

from app.devices.phone_server import PhoneServer


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {}


@pytest.fixture
def server(tmp_path, db):
    paired = []
    srv = PhoneServer(tmp_path / "in", lambda *a: None, port=18775, db=db,
                      info=lambda: {"name": "COUNTER-PC", "shop": "Ali Photostate"}, discovery_port=18776,
                      on_paired=paired.append)
    srv.start()
    assert srv.error is None
    srv.paired = paired
    yield srv
    srv.stop()


BASE = "http://127.0.0.1:18775"


def test_code_pairing_gives_lasting_token(server, tmp_path, db):
    st, out = post(BASE + "/pair", {"code": "000000" if server.code != "000000" else "111111", "device_name": "X"})
    assert st == 403
    code = server.code
    st, out = post(BASE + "/pair", {"code": code, "device_name": "Redmi Note 12"})
    assert st == 200 and out["ok"] and out["shop"] == "Ali Photostate" and out["name"] == "COUNTER-PC"
    tok = out["token"]
    assert server.paired == ["Redmi Note 12"]
    assert server.code != code  # a code works once
    st, s = get(f"{BASE}/s/{tok}")
    assert st == 200 and s["device"] == "Redmi Note 12" and s["pc_id"] == server.pc_id
    # the token survives a new QR and a restart (same database)
    server.new_key()
    assert get(f"{BASE}/s/{tok}")[0] == 200
    server.stop()
    again = PhoneServer(tmp_path / "in", lambda *a: None, port=18775, db=db, discovery_port=None)
    again.start()
    try:
        assert again.pc_id == server.pc_id
        assert get(f"{BASE}/s/{tok}")[0] == 200
        dev = again.devices()[0]
        assert dev["name"] == "Redmi Note 12" and tok not in json.dumps(dev)  # only a hash is kept
        again.remove_device(dev["id"])
        assert get(f"{BASE}/s/{tok}")[0] == 403
    finally:
        again.stop()


def test_qr_key_pairing_and_wrong_tries_are_limited(server):
    st, out = post(BASE + "/pair", {"key": server.key, "device_name": "Tecno"})
    assert st == 200 and out["token"]
    for _ in range(5):
        st, _ = post(BASE + "/pair", {"code": "999999" if server.code != "999999" else "888888"})
        assert st == 403
    st, _ = post(BASE + "/pair", {"code": server.code})
    assert st == 429  # five wrong tries from this address in a minute


def test_expired_code_refused(server):
    server.code_expires = 0
    st, out = post(BASE + "/pair", {"code": server.code})
    assert st == 403 and "expired" in out["error"]


def test_hello_and_discovery(server):
    st, h = get(BASE + "/hello")
    assert st == 200 and h["app"] == "copydesk" and h["port"] == 18775
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(3)
    try:
        s.sendto(b"COPYDESK_DISCOVER", ("127.0.0.1", 18776))
        data, _ = s.recvfrom(1024)
    finally:
        s.close()
    info = json.loads(data)
    assert info["pc_id"] == server.pc_id and info["shop"] == "Ali Photostate"


def test_upload_with_token(server, tmp_path):
    got = []
    server.on_file = lambda p, side, dev: got.append((side, dev))
    tok = post(BASE + "/pair", {"key": server.key, "device_name": "Infinix"})[1]["token"]
    boundary = "XyZ"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"side\"\r\n\r\nfront\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.jpg\"\r\n"
            f"Content-Type: image/jpeg\r\n\r\n").encode() + b"\xff\xd8fake" + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"{BASE}/u/{tok}", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    assert b'"ok": true' in urllib.request.urlopen(req, timeout=5).read()
    assert got == [("front", "Infinix")]
