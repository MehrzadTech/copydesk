"""Every control on the Passport photo screen, on a real face (NASA portrait of Eileen Collins, public domain)."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.modules.passport_photo import photo as P

FACE = Path(__file__).parent / "fixtures" / "face-nasa.jpg"
BLUE = P.BACKGROUNDS["Royal blue"]


@pytest.fixture(scope="module")
def face():
    return cv2.imread(str(FACE))


def turned(img, deg):
    h, w = img.shape[:2]
    return cv2.warpAffine(img, cv2.getRotationMatrix2D((220, 120), deg, 1.0), (w, h), borderMode=cv2.BORDER_REPLICATE)


# ---- the photo itself

def test_face_eyes_and_tilt(face):
    info = P.detect_face(face)
    x, y, w, h = info.box
    assert 160 < x < 200 and 50 < y < 90 and 165 < y + h < 190
    assert 2 < info.tilt_deg < 4.5                        # she holds her head a little to one side
    for deg in (-12, 12):
        t = P.detect_face(turned(face, deg))
        assert abs(t.tilt_deg - info.tilt_deg + deg) < 2 and any("tilted" in m for m in t.warnings)
        assert abs(P.straighten(turned(face, deg), t)[1].tilt_deg) < 1.5


def test_big_phone_photo_gives_the_same_face(face):
    a, b = P.detect_face(face).box, P.detect_face(cv2.resize(face, None, fx=7, fy=7)).box
    assert all(abs(p - q / 7) < 6 for p, q in zip(a, b))


def test_background_goes_and_the_person_stays(face):
    info = P.detect_face(face)
    m = P.person_mask(face, info)
    assert m[120, 220] > 0.99 and m[40, 215] > 0.9        # face and hair
    assert m[60, 60] < 0.01 and m[60, 330] < 0.01         # flag and wall
    out = P.crop_to_spec(face, info, P.PASSPORT, mask=m, colour=BLUE)
    assert np.abs(out[:6].astype(int) - BLUE).max() <= 2 and np.abs(out[:200, :6].astype(int) - BLUE).max() <= 2


@pytest.mark.parametrize("spec", [P.PASSPORT, *P.EXTRA_SPECS], ids=lambda s: s.name)
def test_head_size_is_inside_the_rule(face, spec):
    info = P.detect_face(face)
    P.person_mask(face, info)
    assert spec.face_min <= P.head_ratio(info, spec) <= spec.face_max
    left, top, w, h = P.crop_box(face.shape[:2], info, spec)
    crown, chin = info.head
    assert top < crown and chin < top + h                 # nothing of the head is cut


def test_space_outside_the_picture_takes_the_background_colour(face):
    tight = face[8:, :]                                   # almost no room above the hair
    info = P.detect_face(tight)
    out = P.crop_to_spec(tight, info, P.PASSPORT, zoom=0.6, mask=P.person_mask(tight, info), colour=BLUE)
    assert np.abs(out[:20].astype(int) - BLUE).max() <= 2


def test_dress_stays_below_the_chin(face):
    info = P.detect_face(face)
    m = P.person_mask(face, info)
    plain = P.crop_to_spec(face, info, P.PASSPORT, zoom=0.7, mask=m, colour=BLUE)
    for d in P.DRESSES[1:]:
        out = P.crop_to_spec(face, info, P.PASSPORT, zoom=0.7, mask=m, colour=BLUE, dress=d)
        diff = np.abs(out.astype(int) - plain).max(axis=2) > 8
        left, top, w, h = P.crop_box(face.shape[:2], info, P.PASSPORT, zoom=0.7)
        chin = int((info.head[1] - top) / h * out.shape[0])
        assert not diff[:chin - 6].any() and diff[chin + 40:].mean() > 0.4, d


def test_every_size_has_a_sheet_on_every_paper():
    for spec in (P.PASSPORT, *P.EXTRA_SPECS):
        for paper in P.PAPERS.values():
            assert P.counts_that_fit(spec, paper), (spec.name, paper)


# ---- the screen

@pytest.fixture
def desk(home, db, issuer, qapp, monkeypatch, face):
    from app.devices import printers
    from app.licence.licence import LicenceService
    from app.ui import theme as T
    from app.ui.context import AppContext
    from app.ui.screens import passport as S
    said, sent = [], []
    monkeypatch.setattr(T, "warn", lambda p, t, title="": said.append(t))
    monkeypatch.setattr(T, "info", lambda p, t, title="": said.append(t))
    monkeypatch.setattr(printers, "print_pdf", lambda *a, **k: sent.append(a))
    lic = LicenceService(db, keys_path=issuer.keys_path)
    assert lic.install(issuer.licence(lic.machine, plan="pro")).can_work
    ctx = AppContext(db=db, licence=lic)
    scr = S.PassportScreen(ctx, lambda key, **k: sent.append((key, k)))
    scr.said, scr.sent = said, sent
    scr.show()
    scr._captured(face, "photo", "file")
    yield scr
    scr.close()
    scr.deleteLater()
    ctx.shutdown()
    ctx.catalog.close()


def bill(scr):
    from app.modules.bills import counter as C
    return [(i["service_code"], i["qty"]) for i in C.items(scr.ctx.db, scr.ctx.job_id)]


def press_print(scr, monkeypatch, copies=1, colour=True):
    from app.ui.screens import passport as S

    class Dialog:
        opts = {"printer": "P1", "copies": copies, "colour": colour, "paper": ""}

        def __init__(self, *a, **k):
            pass

        def exec(self):
            return True
    monkeypatch.setattr(S, "PrintOptions", Dialog)
    scr._print()


def test_every_control_changes_the_photo(desk, qapp):
    from PySide6.QtWidgets import QPushButton
    seen = desk.final.copy()

    def changed():
        nonlocal seen
        new = desk.final.shape != seen.shape or np.abs(desk.final.astype(int) - seen).max() > 8
        seen = desk.final.copy()
        return new
    for i in [*range(2, desk.white.count()), 0]:
        desk.white.setCurrentIndex(i)
        assert changed(), desk.white.currentText()
    for i in [*range(1, desk.dress.count()), 0]:
        desk.dress.setCurrentIndex(i)
        assert changed(), desk.dress.currentText()
    start = desk.final.copy()
    by_text = {b.text(): b for b in desk.findChildren(QPushButton)}
    for t in ("▲", "◀", "▶", "▼", "＋", "－"):
        by_text[t].click()
        assert changed(), t
    by_text["＋"].click()
    by_text["Reset"].click()
    assert np.array_equal(desk.final, start)
    for i in range(desk.spec.count()):
        desk.spec.setCurrentIndex(i)
        s = desk.spec.currentData()
        assert desk.final.shape[:2] == (round(s.height_mm / 25.4 * 300), round(s.width_mm / 25.4 * 300))
        assert desk.count.currentData()


def test_straighten_can_be_switched_off(desk, face):
    desk._captured(turned(face, -10), "photo", "file")
    assert abs(desk.info.tilt_deg) < 3
    desk.straight.setChecked(False)
    assert abs(desk.info.tilt_deg) > 7
    desk.straight.setChecked(True)
    assert abs(desk.info.tilt_deg) < 3


def test_sheet_preview_follows_paper_and_count(desk):
    a = desk.sheet.pixmap().toImage()
    desk.count.setCurrentIndex(desk.count.count() - 1)
    b = desk.sheet.pixmap().toImage()
    desk.paper.setCurrentText("4x6 photo paper")
    c = desk.sheet.pixmap().toImage()
    assert a != b and b.size() != c.size()


def test_saved_then_printed_sheet_is_billed_once(desk, monkeypatch):
    desk._save_sheet()
    desk._save_sheet()
    assert bill(desk) == [("passport_set", 1)]
    press_print(desk, monkeypatch, copies=3, colour=False)
    assert bill(desk) == [("passport_set", 3)]
    path, printer, colour, _, copies = desk.sent[-1]
    assert path.exists() and (printer, colour, copies) == ("P1", False, 3)
    press_print(desk, monkeypatch)                        # the customer wants one more
    assert bill(desk) == [("passport_set", 3), ("passport_set", 1)]


def test_failed_print_is_not_billed_twice(desk, monkeypatch):
    from app.devices import printers

    def broken(*a, **k):
        raise printers.PrintError("No paper")
    good = printers.print_pdf
    monkeypatch.setattr(printers, "print_pdf", broken)
    press_print(desk, monkeypatch, copies=2)
    assert "No paper" in desk.said[-1]
    monkeypatch.setattr(printers, "print_pdf", good)
    press_print(desk, monkeypatch, copies=2)
    assert bill(desk) == [("passport_set", 2)]


@pytest.mark.parametrize("kind,ending", [("JPG picture (*.jpg)", ".jpg"), ("PDF sheet (*.pdf)", ".pdf"),
                                         ("Word document (*.docx)", ".docx")])
def test_save_as_keeps_the_chosen_kind(desk, tmp_path, monkeypatch, kind, ending):
    from PySide6.QtWidgets import QFileDialog
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "Photo 1"), kind))
    desk._save_as()
    out = tmp_path / f"Photo 1{ending}"
    assert out.stat().st_size > 5000
    assert out.read_bytes()[:2] == {".jpg": b"\xff\xd8", ".pdf": b"%P", ".docx": b"PK"}[ending]


def test_whatsapp_and_portal_get_the_finished_photo(desk, monkeypatch):
    from app import whatsapp as WA
    from app.ui.screens import extra
    got = []
    monkeypatch.setattr(extra, "_ask_number", lambda *a: "923001234567")
    monkeypatch.setattr(WA, "open_chat", lambda *a: got.append(a))
    monkeypatch.setattr(WA, "copy_file", lambda p: got.append(p))
    desk._whatsapp()
    assert got[0].exists() and got[1][0] == "923001234567"
    desk._to_portal()
    key, args = desk.sent[-1]
    assert key == "portal" and np.array_equal(args["image"], desk.final)


def test_clear_and_no_photo(desk):
    desk._clear()
    assert desk.final is None and desk.src is None
    for act in (desk._save_sheet, desk._print, desk._whatsapp, desk._save_as, desk._to_portal):
        desk.said.clear()
        act()
        assert desk.said == ["Take or import a photo first."]


def test_picture_without_a_face_still_crops(desk):
    desk._captured(np.full((600, 800, 3), 120, np.uint8), "photo", "file")
    assert desk.final.shape == (531, 413, 3) and "No face" in desk.warns.text()
    desk.dress.setCurrentIndex(1)
