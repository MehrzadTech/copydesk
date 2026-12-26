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
        raw = e.read() or b"{}"
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"text": raw.decode(errors="replace")}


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


def test_phone_sends_documents_to_print_inbox(server, tmp_path):
    docs = []
    server.on_document = lambda p, dev: docs.append((p, dev))
    tok = post(BASE + "/pair", {"key": server.key, "device_name": "Owner phone"})[1]["token"]

    def send(name, data, side="file"):
        boundary = "B0und"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"side\"\r\n\r\n{side}\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(f"{BASE}/u/{tok}", data=body,
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    assert send("Admission form.pdf", b"%PDF-1.4 fake") == 200
    assert send("Admission form.pdf", b"%PDF-1.4 fake2") == 200
    assert send("../../evil.docx", b"PK") == 200
    assert send("virus.exe", b"MZ") == 415
    assert send("photo.pdf", b"%PDF", side="front") == 415  # the camera path still takes pictures only
    names = sorted(p.name for p, _ in docs)
    assert names == ["Admission form (2).pdf", "Admission form.pdf", "evil.docx"]
    assert all(p.parent == server.docs_dir for p, _ in docs) and docs[0][1] == "Owner phone"


def test_print_inbox_open_files_and_phone_folder(qapp, home, db, tmp_path, monkeypatch):
    from app import config
    from app.ui.context import AppContext
    from app.ui.screens.print_inbox import PrintInboxScreen
    import app.ui.screens.print_inbox as PI
    ctx = AppContext(db=db)
    scr = PrintInboxScreen(ctx, lambda *a, **k: None)
    mine = tmp_path / "from whatsapp.pdf"
    mine.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(PI.QFileDialog, "getOpenFileNames", staticmethod(lambda *a, **k: ([str(mine)], "")))
    scr.open_files()
    (config.phone_docs_dir() / "sent from phone.jpg").write_bytes(b"\xff\xd8x")
    import os, time
    old = time.time() - 10
    os.utime(config.phone_docs_dir() / "sent from phone.jpg", (old, old))
    scr.files = []
    scr.rescan()
    shown = [scr.table.item(r, 2).data(0x0100) for r in range(scr.table.rowCount())]
    assert str(mine) in shown
    assert str(config.phone_docs_dir() / "sent from phone.jpg") in shown


def test_owner_phone_sends_activation_key_and_reads_licence(server):
    seen = []

    def activate(key):
        seen.append(key)
        return {"ok": True, "message": "Activated online: Counter.", "state": "valid", "days_left": 30}

    server.on_activate = activate
    server.licence_info = lambda: {"state": "valid", "plan": "counter", "days_left": 30}
    tok = post(BASE + "/pair", {"key": server.key, "device_name": "Owner phone"})[1]["token"]
    st, out = post(BASE + "/a/" + tok, {"activation_key": "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"})
    assert st == 200 and out["ok"] and seen == ["AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"]
    st, out = post(BASE + "/a/" + tok, {"activation_key": "short"})
    assert st == 400
    st, _ = post(BASE + "/a/" + server.key, {"activation_key": "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"})
    assert st == 403, "the pairing page key can't activate; only a paired phone"
    st, _ = post(BASE + "/a/not-a-token", {"activation_key": "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"})
    assert st == 403
    st, info = get(BASE + "/l/" + tok)
    assert st == 200 and info["plan"] == "counter"
