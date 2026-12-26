from datetime import datetime, timedelta

import pytest

from app import config
from app.storage import backup as B
from app.storage import workspace as ws
from app.modules.bills import counter as C


def test_purge_hours_clamped(db):
    assert ws.set_purge_hours(db, 0) == config.PURGE_MIN_HOURS
    assert ws.set_purge_hours(db, 500) == config.PURGE_MAX_HOURS
    assert ws.set_purge_hours(db, 24) == 24


def test_files_purged_after_window(db, home):
    j = C.new_job(db, 2)
    folder = ws.job_folder(db, j)
    f = folder / "id-front.jpg"
    f.write_bytes(b"x" * 5000)
    fid = ws.register_file(db, j, f, "id_scan", 2)
    assert ws.purge_due(db, datetime.now() + timedelta(hours=23)) == 0 and f.exists()
    assert ws.purge_due(db, datetime.now() + timedelta(hours=25)) == 1 and not f.exists()
    row = db.one("SELECT * FROM job_file WHERE id=?", (fid,))
    assert row["purged_at"] is not None  # audit row kept, file gone
    assert db.val("SELECT COUNT(*) FROM audit_log WHERE action='purge'") >= 1


def test_export_needs_owner(db, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(b"%PDF")
    with pytest.raises(PermissionError):
        ws.export_copy(db, src, tmp_path / "usb", 2, owner_ok=False)
    assert ws.export_copy(db, src, tmp_path / "usb", 1, owner_ok=True).exists()


def test_backup_round_trip_and_keep_14(db, tmp_path):
    from pathlib import Path
    key = B.new_key()
    code = B.recovery_code(key)
    assert B.key_from_recovery_code(code) == key
    for i in range(16):
        B.make_backup(Path(db.path), tmp_path / "bk", key, stamp=datetime(2026, 12, 1) + timedelta(days=i))
    files = sorted((tmp_path / "bk").glob("*.cdbk"))
    assert len(files) == 14
    target = tmp_path / "restored.db"
    B.restore_backup(files[-1], key, target)
    from app.storage.db import ShopDB
    assert ShopDB(target).shop()["name"] == "Test Photostate"
    with pytest.raises(ValueError):
        B.decrypt_backup(files[-1], B.new_key())


def test_cnic_only_in_the_opt_in_forms_service():
    """The only CNIC field is the customer forms service (owner switches it on, customer agrees,
    this PC only). Job, customer and ledger tables still have none."""
    import re
    from app.storage.schema import SHOP_SCHEMA
    tables = dict(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", SHOP_SCHEMA, re.S))
    with_cnic = sorted(t for t, body in tables.items() if "cnic" in body.lower())
    assert with_cnic == ["customer_profile"]
