import base64
import hashlib
import json
import zipfile

import cv2
import numpy as np
import pytest

from app.modules.forms import forms as F
from app.modules.pvc_copy import pvc
from app.modules.urdu_typing.phonetic import transliterate


def test_forms_loaded_and_searchable(catalog):
    assert catalog.val("SELECT COUNT(*) FROM template") >= 20
    assert any(t.language == "ur" for t in F.search(catalog, "halaf nama"))
    assert F.search(catalog, "darkhwast")


def test_fill_blanks_and_unknown_left_blank(catalog):
    t = [x for x in F.search(catalog, "leave") if x.id == "app-student-leave-en"][0]
    v = F.default_values(t)
    v["student_name"] = "Sample Student"
    text = F.fill(t, v)
    assert "Sample Student" in text and "{" not in text
    assert "____" in text  # empty fields show a blank line


def test_docx_written_rtl(catalog, tmp_path):
    t = [x for x in F.search(catalog, "", language="ur")][0]
    out = F.render_docx(t, F.fill(t, F.default_values(t)), tmp_path / "f.docx")
    with zipfile.ZipFile(out) as z:
        assert "<w:bidi" in z.read("word/document.xml").decode()


def test_forms_pdf_qt(catalog, tmp_path, qapp):
    from app.modules.forms import render_qt
    t = [x for x in F.search(catalog, "", language="ur")][0]
    out = render_qt.render_pdf(t, F.fill(t, F.default_values(t)), tmp_path / "f.pdf")
    assert out.stat().st_size > 2000


def test_phonetic():
    assert transliterate("pakstan") == "پاکستان"
    assert transliterate("12") == "12"


def green_card():
    img = np.full((540, 856, 3), (120, 190, 120), np.uint8)  # green, like an official ID
    return img


def test_pvc_blocks_green_official_layout(catalog):
    pats = [(r["kind"], r["value"]) for r in catalog.q("SELECT kind, value FROM blocked_pattern")]
    res = pvc.check_official([green_card()], pats)
    assert res.blocked and "green" in res.reasons[0]


def test_pvc_blocks_mrz(catalog):
    img = np.full((540, 856, 3), 245, np.uint8)
    for y in (430, 480):
        cv2.putText(img, "P<PAKSAMPLE<<NAME<<<<<<<<<<<<<<<<<<<<<", (20, y), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (20, 20, 20), 2)
    pats = [(r["kind"], r["value"]) for r in catalog.q("SELECT kind, value FROM blocked_pattern")]
    assert pvc.check_official([img], pats).blocked


def test_pvc_allows_plain_school_card(catalog):
    img = np.full((540, 856, 3), (230, 200, 160), np.uint8)
    cv2.putText(img, "City School", (40, 90), cv2.FONT_HERSHEY_SIMPLEX, 2, (40, 20, 10), 3)
    pats = [(r["kind"], r["value"]) for r in catalog.q("SELECT kind, value FROM blocked_pattern")]
    assert not pvc.check_official([img], pats).blocked


def test_signed_pack(catalog, issuer, tmp_path):
    from app.licence.licence import load_issuer_keys
    from app.sync import packs
    keys = load_issuer_keys(issuer.keys_path)
    cat_bytes = open(catalog.path, "rb").read()
    manifest = {"pack_version": "t1", "issuer_key_id": issuer.key_id,
                "files": {"catalog.db": hashlib.sha256(cat_bytes).hexdigest()}}
    mb = json.dumps(manifest).encode()
    good = tmp_path / "good.mzpack"
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("manifest.json", mb)
        z.writestr("manifest.sig", base64.b64encode(issuer.key.sign(mb)))
        z.writestr("catalog.db", cat_bytes)
    assert packs.apply_pack(good, tmp_path / "new.db", keys)["pack_version"] == "t1"
    bad = tmp_path / "bad.mzpack"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("manifest.json", mb)
        z.writestr("manifest.sig", base64.b64encode(issuer.key.sign(mb)))
        z.writestr("catalog.db", cat_bytes + b"tampered")
    with pytest.raises(packs.PackError):
        packs.verify_pack(bad, keys)
