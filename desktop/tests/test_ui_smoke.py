"""Opens the setup wizard and every screen headless (QT_QPA_PLATFORM=offscreen)."""
import cv2
import numpy as np

from test_layout import synthetic_card_photo


def test_every_screen_opens(home, issuer, monkeypatch, qapp):
    app = qapp
    from app.ui import theme as T
    msgs = []
    monkeypatch.setattr(T, "warn", lambda p, t, title="": msgs.append(t))
    monkeypatch.setattr(T, "info", lambda p, t, title="": msgs.append(t))
    monkeypatch.setattr(T, "ask", lambda p, t, title="": True)
    from app.licence.licence import LicenceService
    from app.storage.db import ShopDB
    from app.ui.context import AppContext
    from app.ui.main_window import NAV, MainWindow
    from app.ui.setup_wizard import SetupWizard
    db = ShopDB()
    lic = LicenceService(db, keys_path=issuer.keys_path)
    assert lic.install(issuer.licence(lic.machine, plan="pro")).can_work
    ctx = AppContext(db=db, licence=lic)
    w = SetupWizard(ctx)
    w.shop_name.setText("Test Photostate")
    w.owner.setText("Owner")
    w.pin1.setText("1234")
    w.pin2.setText("1234")
    w._finish()
    assert db.is_set_up()
    mw = MainWindow(ctx)
    mw.show()
    mw.signin._check("1234")
    assert ctx.is_owner
    for key, *_ in NAV:
        mw.go(key)
        app.processEvents()
        assert mw.stack.currentWidget() is mw.screens[key]
    from app import i18n
    from app.storage import archive
    db.set(archive.K_ID_NOTICE, 3)          # older ID copies are about to go: told once, in the screen language
    i18n.set_language("ru")
    mw._after_signin()
    i18n.set_language("en")
    assert "waqt par" in mw.id_notice.text() and not db.get(archive.K_ID_NOTICE)
    mw.id_notice.close()
    from app.devices import printers
    printed = []
    photo = home / "card.jpg"
    img, _ = synthetic_card_photo()
    cv2.imwrite(str(photo), img)
    batch = mw.screens["id_batch"]
    batch.receive_photo(str(photo), "front", "Phone", "b1", 1, 1, "Ali")
    with monkeypatch.context() as m:
        m.setattr(printers, "print_pdf", lambda p, *a, **k: printed.append(p))
        batch._print_all()
    assert len(printed) == 1 and archive.files(db, ctx.job_id)[0]["kind"] == "id_scan"
    scr = mw.screens["id_copy"]
    mw.go("id_copy")
    img, _ = synthetic_card_photo()
    scr._captured(img, "front", "file")
    scr._captured(img, "back", "file")
    assert scr.mode.currentData() == "same_page" and scr.copies.value() == 1
    scr.copies.setValue(12)
    assert len(scr._job().layout.pages) == 3
    scr._rotate("back")
    scr._swap()
    out = scr._save_pdf()
    assert out and out.exists()
    from app.modules.bills import counter as C
    assert C.job(db, ctx.job_id)["total"] > 0
    mw.lock()
    assert ctx.staff is None
    ctx.shutdown()
