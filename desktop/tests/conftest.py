import base64
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("COPYDESK_CLOUD_URL", "http://127.0.0.1:9")  # tests never reach the real cloud

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    (tmp_path / "home").mkdir(exist_ok=True)
    monkeypatch.setenv("COPYDESK_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture
def db(home):
    from app.storage.db import ShopDB
    d = ShopDB(home / "shop.db")
    d.save_shop("Test Photostate", "Jacobabad", "urban", "en")
    d.seed_prices("urban")
    # Most tests were written with Rs 10 copies (Rs 9 from 50); the shipped default is now Rs 5.
    d.exec("UPDATE price_item SET unit_price=10, bulk_price=9, bulk_from_qty=50 WHERE service_code='bw_copy'")
    d.exec("UPDATE price_item SET unit_price=15 WHERE service_code='bw_print'")
    d.exec("UPDATE price_item SET unit_price=50 WHERE service_code='colour_print'")
    d.add_staff("Owner", "owner", "1234")
    d.add_staff("Operator", "operator", "5678")
    return d


@pytest.fixture
def catalog(home):
    from app.storage.db import CatalogDB
    return CatalogDB(home / "catalog.db")


class Issuer:
    """Test signing key (the real one lives only with Mehrzad Technologies)."""

    def __init__(self, tmp: Path, key_id="test-key"):
        self.key = Ed25519PrivateKey.generate()
        self.key_id = key_id
        pub = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.keys_path = tmp / "issuer_keys.json"
        self.keys_path.write_text(json.dumps({"keys": {key_id: base64.b64encode(pub).decode()}}))

    def licence(self, machine, plan="counter", until=None, issued=None, grace=15, **override):
        from app.licence.licence import PLANS, canonical
        issued = issued or date.today()
        until = until or issued + timedelta(days=365)
        body = {"shop_id": "T-1", "shop_name": "Test Photostate", "machine_fingerprint": machine, "plan": plan,
                "modules": PLANS[plan], "issued_on": issued.isoformat(), "valid_until": until.isoformat(),
                "grace_days": grace, "issuer_key_id": self.key_id}
        body.update(override)
        return {"body": body, "signature": base64.b64encode(self.key.sign(canonical(body))).decode()}


@pytest.fixture
def issuer(tmp_path):
    return Issuer(tmp_path)


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    from app.ui import theme
    app = QApplication.instance() or QApplication([])
    theme.load_fonts()  # match desktop startup even on machines with no system fonts
    return app


@pytest.fixture(autouse=True)
def _close_windows():
    """Windows left by a test are deleted. Otherwise every later style change repaints all of them, each
    test is slower than the one before, and the whole run stalls."""
    yield
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    if QApplication.instance():
        for w in QApplication.topLevelWidgets():
            if w.parent() is None:
                w.hide()
                w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def _close_windows():
    """Windows left by a test are deleted. Otherwise every later style change repaints all of them, each
    test is slower than the one before, and the whole run stalls."""
    yield
    if "PySide6.QtWidgets" not in sys.modules:
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    if QApplication.instance():
        for w in QApplication.topLevelWidgets():
            if w.parent() is None:
                w.hide()
                w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def window(home, issuer, qapp, monkeypatch):
    from app.licence.licence import LicenceService
    from app.storage.db import ShopDB
    from app.ui import theme as T
    from app.ui.context import AppContext
    from app.ui.main_window import MainWindow
    from app.ui.screens.shop_tools import K_COPIER, K_EXPENSES
    monkeypatch.setattr(T, "warn", lambda *a, **k: None)
    monkeypatch.setattr(T, "info", lambda *a, **k: None)
    old = qapp.styleSheet()
    T.apply(qapp)
    db = ShopDB()
    db.save_shop("Test Photostate", "Jacobabad", "urban", "en")
    db.seed_prices("urban")
    db.add_staff("Owner", "owner", "1234")
    db.set(K_COPIER, True)
    db.set(K_EXPENSES, True)
    lic = LicenceService(db, keys_path=issuer.keys_path)
    assert lic.install(issuer.licence(lic.machine, plan="pro")).can_work
    ctx = AppContext(db=db, licence=lic)
    mw = MainWindow(ctx)
    mw.showNormal()
    mw.signin._check("1234")
    yield mw
    mw.hide()
    ctx.shutdown()
    qapp.setStyleSheet(old)
