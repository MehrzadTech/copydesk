"""School paper maker: reading pasted questions, the pages, saving, and the bill."""
import json
from pathlib import Path

import pytest

from app.modules import school_paper as SP


def _paper(n=3, lang="en"):
    p = SP.Paper(lang, "City School", "Mid-term", "5th", "Science")
    p.section("mcq").questions = [SP.Question(f"Question {i}", ["one", "two", "three", "four"], 1) for i in range(n)]
    p.section("short").questions = [SP.Question("What is water?", answer="H2O")]
    return p


def test_paste_mcqs_the_ways_teachers_write_them():
    qs = SP.parse("Q1. Capital of Pakistan?\na) Karachi  b) *Islamabad  c) Lahore  d) Quetta\n"
                  "2) Water boils at\n(a) 50 °C\n(b) 80 °C\n(c) 100 °C\n(d) 120 °C\nAnswer: c\n"
                  "3. 5 + 3 = ? a. 6 b. 7 c. 8 d. 9\nAns: 8\n"
                  "Which is a fruit?\nA. Potato\nB. Apple ✓", "mcq")
    assert [q.text for q in qs] == ["Capital of Pakistan?", "Water boils at", "5 + 3 = ?", "Which is a fruit?"]
    assert [SP.right_option(q) for q in qs] == ["Islamabad", "100 °C", "8", "Apple"]
    assert qs[0].options == ["Karachi", "Islamabad", "Lahore", "Quetta"]


def test_paste_urdu_mcqs():
    qs = SP.parse("۱۔ پاکستان کا دارالحکومت؟\n(الف) کراچی (ب) اسلام آباد (ج) لاہور (د) کوئٹہ\nدرست جواب: ب\n"
                  "سوال نمبر 2: سورج کیا ہے؟\nالف) سیارہ\nب) ستارہ\nجواب: ستارہ", "mcq")
    assert [q.text for q in qs] == ["پاکستان کا دارالحکومت؟", "سورج کیا ہے؟"]
    assert [SP.right_option(q) for q in qs] == ["اسلام آباد", "ستارہ"]


def test_paste_short_questions_numbered_or_not():
    qs = SP.parse("1. Define force.\nGive one example.\nAnswer: A push or a pull.\nii) Name 3.5 V cells.", "short")
    assert [q.text for q in qs] == ["Define force.\nGive one example.", "Name 3.5 V cells."] and qs[0].answer == "A push or a pull."
    assert [q.text for q in SP.parse("In 1947 what happened?\n\n3.5 is what kind of number?", "short")] == \
        ["In 1947 what happened?", "3.5 is what kind of number?"]


def test_marks_and_sheets():
    p = _paper(10)
    p.section("mcq").attempt = 7
    p.section("short").attempt = 9      # more than there are
    assert p.total == 7 * 1 + 1 * 2
    assert [SP.sheets(2, n) for n in (1, 30, 31)] == [1, 15, 16] and SP.sheets(1, 31) == 31


def test_saved_and_opened_again(db):
    p = _paper()
    i = SP.save(db, p)
    assert SP.save(db, p, i) == i and SP.load(db, i) == p
    assert [r["id"] for r in SP.saved(db, "science city")] == [i] and not SP.saved(db, "maths")
    SP.delete(db, i)
    assert not SP.saved(db)


def _text(path):
    from pypdf import PdfReader
    return PdfReader(str(path)).pages


def test_two_papers_on_one_sheet_and_a_key_apart(qapp, tmp_path):
    from app.modules import school_paper_qt as SQ
    p, f = _paper(), tmp_path / "a.pdf"
    assert SQ.render(p, f) == 1
    page = _text(f)[0]
    w, h = page.mediabox.width, page.mediabox.height
    assert (round(w), round(h)) == (842, 595)
    text = page.extract_text().replace("\t", " ")
    assert text.count("City School") == 2 and "Answer key" not in text and "H2O" not in text
    assert SQ.render(p, f, upright=True) == 1 and _text(f)[0].mediabox.width < _text(f)[0].mediabox.height
    assert SQ.render(p, f, key=True) == 1
    text = _text(f)[0].extract_text().replace("\t", " ")
    assert text.count("City School") == 1 and "Answer key" in text and "H2O" in text and "(b) two" in text.replace("  ", " ")


@pytest.mark.parametrize("lang", ["en", "ur", "sd"])
def test_nothing_leaves_the_page_and_automatic_text_saves_pages(qapp, tmp_path, lang):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QPdfWriter
    from app.modules import school_paper_qt as SQ
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    w = QPdfWriter(buf)
    w.setResolution(SQ.DPI)
    p = _paper(40, lang)
    p.section("long").questions = [SP.Question("A very long question. " * 200)]
    p.section("long").lines = 3
    counts = {}
    for size in ("auto", "small", "big"):
        p.size = size
        lay = SQ.lay_out(p, w)
        counts[size] = len(lay.pages)
        for page in lay.pages:
            assert page and max(y + r.h for r, y in page) <= lay.height - 2 * lay.margin - 5 * SQ.MM + 1
    assert counts["auto"] <= counts["small"] < counts["big"]


def test_back_of_a_double_sided_sheet_is_turned(qapp, tmp_path):
    """Long edge: the back is drawn the other way up, so it reads right after the sheet is cut."""
    from PySide6.QtCore import QSize
    from app.modules import school_paper_qt as SQ
    from app.ui.preview import PdfPages
    p = SP.Paper("en", "City School", size="big")
    p.section("short").questions = [SP.Question(f"Question {i}?") for i in range(24)]
    f = tmp_path / "a.pdf"

    def ink(duplex):
        assert SQ.render(p, f, upright=True, duplex=duplex) == 2
        img = PdfPages(f.read_bytes()).page(1, QSize(420, 594))
        dark = [x for x in range(img.width()) for y in range(0, img.height(), 2) if img.pixelColor(x, y).lightness() < 128]
        return sum(dark) / len(dark) / img.width()
    # upright, the top of a paper is at the right; the second page is only partly full
    assert ink("auto_short") > 0.5 > ink("auto_long")


def test_urdu_letters_join_in_the_shipped_font(qapp):
    """Qt set some words on top of each other until the font was changed (installer/fix_urdu_font.py)."""
    from PySide6.QtGui import QFont, QFontDatabase, QTextLayout
    from app import config
    for weight, wide in (("Regular", 2644), ("Bold", None)):
        i = QFontDatabase.addApplicationFont(str(config.assets_dir() / "fonts" / f"NotoNastaliqUrdu-{weight}.ttf"))
        f = QFont(QFontDatabase.applicationFontFamilies(i)[0])
        f.setBold(weight == "Bold")
        f.setPixelSize(1000)
        lay = QTextLayout("مضمون", f)
        lay.beginLayout()
        line = lay.createLine()
        line.setLineWidth(1e6)
        lay.endLayout()
        if wide:   # HarfBuzz's own answer; the broken font gave 3001
            assert abs(line.naturalTextWidth() - wide) < 15


@pytest.fixture
def screen(window, qapp, monkeypatch):
    from app.devices import printers
    sent = []

    def fake(path, printer=None, colour=True, duplex="none", copies=1, pages=None, dpi=300, count=None):
        n = len(_text(path)) if pages is None else len(pages)
        sent.append((Path(path).name, n, copies))
        return n
    monkeypatch.setattr(printers, "print_pdf", fake)
    window.go("school_paper")
    s = window.screens["school_paper"]
    s.sent = sent
    return s


OPTS = {"printer": None, "copies": 1, "colour": False, "duplex": "none", "paper": ""}


def test_type_print_and_bill(screen, qapp):
    db = screen.ctx.db
    screen.fields["school"].setText("City School")
    tab = screen.parts["mcq"]
    tab.text.setPlainText("Capital of Pakistan?")
    for e, t in zip(tab.options, ("Karachi", "Islamabad", "Lahore", "Quetta")):
        e.setText(t)
    tab.right.button(1).click()
    tab.add()
    tab.text.setPlainText("Second?")
    tab.list.setCurrentRow(0)
    assert tab.text.toPlainText() == "Capital of Pakistan?" and tab.right.checkedId() == 1
    screen._show()
    assert screen.preview.src.count == 1 and "(2)" in screen.tabs.tabText(1) and screen.paper.unmarked == 1
    screen.students.setValue(31)
    assert screen._ready()
    screen.print_now(OPTS, False)
    assert [x[1:] for x in screen.sent] == [(1, 16), (1, 1)] and screen.sent[1][0].endswith("answer-key.pdf")
    rows = db.q("SELECT service_code, qty, source FROM job_item ORDER BY id")
    assert [tuple(r) for r in rows] == [("bw_print", 17, "paper"), ("form_typing", 1, "paper")]
    screen.print_now(OPTS, False)       # more copies: the typing isn't billed again
    assert db.val("SELECT COUNT(*) FROM job_item WHERE service_code='form_typing'") == 1
    assert SP.load(db, screen.paper_id).typed
    from app.modules import savings
    assert next(x for x in savings.report(db).lines if x.key == "papers").jobs == 1


def test_printer_trouble_adds_nothing_to_the_bill(screen, monkeypatch):
    from app.devices import printers

    def broken(*a, **k):
        raise printers.PrintError("no printer")
    monkeypatch.setattr(printers, "print_pdf", broken)
    screen._open(_paper(), None)
    screen.print_now(OPTS, False)
    assert not screen.ctx.db.val("SELECT COUNT(*) FROM job_item") and screen.typing.isChecked()
    assert not list(screen.ctx.token_folder().glob("*-print.pdf"))


def test_kept_by_itself_opened_and_copied(screen):
    db = screen.ctx.db
    screen._open(_paper(), None)
    screen.fields["subject"].setText("Maths")
    screen._new()
    assert not screen.paper.used and [r["subject"] for r in SP.saved(db)] == ["Maths"]
    screen._keep()                       # an empty paper is not kept
    assert len(SP.saved(db)) == 1
    first = SP.saved(db)[0]["id"]
    screen._open(SP.load(db, first), None)
    screen.fields["klass"].setText("6th")
    screen._keep()
    assert sorted(r["class"] for r in SP.saved(db)) == ["5th", "6th"]


def test_paste_goes_after_the_questions_and_urdu_keys_follow_the_paper(screen):
    tab = screen.parts["short"]
    tab.take(SP.parse("1. One?\n2. Two?", "short"))
    tab.take(SP.parse("1. Three?", "short"))
    assert [q.text for q in tab.sec.questions] == ["One?", "Two?", "Three?"] and tab.list.currentRow() == 2
    assert not screen.phon.enabled
    screen.lang.setCurrentIndex(screen.lang.findData("ur"))
    assert screen.phon.enabled and screen.phon.lang == "ur"
    screen.phon_box.setChecked(False)
    assert not screen.phon.enabled


def test_every_text_is_translated():
    import re
    root = Path(SP.__file__).parents[1]
    src = (root / "ui" / "screens" / "school_paper.py").read_text(encoding="utf-8")
    keys = set(re.findall(r'(?:T\.(?:button|label)|\btr|setPlaceholderText|QCheckBox|T\.warn\(self,|T\.ask\(self,)\(?\s*"([^"]{3,})"', src))
    keys |= {"MCQs", "Short questions", "Long questions", "School papers typed", "School paper maker"}
    keys = {k for k in keys if any(c.isalpha() and c.isascii() for c in k) and not k.endswith("the right one, or a line “Answer: b” under it.")}
    for lang in ("ru", "ur", "sd"):
        table = json.loads((root / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        assert not [k for k in keys if k not in table and not any(t.startswith(k) for t in table)], lang
