"""A phone photo opens in the screen it belongs to, and never disturbs work that is open elsewhere."""
import shutil

import pytest

from test_layout import synthetic_card_photo


@pytest.fixture
def shop(home, db, issuer, monkeypatch, qapp):
    from app.licence.licence import LicenceService
    from app.ui import theme as T
    from app.ui.context import AppContext
    from app.ui.main_window import MainWindow
    said = []
    monkeypatch.setattr(T, "warn", lambda p, t, title="": said.append(t))
    monkeypatch.setattr(T, "info", lambda p, t, title="": said.append(t))
    monkeypatch.setattr(MainWindow, "_start_phone", lambda self: None)   # no real phone port in tests
    lic = LicenceService(db, keys_path=issuer.keys_path)
    assert lic.install(issuer.licence(lic.machine, plan="pro")).can_work
    ctx = AppContext(db=db, licence=lic)
    win = MainWindow(ctx)
    win.show()
    win.signin._check("1234")
    qapp.processEvents()
    win.said = said
    yield win
    win.close()
    win.deleteLater()
    ctx.shutdown()
    ctx.catalog.close()


@pytest.fixture
def send(shop, qapp):
    from app import config
    from app.modules.cnic_copy import detect
    folder = config.workspace_dir() / "_incoming"
    folder.mkdir(parents=True, exist_ok=True)
    first = folder / "sample.jpg"
    detect.save_image(str(first), synthetic_card_photo()[0])
    n = iter(range(100))

    def go(side):
        p = folder / f"phone-{next(n)}-{side}.jpg"
        shutil.copy(first, p)
        shop.ctx.phone_file.emit(str(p), side)
        qapp.processEvents()
        return p
    return go


def showing(win):
    return win._current()


@pytest.mark.parametrize("side,key", [("front", "id_copy"), ("photo", "passport"), ("page", "scan_pdf")])
def test_idle_home_opens_the_right_screen(shop, send, side, key):
    send(side)
    assert showing(shop) == key
    assert shop.phone_notice._has_work(key)
    assert not shop.phone_notice.isVisible()
    assert shop.ctx.job_id


def test_idle_counter_opens_the_right_screen_too(shop, send):
    shop.go("counter")
    send("front")
    assert showing(shop) == "id_copy" and shop.ctx.job_id


def test_front_then_back_land_on_one_token(shop, send):
    send("front")
    job = shop.ctx.job_id
    send("back")
    scr = shop.screens["id_copy"]
    assert scr.raw["front"] is not None and scr.raw["back"] is not None
    assert shop.ctx.job_id == job
    assert not shop.phone_notice.waiting


def test_open_work_is_left_alone_until_the_button_is_pressed(shop, send):
    shop._new_token()
    job = shop.ctx.job_id
    send("front")
    send("back")
    scr = shop.screens["id_copy"]
    assert showing(shop) == "home" and shop.ctx.job_id == job
    assert scr.raw["front"] is None
    assert shop.phone_notice.isVisible() and "(2)" in shop.phone_notice.text.text()
    shop.phone_notice.open_btn.click()
    assert showing(shop) == "id_copy" and shop.ctx.job_id == job
    assert scr.raw["front"] is not None and scr.raw["back"] is not None
    assert not shop.phone_notice.isVisible()


def test_other_screen_and_typed_search_are_not_interrupted(shop, send):
    shop.go("customers_book")
    send("photo")
    assert showing(shop) == "customers_book" and shop.phone_notice.isVisible()
    shop.phone_notice.hide_btn.click()
    assert not shop.phone_notice.isVisible()
    shop.go("counter")
    shop.screens["counter"].search.setText("Ali")
    send("photo")
    assert showing(shop) == "counter" and shop.phone_notice.isVisible()


def test_earlier_customers_card_is_not_replaced_by_itself(shop, send):
    send("front")
    old = shop.screens["id_copy"].raw["front"]
    shop.ctx.set_job(0)
    shop.go("counter")
    send("front")
    assert showing(shop) == "counter" and shop.phone_notice.isVisible()
    assert shop.screens["id_copy"].raw["front"] is old


def test_second_customers_photos_wait_for_another_press(shop, send):
    shop._new_token()
    for side in ("front", "back", "front", "back"):
        send(side)
    shop.phone_notice.open_btn.click()
    assert len(shop.phone_notice.waiting) == 2 and shop.phone_notice.isVisible()
    shop.phone_notice.open_btn.click()
    assert not shop.phone_notice.waiting


def test_open_capture_screen_takes_the_photo_once(shop, send, monkeypatch):
    shop.go("scan_pdf")
    send("page")
    assert len(shop.screens["scan_pdf"].raw) == 1
    assert not shop.phone_notice.waiting


def test_photo_waits_while_signed_out(shop, send, qapp):
    shop.lock()
    send("front")
    assert shop.root.currentWidget() is shop.signin_page
    assert shop.screens["id_copy"].raw["front"] is None
    shop.signin._check("1234")
    qapp.processEvents()
    assert shop.phone_notice.isVisible()
    shop.phone_notice.open_btn.click()
    assert shop.screens["id_copy"].raw["front"] is not None


def test_locked_licence_says_why_and_keeps_the_photo(shop, send, monkeypatch):
    from app.ui.context import AppContext
    monkeypatch.setattr(AppContext, "jobs_locked", property(lambda self: True))
    send("front")
    assert showing(shop) == "home"
    shop.phone_notice.open_btn.click()
    assert showing(shop) == "home" and shop.said
    assert len(shop.phone_notice.waiting) == 1 and shop.phone_notice.isVisible()


def test_purged_photo_drops_out(shop, send):
    shop._new_token()
    send("front").unlink()
    shop.phone_notice.open_btn.click()
    assert showing(shop) == "home" and not shop.phone_notice.isVisible()


def test_file_from_the_phone_offers_print_inbox(shop, qapp):
    from app import config
    p = config.phone_docs_dir() / "bill.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x")
    shop._new_token()
    shop.ctx.phone_doc.emit(str(p), "Phone")
    qapp.processEvents()
    assert showing(shop) == "home" and shop.phone_notice.isVisible()
    shop.phone_notice.open_btn.click()
    assert showing(shop) == "print_inbox" and not shop.phone_notice.isVisible()


def test_notice_texts_are_translated():
    from app import i18n
    from app.ui.phone_notice import TEXT
    for lang in ("ru", "ur", "sd"):
        table = i18n._table(lang)
        for pair in TEXT.values():
            assert all(t in table for t in pair)
