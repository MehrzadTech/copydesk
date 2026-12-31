"""Wedding and visiting cards: words, designs, print sheets, billing and recent cards."""
import copy
from datetime import date, datetime, timedelta

import pytest

from app.modules.cards import cards as K


def wedding(language="ur", events=1, **more):
    c = K.new("wedding", language)
    c |= {"name": "محمد احمد" if language == "ur" else "Ahmed Khan", "partner": "عائشہ" if language == "ur" else "Ayesha",
          "partner_father": "محمد اسلم" if language == "ur" else "Mr. Aslam", "hosts": "محمد یوسف" if language == "ur" else "Mr. Yousuf"}
    for i, e in enumerate(c["events"]):
        e.update(on=i < events, date=f"2027-02-{13 + i}", venue="Shalimar Hall, Jacobabad")
    return c | more


def visiting(language="en", **more):
    return K.new("visiting", language) | {"business": "Al-Falah Store", "name": "Ahmed Khan", "title": "Proprietor",
                                          "phone": "0300-1234567, 0722-654321\n0333-0000000", "address": "Saddar, Jacobabad"} | more


def words(lines):
    return " | ".join(words(x) if isinstance(x, list) else x.text for x in lines)


def test_dates_have_the_right_day():
    assert K.date_text("2027-02-15", "ur") == "پیر، 15 فروری 2027"
    assert K.date_text("2027-02-15", "en") == "Monday, 15 February 2027"
    assert K.date_text("", "en") == ""


def test_words_follow_whose_wedding_it_is():
    assert "ہمارے پیارے بیٹے" in words(K.wedding_lines(wedding())) and "دختر نیک اختر محمد اسلم" in words(K.wedding_lines(wedding()))
    girl = words(K.wedding_lines(wedding(side="daughter")))
    assert "ہماری پیاری بیٹی" in girl and "ابنِ محمد اسلم" in girl
    en = words(K.wedding_lines(wedding("en")))
    assert "wedding of their son" in en and "daughter of Mr. Aslam" in en
    assert "wedding of |" in words(K.wedding_lines(wedding("en", hosts="")))
    assert "آپ سب آئیں" in words(K.wedding_lines(wedding(closing="آپ سب آئیں")))


def test_a_bride_can_stay_unnamed():
    got = words(K.wedding_lines(wedding(partner="")))
    assert "دختر نیک اختر محمد اسلم" in got and "| |" not in got
    assert not K.missing(wedding(partner=""))


def test_missing_details_are_named():
    assert "name" in K.missing(wedding(name="", partner=""))
    assert "event" in K.missing(wedding(events=0))
    c = wedding()
    c["events"][0]["venue"] = " "
    assert c["events"][0]["name"] in K.missing(c)
    assert K.missing(visiting(phone="", address="")) and not K.missing(visiting())


@pytest.mark.parametrize("size,per,sheets", [("w57", 2, 50), ("w_long", 3, 34), ("v_std", 10, 10)])
def test_cards_fit_the_sheet(size, per, sheets):
    c = {"size": size}
    assert K.per_sheet(c) == per and K.sheets(c, 100) == sheets
    w, h, cols, rows, turned = K.SIZES[size][2]
    assert w * cols <= 210 and h * rows <= 297
    assert (w, h) == (K.SIZES[size][1][::-1] if turned else K.SIZES[size][1])


@pytest.mark.parametrize("kind", ["wedding", "visiting"])
def test_every_design_draws_in_both_languages(qapp, kind):
    from app.modules.cards import render as R
    for language in ("ur", "en"):
        seen = set()
        for design, _ in R.WEDDING if kind == "wedding" else R.VISITING:
            c = (wedding if kind == "wedding" else visiting)(language, design=design)
            img = R.picture(c, 0, 60)
            assert round(img.width() / 60 * 25.4) == round(K.SIZES[c["size"]][1][0])
            seen.add(bytes(img.constBits()))
            blank = {**c, "name": "", "partner": "", "business": ""}
            assert bytes(R.picture(blank, 0, 60).constBits()) not in seen
        assert len(seen) == len(R.WEDDING if kind == "wedding" else R.VISITING)


def test_long_words_stay_inside_the_card(qapp, monkeypatch):
    """Three events with long halls, long names and the narrowest card: nothing is taller or wider than its space."""
    from app.modules.cards import render as R
    scales = []
    real = R._write

    def spy(p, box, lines, urdu, colours, *a, **k):
        got = real(p, box, lines, urdu, colours, *a, **k)
        scales.append(got)
        align = a[0] if a else k.get("align", R.Qt.AlignmentFlag.AlignHCenter)
        if lines:
            assert R._Column(lines, got, box.width() * R.U, urdu, align).height <= box.height() * R.U + 1
        return got
    monkeypatch.setattr(R, "_write", spy)
    for language in ("ur", "en"):
        c = wedding(language, 3, size="w_long", partner="Muhammad Abdul Rehman Khan Soomro Advocate High Court", guest=True, phone="0300-1234567")
        for e in c["events"]:
            e["venue"] = "Shalimar Garden Marriage Hall and Banquet, Quaid-e-Azam Road, near Railway Station, Jacobabad"
        for design, _ in R.WEDDING:
            R.picture(c | {"design": design}, 0, 40)
    assert min(scales) > 0.45   # still readable


def test_urdu_letters_keep_their_places(qapp):
    """The older Nastaliq file made Qt push joined letters over each other (فضل was 1.2 letters wide, not 1.9)."""
    from app.modules.cards import render as R
    R._load_fonts()
    for role in ("body", "name"):
        assert R._shape(K.Line("فضل", role), 50, 1e6, True, R.Qt.AlignmentFlag.AlignHCenter)[2] / (50 * R.U) > 1.7


def test_pdf_pages_are_true_size(qapp, tmp_path):
    from pypdf import PdfReader
    from app.modules.cards import render as R
    c = visiting(back="Fans\nWiring")
    for on_a4, size in ((True, (210, 297)), (False, (89, 51))):
        assert R.pdf(c, tmp_path / "c.pdf", on_a4) == 2
        pages = PdfReader(str(tmp_path / "c.pdf")).pages
        assert len(pages) == 2
        assert [round(float(x) / 72 * 25.4) for x in pages[0].mediabox[2:]] == list(size)
    assert R.pdf(visiting(), tmp_path / "d.pdf") == 1


def test_recent_cards_go_with_other_customer_files(db, tmp_path):
    from app.storage import workspace as ws
    K.remember(db, "a", wedding(), 7)
    K.remember(db, "a", wedding(name="نیا"), 7)
    K.remember(db, "b", visiting())
    assert [r["id"] for r in K.recent(db)] == ["b", "a"] and K.recent(db)[1]["card"]["name"] == "نیا"
    assert K.billed(db, "a", 7) and not K.billed(db, "a", 8) and not K.billed(db, "b", 7)
    ws.purge_due(db, datetime.now() + timedelta(hours=ws.purge_hours(db) + 1), tmp_path / "workspace")
    assert K.recent(db) == []


def test_older_shops_get_the_rate_once(home):
    from app.storage.db import ShopDB
    d = ShopDB(home / "shop.db")
    d.save_shop("S", "J", "urban", "en")
    d.seed_prices("urban")
    d.exec("DELETE FROM price_item WHERE service_code='card_design'")
    d = ShopDB(home / "shop.db")
    assert d.val("SELECT unit_price FROM price_item WHERE service_code='card_design'") == 300
    d.exec("UPDATE price_item SET unit_price=500 WHERE service_code='card_design'")
    assert ShopDB(home / "shop.db").val("SELECT unit_price FROM price_item WHERE service_code='card_design'") == 500


@pytest.fixture
def screen(window):
    window.go("cards")
    return window.screens["cards"]


def _fill(s, c):
    s.drafts[c["kind"]] = {"id": "x" + c["kind"], "card": copy.deepcopy(c)}
    s._show_kind(c["kind"])


def _bill(s):
    return [(r["service_code"], r["qty"], r["source"]) for r in s.ctx.db.q("SELECT * FROM job_item ORDER BY id")]


def test_typing_changes_the_card(screen, qapp):
    screen.inputs["wedding"]["name"].setText("محمد علی")
    screen.events[1].venue.setText("شالیمار ہال")
    screen.events[1].date.setDate(date(2027, 3, 5))
    assert screen.card["name"] == "محمد علی"
    assert screen.card["events"][1] | {"time": ""} == {"on": True, "name": "بارات", "date": "2027-03-05", "time": "", "venue": "شالیمار ہال"}
    screen.lang.setCurrentIndex(1)
    assert screen.card["events"][1]["name"] == "Barat" and screen.card["events"][1]["venue"] == "شالیمار ہال"
    screen.side.setCurrentIndex(1)
    assert screen.card["side"] == "daughter" and screen.labels["name"].text() == "Bride's name"
    assert screen.preview.src.count == 2   # the card and its A4 sheet


def test_print_bills_the_design_once_and_every_side(screen, monkeypatch):
    from app.devices import printers
    from app.modules import print_check as PC
    from app.ui.screens import cards as S
    sent = []

    class Options:
        opts = {"printer": "HP", "colour": True, "duplex": "auto_long", "paper": "glossy"}

        def __init__(self, *a, **k):
            pass

        def exec(self):
            return True
    monkeypatch.setattr(S, "PrintOptions", Options)
    monkeypatch.setattr(printers, "print_pdf", lambda pdf, p, colour, duplex, copies, pages=None, count=None: sent.append((duplex, copies, count)))
    _fill(screen, visiting(back="Fans"))
    screen.count.setValue(95)
    screen._print()
    assert sent == [("auto_long", 10, None)]        # 10 sheets, both sides, all to be billed
    assert _bill(screen) == [("card_design", 1, "cards"), ("colour_print.glossy", 20, "cards")]
    assert PC.billed(screen.ctx.db, date.today().isoformat(), True)[0] == 20
    screen.inputs["visiting"]["name"].setText("Ahmed Ali")   # a correction, then once more
    screen._print()
    assert [b[0] for b in _bill(screen)].count("card_design") == 1
    screen._new()
    assert screen.card["name"] == "" and screen.card["design"] == "band"
    assert K.recent(screen.ctx.db)[0]["card"]["name"] == "Ahmed Ali"


def test_nothing_is_made_or_billed_without_details(screen):
    screen._pdf()
    screen._picture()
    assert _bill(screen) == [] and not screen.ctx.job_id


def test_picture_is_saved_and_copied(screen, qapp):
    _fill(screen, wedding())
    screen._picture()
    got = list(screen.ctx.token_folder().glob("wedding-*.jpg"))
    assert len(got) == 1 and qapp.clipboard().image().width() == 1500
    assert screen.ctx.db.val("SELECT COUNT(*) FROM job_file WHERE purge_at IS NOT NULL") == 1


def test_time_saved_counts_cards(screen):
    from app.modules import savings as S
    _fill(screen, wedding())
    screen._pdf()
    screen._pdf()
    assert {x.key: x.jobs for x in S.report(screen.ctx.db).lines}["cards"] == 1


def test_everything_is_translated():
    import json
    from pathlib import Path
    from app.modules.cards import render as R
    from app.ui.screens import cards as S
    names = [n for fs in S.FIELDS.values() for _, n in fs] + [n for n, *_ in K.SIZES.values()] + list(K.KIND_NAMES.values()) \
        + [n for _, n in R.WEDDING + R.VISITING] + [p.name for p in R.PALETTES.values()]
    for lang in ("ru", "ur", "sd"):
        d = json.loads((Path(S.__file__).parents[2] / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        assert not [n for n in names if n not in d]
