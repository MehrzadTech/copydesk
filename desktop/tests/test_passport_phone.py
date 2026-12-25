import time
import urllib.request

import numpy as np
import pytest

from app.modules.passport_photo import photo as P


def test_sheet_positions_fit():
    assert P.counts_that_fit(P.PASSPORT, P.PAPERS["4x6 photo paper"]) == [4, 6]
    for n in P.PASSPORT.sheets:
        for paper in P.PAPERS.values():
            if n not in P.counts_that_fit(P.PASSPORT, paper):
                continue
            pos = P.sheet_positions(n, P.PASSPORT, paper)
            assert len(pos) == n
            for x, y in pos:
                assert x >= 0 and y >= 0 and x + 35 <= paper[0] and y + 45 <= paper[1]


def test_crop_output_size_without_face():
    img = np.full((800, 600, 3), 200, np.uint8)
    info = P.detect_face(img)
    assert info.box is None and info.warnings
    out = P.crop_to_spec(img, info, P.PASSPORT, 300)
    assert out.shape[:2] == (round(45 / 25.4 * 300), round(35 / 25.4 * 300))


def test_crop_with_given_face_box():
    img = np.full((1200, 900, 3), 180, np.uint8)
    info = P.FaceInfo((350, 400, 200, 220))
    out = P.crop_to_spec(img, info, P.PASSPORT, 300)
    assert out.shape[:2] == (531, 413)


def test_phone_server_upload(tmp_path):
    from app.devices.phone_server import PhoneServer
    got = []
    srv = PhoneServer(tmp_path / "in", lambda p, side, dev: got.append((p, side)), port=18765)
    srv.start()
    assert srv.error is None
    try:
        url = srv.url("127.0.0.1")
        assert b"Take FRONT photo" in urllib.request.urlopen(url, timeout=5).read()
        boundary = "XyZ"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"side\"\r\n\r\nback\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.jpg\"\r\n"
                f"Content-Type: image/jpeg\r\n\r\n").encode() + b"\xff\xd8fakejpeg" + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(url.replace("/p/", "/u/"), data=body,
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        assert b'"ok": true' in urllib.request.urlopen(req, timeout=5).read()
        assert got and got[0][1] == "back" and got[0][0].exists()
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(url.replace(srv.key, "wrongkey"), timeout=5)
    finally:
        srv.stop()
