"""Job checklists and official links."""
import json
import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.modules import job_checklist as J
from app.storage import hub_seed as H

AD = {"id": 7, "kind": "job", "title": "Inspector Customs", "department": "FBR", "test_body": "FPSC", "fee": "Rs 600",
      "last_date": (date.today() + timedelta(days=9)).isoformat(), "official_url": "https://www.fpsc.gov.pk", "files": []}


def text_of(pdf: bytes) -> str:
    import io
    from pypdf import PdfReader
    return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages).split())


@pytest.mark.parametrize("ad, body", [
    ({"test_body": "NTS", "title": "Teacher"}, "NTS"), ({"title": "PPSC Advertisement 51: Lecturer"}, "PPSC"),
    ({"test_body": "Sindh Public Service Commission"}, "SPSC"), ({"title": "Clerk in accounts"}, J.OTHER),
    ({"title": "Students wanted: contents writer"}, J.OTHER), ({"kind": "admission", "title": "BS admissions"}, J.STUDY),
    ({"test_body": "KPPSC"}, "KPPSC"), ({"department": "Join Pakistan Navy"}, "Army, Navy, Air Force")])
def test_the_advert_picks_its_list(catalog, ad, body):
    assert J.find_body(catalog, ad) == body


def test_a_list_has_papers_copies_fee_and_photo_size(db, catalog):
    c = J.for_ad(db, catalog, AD)
    assert (c.body, c.portal, c.fee_type, c.fee_note, c.last_date) == ("FPSC", "FPSC", "psid", "Rs 600", AD["last_date"])
    cnic = next(i for i in c.items if i["name"] == H.CNIC)
    assert cnic["copies"] == 2 and cnic["attested"]
    assert any("350 × 450 px" in J.size_text(p) for p in J.sizes(catalog, c.portal))


def test_every_portal_and_tool_in_the_lists_exists(catalog):
    from app.ui.main_window import NAV
    screens = {k: text for k, text, *_ in NAV}
    assert J.TOOL_NAMES == {k: screens[k] for k in J.TOOL_NAMES}
    for name, _m, portal, fee, items, _u, _v in H.CHECKLISTS:
        kinds = {p["doc_type"] for p in J.sizes(catalog, portal)}
        assert fee in J.FEES and (kinds or not portal), name
        assert len({i["name"] for i in items}) == len(items), name
        for i in items:
            assert i["when"] in J.WHEN and (not i["tool"] or i["tool"] in J.TOOL_NAMES), (name, i)
            assert i["tool"] != "portal" or i["doc_type"] in kinds, (name, i)


def test_links_are_https_and_marked(catalog):
    rows = J.links(catalog)
    assert len(rows) == len({r["url"] for r in rows}) >= 20
    for r in rows:
        assert r["url"].startswith("https://") and r["category"] and r["charge"] in J.CHARGES, r
        assert "PIN or OTP" in J.warning(r)
    assert "free" in J.warning(J.links(catalog, "8171")[0]).lower()
    assert [r["label"] for r in J.links(catalog, "nadra", H.ID)] and not J.links(catalog, "nadra", H.STUDY)


def test_adverts_from_the_commissions_own_pages_count_too(db, catalog):
    db.set("recruitment_sources_v1", {"SPSC": {"jobs": [
        {"id": "officialab", "kind": "job", "title": "Advertisement 10/26", "department": "Sindh Public Service Commission"},
        {"id": "x", "kind": "form", "title": "Preference form"}, {"id": "y", "kind": "job", "title": "Old", "last_date": "2020-01-01"}]}})
    ads = J.adverts(db)
    assert [a["id"] for a in ads] == ["officialab"] and J.for_ad(db, catalog, ads[0]).body == "SPSC"


def test_older_catalogue_gets_the_new_rows_once(home):
    from app.storage.db import CatalogDB
    c = CatalogDB(home / "old.db")
    c.exec("DELETE FROM meta WHERE key='hub_version'")
    c.exec("DELETE FROM checklist")
    c.exec("DROP TABLE official_link")
    c.exec("CREATE TABLE official_link(id INTEGER PRIMARY KEY, label TEXT NOT NULL, url TEXT NOT NULL, "
           "free_service_note TEXT NOT NULL DEFAULT '', verified_on TEXT NOT NULL DEFAULT '')")
    c.exec("INSERT INTO official_link(label,url) VALUES('Old','https://old')")
    c.close()
    c = CatalogDB(home / "old.db", seed=False)
    assert len(J.links(c)) == len(H.LINKS) and len(J.bodies(c)) == len(H.CHECKLISTS)
    c.exec("UPDATE official_link SET label='From a pack' WHERE id=1")
    c.close()
    c = CatalogDB(home / "old.db")
    assert c.one("SELECT 1 FROM official_link WHERE label='From a pack'")


def test_shop_changes_survive_a_refresh_and_can_be_undone(db, catalog):
    c = J.for_ad(db, catalog, AD)
    c.items = [*c.items[:2], H.item("Polio card", 3)]
    J.save(db, c)
    later = J.for_ad(db, catalog, {**AD, "last_date": "2099-01-01"})
    assert later.edited and later.items[-1]["name"] == "Polio card" and later.last_date == "2099-01-01"
    J.remove(db, c.key)
    assert not J.for_ad(db, catalog, AD).edited


def test_own_advert_is_checked_before_saving(db, catalog):
    c = J.new_own(db, catalog)
    with pytest.raises(ValueError):
        J.save(db, c)
    c.title = "Clerk"
    c.items.append(dict(c.items[0]))
    with pytest.raises(ValueError):
        J.save(db, c)
    c.items.pop()
    J.save(db, c)
    assert [x.title for x in J.own(db, catalog)] == ["Clerk"] and J.new_own(db, catalog).key != c.key


def test_every_text_is_translated():
    root = Path(__file__).resolve().parents[1] / "app"
    code = (root / "ui" / "screens" / "job_tools.py").read_text(encoding="utf-8")
    code = re.sub(r'"\s*\n\s*"', "", code)     # strings split over two lines
    want = set(re.findall(r'(?:T\.button|T\.label|T\.page_header|T\.ask|T\.info|T\._tr|tr|setPlaceholderText|DocPreview|QCheckBox)\((?:self, )?"([^"]+)"', code))
    want |= {n for row in H.CHECKLISTS for i in row[4] for n in (i["name"], i["when"])} | set(J.FEES.values()) | set(J.CHARGES.values())
    want |= {x for r in H.LINKS for x in (r[0], r[2], r[4])} | {J.FREE_WARNING, J.FREE_SERVICE, J.SHOP_WORK}
    want -= {"", "⚠  ", "Junior Clerk, Education Department", "https://"}
    for lang in ("ru", "ur", "sd"):
        d = json.loads((root / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        assert not {w for w in want if w not in d and d.get(w.rstrip("…")) is None}, lang


# ---------------------------------------------------------------- screens
@pytest.fixture
def shop(window):
    from app.sync import content as CT
    window.ctx.db.set(CT.K_JOBS, {"at": "2099-01-01T00:00:00", "version": "1", "provinces": [], "jobs": [
        AD, {"id": 8, "kind": "result", "title": "Result", "files": []}]})
    return window


def test_govt_jobs_opens_the_checklist_and_the_portal_item(shop, qapp):
    shop.go("jobs")
    jobs = shop.screens["jobs"]
    jobs.table.selectRow(0)
    jobs._checklist()
    s = shop.screens["checklists"]
    assert shop._current() == "checklists" and s.now.key == "ad:7"
    assert "Rs 600" in s.facts.text() and "350 × 450" in s.facts.text()
    s.table.selectRow(next(i for i, x in enumerate(s.now.items) if x["doc_type"] == "signature"))
    s.b_make.click()
    p = shop.screens["portal"]
    assert shop._current() == "portal" and p.portals.currentItem().text() == "FPSC"
    assert p.presets[p.table.currentRow()]["doc_type"] == "signature"


def test_ticks_belong_to_the_token(shop, qapp):
    from PySide6.QtCore import Qt
    from app.modules.bills import counter as C
    shop.go("checklists", advert="ad:7")
    s = shop.screens["checklists"]
    assert not shop.ctx.job_id
    s.table.item(1, 0).setCheckState(Qt.CheckState.Checked)
    first = shop.ctx.job_id
    assert first and s._done() == {s.now.items[1]["name"]}
    assert s.table.item(1, 0).checkState() == Qt.CheckState.Checked and "✅" in s._text()
    shop.ctx.set_job(C.new_job(shop.ctx.db, None))
    assert s.table.item(1, 0).checkState() == Qt.CheckState.Unchecked
    shop.ctx.set_job(first)
    assert s.table.item(1, 0).checkState() == Qt.CheckState.Checked


def test_editor_adds_an_own_advert(shop):
    from app.ui.screens.job_tools import ChecklistDialog
    s = shop.screens["checklists"]
    shop.go("checklists")
    c = J.new_own(shop.ctx.db, shop.ctx.catalog)
    d = ChecklistDialog(shop.ctx, c, s)
    d._save()
    assert d.err.text() and not d.result()
    d.name.setText("Naib Qasid")
    d.body.setCurrentIndex(d.body.findData("BPSC"))
    assert d.items()[0]["copies"] == 5
    d.table.cellWidget(0, 1).setValue(6)
    d.url.setText("bpsc.gob.pk")
    d._save()
    s._load(c.key)
    assert s.now.title == "Naib Qasid" and s.now.items[0]["copies"] == 6 and s.now.ad_url == "https://bpsc.gob.pk"
    assert s.now.items[0]["name"] == H.PHOTOS


def test_print_goes_on_the_bill_only_when_asked(shop, monkeypatch):
    from app.modules.bills import counter as C
    from app.ui.screens import job_tools
    sent = []

    class Opts:
        opts = {"printer": "P", "colour": False, "copies": 2, "paper": ""}

        def __init__(self, *a, **k):
            pass

        def exec(self):
            return True
    monkeypatch.setattr(job_tools, "PrintOptions", Opts)
    monkeypatch.setattr(job_tools.printers, "print_pdf", lambda p, *a: sent.append((p, a)))
    shop.go("checklists", advert="ad:7")
    s = shop.screens["checklists"]
    s._print_page(lambda: s.slip, "job-checklist", "Job checklist")
    assert sent[0][0].read_bytes() == s.slip and sent[0][1][-1] == 2
    total = C.job(shop.ctx.db, shop.ctx.job_id)["total"]
    assert total > 0
    s.bill.setChecked(False)
    s._print_page(lambda: s.slip, "job-checklist", "Job checklist")
    assert len(sent) == 2 and C.job(shop.ctx.db, shop.ctx.job_id)["total"] == total


def test_customer_pages_say_what_matters(shop):
    from PySide6.QtGui import QFontDatabase
    from app import config
    QFontDatabase.addApplicationFont(str(config.assets_dir() / "fonts" / "NotoNastaliqUrdu-Regular.ttf"))   # as main.py does
    shop.go("checklists", advert="ad:7")
    s = shop.screens["checklists"]
    s.lang.setCurrentIndex(s.lang.findData("en"))
    page = text_of(s.slip)
    assert "Inspector Customs" in page and H.CNIC in page and s.preview.src.count == 1
    shop.go("links")
    x = shop.screens["links"]
    assert x.lang.currentData() == "en"
    x.q.setText("8171")
    assert x.table.rowCount() == 1 and "free" in x.warn.text()
    assert "https://8171.bisp.gov.pk" in text_of(x.page) and x.preview.src.count == 1
    x.q.setText("no such site")
    assert x.now is None and x.page is None
    for code in ("ru", "ur", "sd"):
        x.q.setText("")
        x.lang.setCurrentIndex(x.lang.findData(code))
        for r in range(x.table.rowCount()):
            x.table.selectRow(r)
            assert x.preview.src.count == 1, (code, x.now["label"])


def test_rows_can_be_picked_in_urdu(shop, qapp):
    """Qt's own selectRow does nothing on a right-to-left screen."""
    from PySide6.QtCore import Qt
    try:
        qapp.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        shop.go("links")
        qapp.processEvents()
        x = shop.screens["links"]
        assert x.now and all(x.table.item(r, 1).text()[0] == "\u2066" for r in range(x.table.rowCount()))   # 8171.bisp... keeps its order
        shop.go("portal", portal="NTS", doc_type="photo")
        p = shop.screens["portal"]
        assert p.portals.currentItem().text() == "NTS" and p.table.currentRow() == 0
    finally:
        qapp.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
