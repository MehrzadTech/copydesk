"""Every control on the Passport photo screen, on a real face (NASA portrait of Eileen Collins, public domain)."""
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.modules.passport_photo import photo as P

FACE = Path(__file__).parent / "fixtures" / "face-nasa.jpg"
BLUE = P.BACKGROUNDS["Royal blue"]
ALL = [P.PASSPORT, *P.PAKISTAN_SPECS, *P.EXTRA_SPECS, P.custom_spec(60, 40), P.custom_spec(45, 60)]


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
    p = P.find_person(face, info)
    m = p.cut(p.mask, 0, 0, 512, 512, (512, 512))
    assert m[120, 220] > 0.99 and m[40, 215] > 0.9        # face and hair
    assert m[60, 60] < 0.01 and m[60, 330] < 0.01         # flag and wall
    out = P.crop_to_spec(face, info, P.PASSPORT, person=p, colour=BLUE)
    assert np.abs(out[:6].astype(int) - BLUE).max() <= 2 and np.abs(out[:200, :6].astype(int) - BLUE).max() <= 2


@pytest.mark.parametrize("spec", ALL, ids=lambda s: s.name)
def test_head_size_is_inside_the_rule(face, spec):
    info = P.detect_face(face)
    P.find_person(face, info)
    assert spec.face_min <= P.head_ratio(info, spec) <= spec.face_max
    left, top, w, h = P.crop_box(face.shape[:2], info, spec)
    crown, chin = info.head
    assert top < crown and chin < top + h                 # nothing of the head is cut


def test_space_outside_the_picture_takes_the_background_colour(face):
    tight = face[8:, :]                                   # almost no room above the hair
    info = P.detect_face(tight)
    out = P.crop_to_spec(tight, info, P.PASSPORT, zoom=0.6, person=P.find_person(tight, info), colour=BLUE)
    assert np.abs(out[:20].astype(int) - BLUE).max() <= 2


def test_dress_stays_below_the_chin(face):
    info = P.detect_face(face)
    p = P.find_person(face, info)
    plain = P.crop_to_spec(face, info, P.PASSPORT, zoom=0.7, person=p, colour=BLUE)
    left, top, w, h = P.crop_box(face.shape[:2], info, P.PASSPORT, zoom=0.7)
    k = plain.shape[0] / h
    x, y, fw, fh = info.box
    x0, x1, y0, chin = (int(v * k) for v in (x + 0.25 * fw - left, x + 0.75 * fw - left, y - top, info.head[1] - top))
    for d in list(P.DRESSES)[1:]:
        out = P.crop_to_spec(face, info, P.PASSPORT, zoom=0.7, person=p, colour=BLUE, dress=d)
        diff = np.abs(out.astype(int) - plain).max(axis=2) > 8
        assert diff[y0:chin - 25, x0:x1].mean() < 0.005 and diff[chin + 40:].mean() > 0.4, d


def test_every_size_has_a_sheet_on_every_paper():
    for spec in ALL:
        for paper in P.PAPERS.values():
            assert P.counts_that_fit(spec, paper), (spec.name, paper)


@pytest.mark.parametrize("turns", [1, 2, 3])
def test_sideways_photo_is_turned_upright(face, turns):
    assert np.array_equal(P.upright(np.rot90(face, turns).copy()), face)


def test_dark_or_tilted_photo_is_not_turned(face):
    for img in ((face * 0.3).astype(np.uint8), turned(face, -15), turned(face, 15)):
        assert P.upright(img) is img


def test_uneven_light_is_evened_and_the_background_stays_plain(face):
    ramp = np.interp(np.arange(face.shape[1]), [180, 260], [1.0, 0.55])[None, :, None]
    dark = (face * ramp).astype(np.uint8)
    info = P.detect_face(dark)
    assert P.SHADE in info.warnings
    p = P.find_person(dark, info)

    def sides(img):
        i = P.detect_face(img)
        x, y, w, h = i.box
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[y + h // 2:y + 3 * h // 4]
        return g[:, x + w // 6:x + w // 3].mean() - g[:, x + 2 * w // 3:x + 5 * w // 6].mean()
    a, b = (P.crop_to_spec(dark, info, P.PASSPORT, person=p, colour=BLUE, light=on) for on in (False, True))
    assert abs(sides(b)) < 0.6 * abs(sides(a))
    assert np.abs(b[:6].astype(int) - BLUE).max() <= 2


def test_border_is_black_and_keeps_the_size():
    img = np.full((531, 413, 3), 200, np.uint8)
    out = P.with_border(img)
    assert out.shape == img.shape and (img == 200).all()
    for edge in (out[:4], out[-4:], out[:, :4], out[:, -4:]):
        assert not edge.any()
    assert (out[10:-10, 10:-10] == 200).all()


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
    desk.light.setChecked(False)
    assert changed()
    for i in range(desk.spec.count() - 1):                # the last one asks for a size
        desk.spec.setCurrentIndex(i)
        s = desk.spec.currentData()
        assert desk.final.shape[:2] == (round(s.height_mm / 25.4 * 300), round(s.width_mm / 25.4 * 300))
        assert desk.count.currentData()


def test_passport_is_the_default_and_a_blue_form_does_not_leave_it_blue(desk):
    assert desk.spec.currentIndex() == 0 and (desk._spec.width_mm, desk._spec.height_mm) == (35, 45)
    i = next(i for i in range(desk.spec.count()) if "blue" in desk.spec.itemText(i))
    desk.spec.setCurrentIndex(i)
    assert desk.white.currentText() == "Light blue background"
    desk.spec.setCurrentIndex(0)
    assert desk.white.currentText() == "White background"


def test_any_other_size(desk, monkeypatch):
    last = desk.spec.count() - 1
    monkeypatch.setattr(desk, "_ask_size", lambda: None)
    desk.spec.setCurrentIndex(last)
    assert desk.spec.currentIndex() == 0                  # cancelled: the old size stays
    monkeypatch.setattr(desk, "_ask_size", lambda: (50.8, 76.2))
    desk.spec.setCurrentIndex(last)
    assert desk.final.shape == (900, 600, 3) and "50.8 x 76.2" in desk.spec.currentText()
    desk.paper.setCurrentText("4x6 photo paper")
    monkeypatch.setattr(desk, "_ask_size", lambda: (190, 280))
    desk.spec.setCurrentIndex(desk.spec.count() - 1)
    assert desk.paper.currentText() == "A4" and desk.count.currentData() == 1


def test_border_goes_on_prints_but_not_on_the_portal(desk, monkeypatch):
    assert desk.photo is desk.final and not desk.border.isChecked()
    desk.border.setChecked(True)
    assert not desk.photo[0].any() and desk.final[0].any()
    path = desk._photo_file()
    assert cv2.imread(str(path))[:3].max() < 30
    desk._to_portal()
    assert np.array_equal(desk.sent[-1][1]["image"], desk.final)
    assert desk.ctx.db.get("photo_border") == "1"         # remembered for the next customer


def test_arrows_can_move_the_dress(desk):
    from PySide6.QtWidgets import QPushButton
    assert desk.move_dress.isHidden()
    desk.dress.setCurrentIndex(2)
    assert not desk.move_dress.isHidden()
    desk.move_dress.setChecked(True)
    start = desk.final.copy()
    by_text = {b.text(): b for b in desk.findChildren(QPushButton)}
    for t in ("▲", "◀", "▶", "▼", "＋", "－"):
        was = desk.final.copy()
        by_text[t].click()
        assert not np.array_equal(desk.final, was), t
        assert np.abs(desk.final[:300].astype(int) - start[:300]).max() < 3, t      # the face does not move
    by_text["Reset"].click()
    assert np.array_equal(desk.final, start)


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
