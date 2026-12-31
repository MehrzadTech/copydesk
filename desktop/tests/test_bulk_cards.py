"""Bulk ID cards: the list, the photos, the block on official-looking cards, the paper and the bill."""
import json
import shutil
from pathlib import Path

import pytest

from app.modules.id_cards import guard
from app.modules.id_cards import roster as R

FACE = Path(__file__).parent / "fixtures" / "face-nasa.jpg"


def xlsx(path, rows):
    from openpyxl import Workbook
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(str(path))
    return path


# ---------------------------------------------------------------- the list

def test_reads_a_school_list_as_schools_write_it(tmp_path):
    from datetime import datetime
    s = R.read(xlsx(tmp_path / "a.xlsx", [
        ["Sunrise Public School"], [], ["S.No", "Student Name", "Father's Name", "Roll No.", "Class", "Mobile No", "D.O.B", "B-Form No"],
        [1, " Ali  Raza ", "Raza Khan", 7.0, "5th", 3001234567, datetime(2015, 8, 14), "45201-1234567-1"], [None] * 8,
        [2, "Sana", "Bilal", 8, "5th", "0311-7654321", None, None]]))
    a, b = R.people(s)
    assert a.values == {"name": "Ali Raza", "father": "Raza Khan", "number": "7", "role": "5th", "phone": "03001234567", "dob": "14-08-2015"}
    assert b.get("phone") == "0311-7654321" and s.cnic_columns == [7]


def test_urdu_and_csv_lists(tmp_path):
    (tmp_path / "u.csv").write_text("نام,ولدیت,رول نمبر\nعلی,رضا,12\n", encoding="utf-8-sig")
    assert R.people(R.read(tmp_path / "u.csv"))[0].values == {"name": "علی", "father": "رضا", "number": "12"}
    (tmp_path / "s.csv").write_text("Name;Designation;Department\nSara;Clerk;Accounts\n")
    assert R.people(R.read(tmp_path / "s.csv"))[0].values == {"name": "Sara", "role": "Clerk", "section": "Accounts"}


def test_a_cnic_column_without_a_heading_is_found_by_its_numbers(tmp_path):
    s = R.read(xlsx(tmp_path / "a.xlsx", [["Name", "Employee No"], ["Ali", "4520112345671"], ["Sana", "45201-7654321-2"]]))
    assert s.cnic_columns == [1] and "number" not in s.columns


@pytest.mark.parametrize("name, make", [
    ("a.xls", lambda p: p.write_bytes(b"x")), ("a.pdf", lambda p: p.write_bytes(b"x")), ("a.xlsx", lambda p: p.write_bytes(b"not excel")),
    ("b.xlsx", lambda p: xlsx(p, [["Name", "Class"]])), ("c.xlsx", lambda p: xlsx(p, [])), ("d.xlsx", lambda p: xlsx(p, [["x", "y"], [1, 2]])),
    ("e.csv", lambda p: p.write_bytes(b""))])
def test_problem_lists_say_why(tmp_path, name, make):
    make(tmp_path / name)
    with pytest.raises(R.ListError):
        R.read(tmp_path / name)


def test_blank_list_reads_back(tmp_path):
    from openpyxl import load_workbook
    p = R.blank_list(tmp_path / "blank.xlsx")
    wb = load_workbook(str(p))
    wb.active["A2"], wb.active["C2"] = "Ali", "0042"
    wb.save(str(p))
    s = R.read(p)
    assert set(s.columns) == {f.key for f in R.FIELDS} and R.people(s)[0].values == {"name": "Ali", "number": "0042"}


# ---------------------------------------------------------------- photos

def person(**v):
    return R.Person(v)


def names(crowd):
    return [p.photo and p.photo.relative_to(p.photo.parents[1]).as_posix() for p in crowd]


def files(tmp_path, *paths):
    for p in paths:
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_bytes(b"x")
    return R.photos_in(tmp_path)


def test_photos_match_by_column_number_then_name(tmp_path):
    crowd = [person(name="A", photo="DSC_9.JPG"), person(name="B", number="7"), person(name="Sana Bibi"), person(name="Nobody", number="99")]
    assert R.match_photos(crowd, files(tmp_path / "p", "dsc_9.jpg", "007.jpg", "sana_bibi.png", "extra.jpg", "notes.txt")) == 3
    assert names(crowd) == ["p/dsc_9.jpg", "p/007.jpg", "p/sana_bibi.png", None]


def test_a_doubtful_photo_is_never_guessed(tmp_path):
    crowd = [person(name="Ali Khan"), person(name="Ali Khan"), person(name="Sana", number="5")]
    assert R.match_photos(crowd, files(tmp_path / "p", "Ali Khan.jpg", "x/5.jpg", "y/5.jpg")) == 0


def test_roll_numbers_that_start_again_in_each_class(tmp_path):
    crowd = [person(name="A", number="1", role="5", section="A"), person(name="B", number="1", role="5", section="B")]
    R.match_photos(crowd, files(tmp_path / "p", "5-A/1.jpg", "5-B/1.jpg"))
    assert names(crowd) == ["5-A/1.jpg", "5-B/1.jpg"]


def test_photos_in_list_order_count_like_people_do(tmp_path):
    crowd = [person(name=n) for n in "ABC"]
    R.photos_in_order(crowd, files(tmp_path / "p", "IMG_10.jpg", "IMG_9.jpg", "IMG_1.jpg"))
    assert names(crowd) == ["p/IMG_1.jpg", "p/IMG_9.jpg", "p/IMG_10.jpg"]


# ---------------------------------------------------------------- the block

@pytest.mark.parametrize("org", [
    "National Identity Card", "NADRA", "N.A.D.R.A", "Government of Sindh", "Islamic  Republic-of Pakistan", "NATI0NAL IDENTITY CARD",
    "NationalIdentityCard", "Sindh Police", "Pakistan Army", "Police Training School", "Driving Licence", "اسلامی جمہوریہ پاکستان", "نادرا",
    "حكومت پاکستان", "CNIC", "Ｎadra"])
def test_official_names_are_refused(org):
    assert guard.check_words([org], [])


@pytest.mark.parametrize("org", ["Army Public School", "Govt Boys High School Jacobabad", "Pakistan Public School", "City Cricket Club",
                                 "Sunrise Traders", "گورنمنٹ ہائی اسکول", "Isra University", "The Citizens Foundation"])
def test_real_schools_and_clubs_are_not(org):
    words = ["Street 5, near NADRA office", "Police Lines, Jacobabad", "0300 1234567", "+92 300 1234567", "14-08-2015", "Principal"]
    assert guard.check_words([org], words, ["POLICE", "ARMY", "NADRA", "GOVERNMENT OF"]) == []


@pytest.mark.parametrize("text", ["45201-1234567-1", "4520112345671", "No 45201 1234567 1", "۴۵۲۰۱-۱۲۳۴۵۶۷-۱"])
def test_cnic_numbers_are_refused(text):
    assert guard.check_words(["City School"], [text])


@pytest.fixture
def D(qapp):
    from app.modules.id_cards import design
    from app.ui import theme
    theme.load_fonts()
    return design


def test_every_design_passes_and_has_its_title(D):
    who = person(name="Muhammad Abdullah", father="Ghulam Mustafa", number="1042", role="8", section="B", phone="0300 1234567")
    for style in D.STYLES:
        for colour in D.COLOURS:
            assert D.check(D.Design(org="City School", style=style, colour=colour), [who]) == [], (style, colour)
    assert all(all(t) for t in D.KINDS.values()) and set(D.KINDS) == set(D.KIND_NAMES)


def test_nobody_can_go_around_the_block(D, tmp_path):
    ok, bad = person(name="Ali"), person(name="Sana", number="45201-1234567-1")
    with pytest.raises(guard.Blocked):   # only the last of the list is wrong
        D.render_pdf(D.Design(org="City School"), [ok, bad], tmp_path / "x.pdf")
    with pytest.raises(guard.Blocked):   # a stricter list of words from a CopyDesk update
        D.render_pdf(D.Design(org="City School"), [ok], tmp_path / "x.pdf", patterns=[("keyword", "CITY SCHOOL")])
    with pytest.raises(guard.Blocked):
        D.render_pdf(D.Design(org="City School", colour="Green"), [ok], tmp_path / "x.pdf", patterns=[("colour", "green_card:0.10")])
    assert not (tmp_path / "x.pdf").exists()


# ---------------------------------------------------------------- the cards

def test_photo_is_cut_around_the_face_and_problems_are_told(D, tmp_path):
    (tmp_path / "broken.jpg").write_bytes(b"x")
    import cv2
    import numpy as np
    cv2.imwrite(str(tmp_path / "wall.jpg"), np.full((300, 400, 3), 128, np.uint8))
    ph = D.Photos()
    img, problem = ph.get(R.Person({}, FACE), False)
    assert problem == "" and img.width() / img.height() == pytest.approx(22 / 27, abs=0.01)
    assert ph.get(R.Person({}, tmp_path / "wall.jpg"), False)[1] == "no face"
    assert ph.get(R.Person({}, tmp_path / "broken.jpg"), False) == (None, "unreadable")
    assert ph.get(R.Person({}, tmp_path / "gone.jpg"), False)[1] == "unreadable"
    assert ph.get(R.Person({}), False)[1] == "no photo"


def test_long_names_shrink_and_only_absurd_ones_are_cut(D):
    for style in D.STYLES:
        d = D.Design(org="Shaheed Mohtarma Benazir Bhutto Government Girls Higher Secondary School", style=style)
        assert D.cut_short(d, person(name="Syeda Fatima-tuz-Zahra Rizvi", father="Syed Ghulam Mustafa Shah Rizvi")) == [], style
        assert D.cut_short(d, person(name="A" * 90)) == ["A" * 90]


def test_urdu_letters_sit_on_the_line_and_numbers_read_left_to_right(D):
    from PySide6.QtGui import QFont
    from app.modules.id_cards import nastaliq as N
    assert N.usable()
    for word in ("عبد", "محمد"):   # Qt alone puts the first letter far below the line
        path, wide = N._word(False, word)
        assert path.boundingRect().bottom() < 300 and wide > 0
    assert N.Text._order("گلی نمبر 5 Block A جیکب آباد".split()) == ["گلی", "نمبر", "A", "Block", "5", "جیکب", "آباد"]
    t = N.Text("سن رائز پبلک ہائی اسکول", 60, True, 260, QFont("Arial"))
    assert len(t.lines) > 1 and t.fits and sum(t.lines, []) == "سن رائز پبلک ہائی اسکول".split()
    d = D.Design(org="سن رائز پبلک ہائی اسکول جیکب آباد", lang="ur")
    assert D.cut_short(d, person(name="سیدہ فاطمۃ الزہرا رضوی", father="سید غلام مصطفیٰ شاہ")) == []
    assert D.cut_short(d, person(name="محمد " * 40)) != []


@pytest.mark.parametrize("style, layout, back, per", [
    ("band", "duplex", True, 10), ("upright", "duplex", True, 9), ("band", "beside", True, 5), ("upright", "beside", True, 3),
    ("band", "duplex", False, 10), ("side", "beside", False, 10)])
def test_cards_fit_the_sheet_and_backs_land_behind_fronts(D, style, layout, back, per):
    d = D.Design(org="X", style=style, back=back)
    assert D.per_sheet(d, layout) == per
    pages = D.pages(d, per + 1, layout)
    assert sorted(i for p in pages for _, i, s in p.cards if s == "front") == list(range(per + 1))
    for page in pages:
        spots = [c[0] for c in page.cards]
        for i, a in enumerate(spots):
            assert a.x >= 5 and a.y >= 5 and a.x + a.w <= 205 and a.y + a.h <= 292
            for b in spots[i + 1:]:
                assert a.x + a.w <= b.x + 0.01 or b.x + b.w <= a.x + 0.01 or a.y + a.h <= b.y + 0.01 or b.y + b.h <= a.y + 0.01
    if back and layout == "duplex":
        for f, b in zip(pages[0].cards, pages[1].cards):
            assert f[1] == b[1] and 210 - b[0].x - b[0].w == pytest.approx(f[0].x) and f[0].y == pytest.approx(b[0].y)


def test_pdf_has_real_sizes_and_can_be_stopped(D, tmp_path):
    from pypdf import PdfReader
    crowd = [person(name=f"P{i}") for i in range(12)]
    d = D.Design(org="City School")
    a4 = PdfReader(str(D.render_pdf(d, crowd, tmp_path / "a.pdf")))
    assert len(a4.pages) == 4 and float(a4.pages[0].mediabox.width) == pytest.approx(595.3, abs=1)
    one = PdfReader(str(D.render_pdf(d, crowd, tmp_path / "b.pdf", "single")))
    assert len(one.pages) == 24
    assert [float(x) / 72 * 25.4 for x in one.pages[0].mediabox[2:]] == pytest.approx([85.6, 54], abs=0.4)
    assert D.render_pdf(d, crowd, tmp_path / "c.pdf", step=lambda i, n: i < 1) is None and not (tmp_path / "c.pdf").exists()


# ---------------------------------------------------------------- the screen

@pytest.fixture
def screen(window, tmp_path, monkeypatch):
    from app.ui import theme as T
    from app.ui.screens import bulk_cards as S
    asked, sent = [], []
    monkeypatch.setattr(T, "ask", lambda _p, t, title="": asked.append(t) or True)
    monkeypatch.setattr(S.printers, "print_pdf", lambda pdf, printer, colour, duplex, copies=1, pages=None, count=None:
                        sent.append((duplex, copies, pages, count)))
    pics = tmp_path / "pics"
    pics.mkdir()
    for n in (1, 2):
        shutil.copy(FACE, pics / f"{n}.jpg")
    window.go("bulk_cards")
    scr = window.screens["bulk_cards"]
    scr.org.setText("City School")
    scr.load_list(xlsx(tmp_path / "l.xlsx", [["Name", "Roll No", "Class"]] + [[f"Person {i}", i, "5"] for i in range(1, 13)]))
    scr.load_photos(pics)
    scr.asked, scr.sent = asked, sent
    return scr


def lines(scr):
    return [(r["service_code"], r["qty"], r["source"]) for r in scr.ctx.db.q("SELECT * FROM job_item WHERE job_id=? ORDER BY id", (scr.ctx.job_id,))]


def test_first_person_is_shown_in_an_urdu_window(screen):
    from PySide6.QtCore import Qt
    screen.window().setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    screen.table.setCurrentCell(-1, -1)
    screen._fill(0)
    assert screen.person() is screen.crowd[0]


def test_list_to_cards_and_one_bill(screen):
    assert screen.table.rowCount() == 12 and "12" in screen.count.text() and screen.preview.src.count == 2
    screen._save()
    assert any("No photo: 10" in t for t in screen.asked)
    assert lines(screen) == [("bulk_card", 12, "cards")]
    screen._save()
    assert len(lines(screen)) == 1                      # the same people again: nothing more to pay
    screen._add_person()
    screen.table.item(12, 0).setText("Person 13")
    screen._save()
    assert lines(screen)[1:] == [("bulk_card", 1, "cards")]


def test_unticked_people_are_not_made_or_billed(screen):
    from PySide6.QtCore import Qt
    screen.table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    screen._save()
    assert lines(screen) == [("bulk_card", 11, "cards")]


@pytest.mark.parametrize("mode, sent", [
    ("auto_long", [("auto_long", 1, None, 0)]),
    ("manual_flip", [("none", 1, [0, 2], 0), ("none", 2, [1], 0)])])
def test_print_and_print_again(screen, monkeypatch, mode, sent):
    from app.ui.screens import bulk_cards as S

    class Opts:
        opts = {"printer": "P", "colour": True, "duplex": mode, "offset_x": 0.0, "offset_y": 0.0}

        def __init__(self, *a, **k):
            pass

        def exec(self):
            return True
    monkeypatch.setattr(S, "PrintOptions", Opts)
    screen._print()
    assert screen.sent == sent
    screen.sent.clear()
    screen._print()
    assert screen.sent[0][3] == 2 and len(lines(screen)) == 1   # two sheets the owner's page count must see


def test_screen_refuses_official_cards_and_writes_it_down(screen):
    screen.org.setText("Government of Sindh")
    screen._show()
    assert screen.stop.isVisible() and "GOVERNMENT OF" in screen.stop.text() and screen.preview.src is None
    screen._save()
    assert screen.ctx.job_id == 0 and screen.ctx.db.val("SELECT COUNT(*) FROM audit_log WHERE action='card_block'") == 1
    screen.org.setText("City School")
    screen._show()
    assert not screen.stop.isVisible() and screen.preview.src is not None


def test_a_school_comes_back_with_its_design_and_logo(screen, tmp_path):
    import cv2
    import numpy as np
    cv2.imwrite(str(tmp_path / "logo.png"), np.full((900, 900, 4), 200, np.uint8))
    screen.set_logo(tmp_path / "logo.png")
    screen.colour.setCurrentIndex(screen.colour.findData("Maroon"))
    screen._save()
    screen.org.setText("Another School")
    screen._remove_logo()
    screen.colour.setCurrentIndex(0)
    screen.saved.setCurrentIndex(1)
    screen._use_saved(1)
    assert screen.design().org == "City School" and screen.design().colour == "Maroon" and screen.logo is not None


def test_shops_from_before_get_the_rate_once(db, home):
    from app.storage.db import ShopDB
    db.exec("DELETE FROM price_item WHERE service_code='bulk_card'")
    db.conn.close()
    again = ShopDB(home / "shop.db")
    assert again.val("SELECT unit_price FROM price_item WHERE service_code='bulk_card'") == 60
    again.exec("UPDATE price_item SET unit_price=75 WHERE service_code='bulk_card'")
    again.conn.close()
    assert ShopDB(home / "shop.db").val("SELECT unit_price FROM price_item WHERE service_code='bulk_card'") == 75


def test_screen_words_are_translated():
    import re
    root = Path(__file__).resolve().parents[1]
    src = (root / "app/ui/screens/bulk_cards.py").read_text(encoding="utf-8")
    words = set(re.findall(r'(?:T\.button|T\.label|QCheckBox|tr|self\._line|page_header|setWindowTitle|clear)\(\s*"([^"]{3,})"', src))
    words |= set(re.findall(r'T\.card\(title="([^"]+)"', src)) | {f.name for f in R.FIELDS}
    from app.modules.id_cards import design
    from app.ui.screens import bulk_cards as S
    for d in (design.STYLES, design.KIND_NAMES, design.LAYOUTS):
        words |= set(d.values())
    words |= set(design.COLOURS) | {v for v in S.PROBLEMS.values() if len(v) > 1}
    for lang in ("ru", "ur", "sd"):
        have = json.loads((root / "app/i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        assert sorted(w for w in words if w not in have) == [], lang
