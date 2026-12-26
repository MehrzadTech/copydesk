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
    return QApplication.instance() or QApplication([])
