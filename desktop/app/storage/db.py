"""SQLite access for shop.db (counter, ledger, settings) and catalog.db (presets, forms)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .. import config
from . import hub_seed
from .schema import CATALOG_SCHEMA, SHOP_SCHEMA


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def today_iso() -> str:
    return datetime.now().date().isoformat()


class _Base:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")

    def q(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self.conn.execute(sql, tuple(params)))

    def one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self.conn.execute(sql, tuple(params)).fetchone()

    def val(self, sql: str, params: Iterable[Any] = (), default: Any = None) -> Any:
        r = self.one(sql, params)
        return default if r is None or r[0] is None else r[0]

    def exec(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            cur = self.conn.execute(sql, tuple(params))
            return cur.lastrowid or 0

    def tx(self):
        """with db.tx(): ... runs statements in one transaction."""
        db = self

        class _Tx:
            def __enter__(self_inner):
                db._lock.acquire()
                db.conn.execute("BEGIN")
                return db

            def __exit__(self_inner, et, ev, tb):
                try:
                    db.conn.execute("ROLLBACK" if et else "COMMIT")
                finally:
                    db._lock.release()
                return False

        return _Tx()

    def close(self) -> None:
        with self._lock:
            self.conn.close()


# --------------------------------------------------------------------------- PINs

def hash_pin(pin: str, salt: bytes | None = None) -> tuple[str, str]:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 200_000)
    return dk.hex(), salt.hex()


def check_pin(pin: str, pin_hash: str, salt_hex: str) -> bool:
    dk, _ = hash_pin(pin, bytes.fromhex(salt_hex))
    return hmac.compare_digest(dk, pin_hash)


def valid_pin_format(pin: str) -> bool:
    return pin == "" or (pin.isdigit() and 4 <= len(pin) <= 6)


def _staff_credentials(pin: str) -> tuple[str, str]:
    if not valid_pin_format(pin):
        raise ValueError("Leave PIN blank or enter 4 to 6 digits")
    return hash_pin(pin) if pin else ("no-pin", "")


def has_pin(staff: sqlite3.Row) -> bool:
    return (staff["pin_hash"], staff["pin_salt"]) != ("no-pin", "")


# --------------------------------------------------------------------------- shop.db

DEFAULT_PRICES = [
    # code, label_en, label_ur, unit, urban price, bulk price, bulk from
    ("bw_copy", "B&W photocopy A4, normal paper", "سیاہ و سفید فوٹو کاپی", "page", 5, 4, 100),
    ("bw_copy.premium", "B&W photocopy A4, premium 80 gsm", "سیاہ و سفید فوٹو کاپی (اچھا کاغذ)", "page", 10, None, None),
    ("bw_copy.legal", "B&W photocopy, Legal size", "فوٹو کاپی لیگل سائز", "page", 8, None, None),
    ("bw_print", "B&W print A4, normal paper", "سیاہ و سفید پرنٹ", "page", 10, None, None),
    ("bw_print.premium", "B&W print A4, premium 80 gsm", "سیاہ و سفید پرنٹ (اچھا کاغذ)", "page", 15, None, None),
    ("colour_print", "Colour print / copy A4", "رنگین پرنٹ", "page", 40, None, None),
    ("colour_print.premium", "Colour print A4, premium 80 gsm", "رنگین پرنٹ (اچھا کاغذ)", "page", 60, None, None),
    ("colour_print.glossy", "Colour print on glossy photo paper", "رنگین پرنٹ فوٹو پیپر", "page", 100, None, None),
    ("id_copy", "ID card copy (front + back)", "شناختی کارڈ کاپی", "page", 20, None, None),
    ("passport_set", "Passport photo sheet", "پاسپورٹ تصویریں", "set", 150, None, None),
    ("photo_digital", "Photo for portal (digital)", "پورٹل تصویر", "file", 50, None, None),
    ("portal_pack", "Portal upload pack", "پورٹل اپلوڈ", "job", 100, None, None),
    ("scan_pdf", "Scan to PDF", "اسکین پی ڈی ایف", "page", 30, None, None),
    ("pvc_card", "PVC card copy", "پی وی سی کارڈ", "card", 150, None, None),
    ("bulk_card", "School / staff ID card (from a list)", "اسکول / اسٹاف کارڈ (لسٹ سے)", "card", 60, 50, 50),
    ("form_typing", "Form / application typing", "درخواست ٹائپنگ", "job", 300, None, None),
    ("urdu_typing", "Urdu composing", "اردو کمپوزنگ", "page", 300, None, None),
    ("form_print", "Online form / result printout", "فارم پرنٹ", "page", 40, None, None),
    ("lamination", "Lamination", "لیمینیشن", "page", 50, None, None),
    ("card_design", "Wedding / visiting card design", "شادی یا وزٹنگ کارڈ ڈیزائن", "job", 300, None, None),
    ("binding", "Binding", "بائنڈنگ", "job", 80, None, None),
]

AREA_FACTOR = {"urban": 1.0, "town": 0.8, "village": 0.6}


def round_to(x: float, step: int) -> float:
    if step <= 1:
        return round(x)
    return max(step, int(round(x / step)) * step)


class ShopDB(_Base):
    def __init__(self, path: Path | str | None = None):
        super().__init__(path or config.shop_db_path())
        with self._lock:
            self.conn.executescript(SHOP_SCHEMA)
        self._upgrade()

    def _upgrade(self) -> None:
        """One-time changes for shops that set up with an older CopyDesk."""
        cols = {r[1] for r in self.q("PRAGMA table_info(job)")}
        for col, ddl in (("keep", "INTEGER NOT NULL DEFAULT 0"), ("pickup_date", "TEXT NOT NULL DEFAULT ''"),
                         ("order_note", "TEXT NOT NULL DEFAULT ''")):
            if col not in cols:
                self.exec(f"ALTER TABLE job ADD COLUMN {col} {ddl}")
        if not self.get("rates_cards") and self.one("SELECT 1 FROM shop WHERE id=1") \
                and self.val("SELECT COUNT(*) FROM price_item", (), 0):   # a service newer than this shop's rates
            code, en, ur, unit, price, _, _ = next(r for r in DEFAULT_PRICES if r[0] == "card_design")
            price = round_to(price * AREA_FACTOR.get(self.shop()["area_type"], 1.0), 5)
            self.exec("INSERT OR IGNORE INTO price_item(service_code,label_en,label_ur,unit,unit_price) VALUES(?,?,?,?,?)",
                      (code, en, ur, unit, price))
            self.set("rates_cards", 1)
        shop = self.shop()
        if shop and self.val("SELECT COUNT(*) FROM price_item", (), 0) \
                and not self.one("SELECT 1 FROM price_item WHERE service_code='bulk_card'"):
            self.seed_prices(shop["area_type"], only="bulk_card")
        if self.get("rates_v6") or not shop:
            return
        from ..modules import rates  # noqa: PLC0415
        if self.val("SELECT COUNT(*) FROM price_item", (), 0):
            rates.add_paper_rates(self, AREA_FACTOR.get(self.shop()["area_type"], 1.0))
        self.set("rates_v6", 1)

    # ---- setup state
    def is_set_up(self) -> bool:
        return bool(self.one("SELECT 1 FROM shop WHERE id=1")) and bool(
            self.one("SELECT 1 FROM staff WHERE role='owner' AND active=1"))

    def shop(self) -> sqlite3.Row | None:
        return self.one("SELECT * FROM shop WHERE id=1")

    def save_shop(self, name: str, city: str, area_type: str, language: str) -> None:
        self.exec(
            "INSERT INTO shop(id,name,city,area_type,language) VALUES(1,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, city=excluded.city, "
            "area_type=excluded.area_type, language=excluded.language",
            (name, city, area_type, language))

    def seed_prices(self, area_type: str, replace: bool = False, only: str = "") -> None:
        """only: just this rate, for shops that set up before it existed."""
        f = AREA_FACTOR.get(area_type, 1.0)
        for code, en, ur, unit, price, bulk, bulk_from in DEFAULT_PRICES:
            if only and code != only:
                continue
            p = round_to(price * f, 1 if price * f < 10 else 5)
            b = round_to(bulk * f, 1) if bulk else None
            if replace:
                self.exec("INSERT INTO price_item(service_code,label_en,label_ur,unit,unit_price,bulk_price,"
                          "bulk_from_qty) VALUES(?,?,?,?,?,?,?) ON CONFLICT(service_code) DO UPDATE SET "
                          "unit_price=excluded.unit_price, bulk_price=excluded.bulk_price",
                          (code, en, ur, unit, p, b, bulk_from))
            else:
                self.exec("INSERT OR IGNORE INTO price_item(service_code,label_en,label_ur,unit,unit_price,"
                          "bulk_price,bulk_from_qty) VALUES(?,?,?,?,?,?,?)",
                          (code, en, ur, unit, p, b, bulk_from))
        if not only:
            self.set("rates_v6", 1)

    # ---- settings
    def get(self, key: str, default: Any = None) -> Any:
        r = self.one("SELECT value FROM setting WHERE key=?", (key,))
        if r is None:
            return default
        try:
            return json.loads(r[0])
        except (ValueError, TypeError):
            return r[0]

    def set(self, key: str, value: Any) -> None:
        self.exec("INSERT INTO setting(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value)))

    # ---- staff
    def add_staff(self, name: str, role: str, pin: str = "") -> int:
        h, s = _staff_credentials(pin)
        return self.exec("INSERT INTO staff(name,role,pin_hash,pin_salt) VALUES(?,?,?,?)", (name, role, h, s))

    def set_pin(self, staff_id: int, pin: str) -> None:
        h, s = _staff_credentials(pin)
        self.exec("UPDATE staff SET pin_hash=?, pin_salt=? WHERE id=?", (h, s, staff_id))

    def staff_list(self, active_only: bool = True) -> list[sqlite3.Row]:
        sql = "SELECT * FROM staff" + (" WHERE active=1" if active_only else "") + " ORDER BY CASE role WHEN 'owner' THEN 0 ELSE 1 END, name"
        return self.q(sql)

    def verify_pin(self, staff_id: int, pin: str) -> sqlite3.Row | None:
        r = self.one("SELECT * FROM staff WHERE id=? AND active=1", (staff_id,))
        if r and not has_pin(r):
            return r if pin == "" else None
        if r and check_pin(pin, r["pin_hash"], r["pin_salt"]):
            return r
        return None

    def verify_owner_pin(self, pin: str) -> sqlite3.Row | None:
        # An operator must still get explicit owner approval or switch accounts.
        if not pin:
            return None
        for r in self.q("SELECT * FROM staff WHERE role='owner' AND active=1"):
            if has_pin(r) and check_pin(pin, r["pin_hash"], r["pin_salt"]):
                return r
        return None

    # ---- audit
    def audit(self, action: str, staff_id: int | None = None, detail: str = "",
              job_file_id: int | None = None) -> None:
        self.exec("INSERT INTO audit_log(at,staff_id,action,job_file_id,detail) VALUES(?,?,?,?,?)",
                  (now_iso(), staff_id, action, job_file_id, detail))

    # ---- printer profiles
    def printer_profile(self, name: str) -> dict:
        r = self.one("SELECT * FROM printer_profile WHERE printer_name=?", (name,))
        if r:
            return dict(r)
        return {"printer_name": name, "duplex_mode": "auto_long", "offset_x_mm": 0.0, "offset_y_mm": 0.0}

    def save_printer_profile(self, name: str, duplex_mode: str, ox: float, oy: float) -> None:
        self.exec("INSERT INTO printer_profile VALUES(?,?,?,?) ON CONFLICT(printer_name) DO UPDATE SET "
                  "duplex_mode=excluded.duplex_mode, offset_x_mm=excluded.offset_x_mm, "
                  "offset_y_mm=excluded.offset_y_mm", (name, duplex_mode, ox, oy))


# --------------------------------------------------------------------------- catalog.db

# Portal limits change each season and are not all published, so every preset ships unverified
# (verified_on empty). Mehrzad Technologies fills verified_on through a signed pack.
SEED_PRESETS = [
    # portal, doc_type, w, h, dpi, min_kb, max_kb, fmt, background, note
    ("Passport (online form)", "photo", 350, 467, 300, 10, 100, "jpg", "white",
     "At least 350 x 467 px on white (plan p.8, citing DGIP/NADRA guidance)."),
    ("FPSC", "photo", 350, 450, 300, 10, 100, "jpg", "white", "Example limits: check the portal's instructions."),
    ("FPSC", "signature", 400, 200, 300, 5, 50, "jpg", "white", "Example limits: check the portal's instructions."),
    ("FPSC", "document", None, None, 150, 50, 1024, "pdf", "", "Example limits: check the portal's instructions."),
    ("PPSC", "photo", 350, 450, 300, 10, 100, "jpg", "white", "Example limits: check the portal's instructions."),
    ("PPSC", "signature", 400, 200, 300, 5, 50, "jpg", "white", "Example limits: check the portal's instructions."),
    ("SPSC", "photo", 350, 450, 300, 10, 100, "jpg", "white", "Example limits: check the portal's instructions."),
    ("SPSC", "signature", 400, 200, 300, 5, 50, "jpg", "white", "Example limits: check the portal's instructions."),
    ("SPSC", "document", None, None, 150, 50, 2048, "pdf", "", "Example limits: check the portal's instructions."),
    ("NTS", "photo", 300, 400, 300, 10, 100, "jpg", "white", "Example limits: check the portal's instructions."),
    ("Board / university", "photo", 300, 400, 300, 10, 200, "jpg", "white", "Example limits: check the portal's instructions."),
    ("Board / university", "thumb", 300, 300, 300, 5, 100, "jpg", "white", "Example limits: check the portal's instructions."),
    ("WhatsApp-friendly", "document", None, None, 150, 0, 900, "pdf", "", "Small PDF that sends quickly."),
]

SEED_ID_LAYOUTS = [
    ("ID-1 card (CNIC, licence, student card)", 85.6, 54.0, 1, 10),
    ("ID-2 card", 105.0, 74.0, 1, 10),
    ("ID-3 (passport data page)", 125.0, 88.0, 1, 10),
]

SEED_PHOTO_SPECS = [
    ("Passport / visa 35 x 45 mm", 35, 45, 0.70, 0.80, "white", "4,6,8,12"),
    ("Small 25 x 35 mm", 25, 35, 0.65, 0.80, "white", "6,8,12"),
    ("Stamp 20 x 25 mm", 20, 25, 0.60, 0.80, "white", "8,12"),
]

SEED_BLOCKED = [
    ("keyword", "ISLAMIC REPUBLIC OF PAKISTAN"),
    ("keyword", "NATIONAL IDENTITY CARD"),
    ("keyword", "NADRA"),
    ("keyword", "GOVERNMENT OF"),
    ("keyword", "POLICE"),
    ("keyword", "ARMY"),
    ("keyword", "DRIVING LICENCE"),
    ("keyword", "DRIVING LICENSE"),
    ("keyword", "PASSPORT"),
    ("colour", "green_card:0.35"),
    ("layout", "mrz_band"),
]


class CatalogDB(_Base):
    def __init__(self, path: Path | str | None = None, seed: bool = True):
        super().__init__(path or config.catalog_db_path())
        with self._lock:
            self.conn.executescript(CATALOG_SCHEMA)
        if seed and not self.one("SELECT 1 FROM meta WHERE key='seeded'"):
            self.seed()
        self.load_hub()

    def load_hub(self) -> None:
        """Checklists and official links: also on PCs whose catalogue is older than this version of the app."""
        with self._lock:
            have = {r[1] for r in self.conn.execute("PRAGMA table_info(official_link)")}
            for col in ("category", "charge"):
                if col not in have:
                    self.conn.execute(f"ALTER TABLE official_link ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
        if int(self.val("SELECT value FROM meta WHERE key='hub_version'", (), 0)) >= hub_seed.HUB_VERSION:
            return
        with self.tx():
            self.conn.execute("DELETE FROM checklist")
            self.conn.execute("DELETE FROM official_link")
            for name, match, portal, fee, items, url, seen in hub_seed.CHECKLISTS:
                self.conn.execute("INSERT INTO checklist(exam_or_portal,items_json,source_url,verified_on) VALUES(?,?,?,?)",
                                  (name, json.dumps({"match": match, "portal": portal, "fee": fee, "items": items}, ensure_ascii=False), url, seen))
            self.conn.executemany("INSERT INTO official_link(label,url,category,charge,free_service_note,verified_on) "
                                  "VALUES(?,?,?,?,?,?)", hub_seed.LINKS)
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES('hub_version', ?)", (str(hub_seed.HUB_VERSION),))

    def seed(self, forms_dir: Path | None = None) -> None:
        with self.tx():
            for row in SEED_PRESETS:
                self.conn.execute("INSERT INTO portal_preset(portal,doc_type,width_px,height_px,dpi,min_kb,max_kb,"
                                  "format,background,note) VALUES(?,?,?,?,?,?,?,?,?,?)", row)
            for row in SEED_ID_LAYOUTS:
                self.conn.execute("INSERT INTO id_layout(doc_kind,width_mm,height_mm,per_page,margin_mm) "
                                  "VALUES(?,?,?,?,?)", row)
            for row in SEED_PHOTO_SPECS:
                self.conn.execute("INSERT INTO photo_spec(name,width_mm,height_mm,face_ratio_min,face_ratio_max,"
                                  "background,sheet_layouts) VALUES(?,?,?,?,?,?,?)", row)
            for row in SEED_BLOCKED:
                self.conn.execute("INSERT INTO blocked_pattern(kind,value) VALUES(?,?)", row)
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES('seeded', ?)", (now_iso(),))
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES('pack_version', 'builtin-0.1')")
        self.load_forms(forms_dir or (config.shared_dir() / "print-templates" / "forms"))

    def load_forms(self, forms_dir: Path) -> int:
        """Load every *.json form file in forms_dir. Returns templates loaded."""
        n = 0
        if not forms_dir.exists():
            return 0
        with self.tx():
            for f in sorted(forms_dir.glob("*.json")):
                data = json.loads(f.read_text(encoding="utf-8"))
                cat = data["category"]
                self.conn.execute("INSERT OR REPLACE INTO form_category VALUES(?,?,?)",
                                  (cat["id"], cat["name_en"], cat.get("name_ur", "")))
                for t in data["templates"]:
                    self.conn.execute(
                        "INSERT OR REPLACE INTO template(id,category_id,language,title,keywords,fields_json,body,paper)"
                        " VALUES(?,?,?,?,?,?,?,?)",
                        (t["id"], cat["id"], t["language"], t["title"], t.get("keywords", ""),
                         json.dumps(t["fields"], ensure_ascii=False), t["body"], t.get("paper", "A4")))
                    n += 1
        return n
