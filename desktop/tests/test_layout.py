from pathlib import Path

import cv2
import numpy as np
import pytest

from app.modules.cnic_copy import detect
from app.modules.cnic_copy import layout as L


def synthetic_card_photo(angle_pts=None):
    img = np.full((900, 1200, 3), (40, 35, 30), np.uint8)
    card = np.full((540, 856, 3), (200, 225, 240), np.uint8)
    cv2.putText(card, "SAMPLE SCHOOL CARD", (40, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (20, 20, 20), 3)
    src = np.array([[0, 0], [856, 0], [856, 540], [0, 540]], np.float32)
    dst = np.array(angle_pts or [[230, 160], [1010, 250], [960, 760], [180, 640]], np.float32)
    H = cv2.getPerspectiveTransform(src, dst)
    warp = cv2.warpPerspective(card, H, (1200, 900))
    mask = cv2.warpPerspective(np.full((540, 856), 255, np.uint8), H, (1200, 900))
    img[mask > 0] = warp[mask > 0]
    return img, dst


def test_back_mirrors_front_long_edge():
    p = L.Placement(14.4, 20, 85.6, 54)
    b = L.mirror_for_back(p)
    assert b.x == pytest.approx(210 - 14.4 - 85.6) and b.y == 20


def test_back_offsets_and_short_edge():
    p = L.Placement(10, 30, 85.6, 54)
    assert L.mirror_for_back(p, "auto_long", 0.5, -0.3).x == pytest.approx(114.4 + 0.5)
    s = L.mirror_for_back(p, "auto_short")
    assert s.x == 10 and s.y == pytest.approx(297 - 30 - 54)


@pytest.mark.parametrize("n", range(1, 11))
def test_grid_fits_page(n):
    pos = L.grid_positions(n, 85.6, 54)
    assert len(pos) == n
    for p in pos:
        assert 0 <= p.x and p.x + p.w <= 210 and 0 <= p.y and p.y + p.h <= 297
    # no overlaps
    for i, a in enumerate(pos):
        for b in pos[i + 1:]:
            assert a.x + a.w <= b.x + 1e-6 or b.x + b.w <= a.x + 1e-6 or a.y + a.h <= b.y + 1e-6 or b.y + b.h <= a.y + 1e-6


def test_too_many_cards_rejected():
    with pytest.raises(ValueError):
        L.duplex_layout(11, (85.6, 54))


def test_duplex_backs_land_behind_fronts():
    lay = L.duplex_layout(4, (85.6, 54))
    fronts = [p for p, _, _ in lay.pages[0]]
    backs = [p for p, _, _ in lay.pages[1]]
    for f, b in zip(fronts, backs):
        # holding the sheet up to the light, the back's mirror image covers the front exactly
        assert 210 - (b.x + b.w) == pytest.approx(f.x) and b.y == f.y


def test_detect_card_true_size():
    img, dst = synthetic_card_photo()
    r = detect.process_card(img)
    assert r.found and r.kind == "ID-1"
    assert r.image.shape[:2] == (round(54 / 25.4 * 300), round(85.6 / 25.4 * 300))
    # corners within 2 % of the true ones
    assert np.abs(r.corners - detect.order_corners(dst)).max() < 0.02 * 1200


def test_portrait_photo_is_rotated_to_landscape():
    img, _ = synthetic_card_photo([[400, 100], [760, 120], [740, 700], [380, 680]])
    r = detect.process_card(img, "ID-1")
    assert r.image.shape[1] > r.image.shape[0]


def test_pdf_and_docx_written(tmp_path):
    img, _ = synthetic_card_photo()
    card = detect.process_card(img).image
    lay = L.duplex_layout(2, (85.6, 54))
    pdf = L.render_pdf(lay, card, card, tmp_path / "id.pdf")
    from pypdf import PdfReader
    rd = PdfReader(str(pdf))
    assert len(rd.pages) == 2
    w, h = float(rd.pages[0].mediabox.width), float(rd.pages[0].mediabox.height)
    assert w == pytest.approx(210 / 25.4 * 72, abs=0.5) and h == pytest.approx(297 / 25.4 * 72, abs=0.5)
    docx = L.render_docx(lay, card, card, tmp_path / "id.docx")
    import docx as d
    doc = d.Document(str(docx))
    assert len(doc.sections) == 2 and len(doc.tables) == 2


def test_stamp_changes_image():
    img, _ = synthetic_card_photo()
    card = detect.process_card(img).image
    st = L.apply_stamp(card, "For bank account only, 25-12-2026")
    assert st.shape == card.shape and np.abs(st.astype(int) - card.astype(int)).sum() > 0


def test_rows_show_front_and_back_on_each_face():
    lay = L.duplex_layout(8, (85.6, 54))
    for page in lay.pages:
        rows = {}
        for p, side, _ in page:
            rows.setdefault(p.y, {})[p.x] = side
        # front on the left, back on the right, in all four rows of both faces
        assert len(rows) == 4 and all([r[x] for x in sorted(r)] == ["front", "back"] for r in rows.values())
    for (f, s1, _), (b, s2, _) in zip(*lay.pages):
        assert {s1, s2} == {"front", "back"} and 210 - (b.x + b.w) == pytest.approx(f.x, abs=0.01)


def test_four_sets_on_one_page_and_fronts_only():
    page = L.same_page_layout(4, (85.6, 54)).pages[0]
    assert [s for _, s, _ in page] == ["front", "back"] * 4
    assert all(s == "front" for _, s, _ in L.fronts_layout(4, (85.6, 54)).pages[0])


@pytest.mark.parametrize("mode, back, copies, pages, sheets", [
    ("same_page", True, 1, 1, 1), ("same_page", True, 5, 1, 1), ("same_page", True, 6, 2, 2), ("same_page", True, 123, 25, 25),
    ("duplex", True, 1, 2, 1), ("duplex", True, 23, 6, 3), ("same_page", False, 12, 2, 2)])
def test_any_number_of_copies(mode, back, copies, pages, sheets):
    job = L.copies_job(copies, (85.6, 54), mode, back)
    placed = [side for page in job.layout.pages for _, side, _ in page]
    assert placed.count("front") == copies and placed.count("back") == (copies if back else 0)
    assert len(job.layout.pages) == pages and job.sheets == sheets
    # what goes to the printer: the same number again, with full sheets sent as copies of one sheet
    printed = [side for run, times in job.print_runs for _ in range(times) for i in run for _, side, _ in job.layout.pages[i]]
    assert sorted(printed) == sorted(placed) and len(job.print_runs) <= 2


def test_big_cards_take_a_page_each():
    job = L.copies_job(2, (190, 190))
    assert [[s for _, s, _ in p] for p in job.layout.pages] == [["front"], ["back"]] * 2
