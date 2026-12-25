-- Generated from desktop/app/storage/schema.py. Shared with the Android app and website.
-- shop.db: counter, ledger, settings (one per shop PC)

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS shop (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT '',
    area_type TEXT NOT NULL DEFAULT 'urban' CHECK (area_type IN ('urban','town','village')),
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en','ur','sd')),
    currency_rounding INTEGER NOT NULL DEFAULT 5
);

CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('owner','operator')),
    pin_hash TEXT NOT NULL,
    pin_salt TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS price_item (
    id INTEGER PRIMARY KEY,
    service_code TEXT NOT NULL UNIQUE,
    label_en TEXT NOT NULL,
    label_ur TEXT NOT NULL DEFAULT '',
    unit TEXT NOT NULL DEFAULT 'page' CHECK (unit IN ('page','job','set','card','file')),
    unit_price REAL NOT NULL,
    bulk_price REAL,
    bulk_from_qty INTEGER,
    active INTEGER NOT NULL DEFAULT 1
);

-- No CNIC number field, by design.
CREATE TABLE IF NOT EXISTS customer (
    id INTEGER PRIMARY KEY,
    display_name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'regular' CHECK (kind IN ('walk-in','regular','school','office')),
    credit_limit REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job (
    id INTEGER PRIMARY KEY,
    token_no INTEGER NOT NULL,
    day TEXT NOT NULL,
    customer_id INTEGER REFERENCES customer(id),
    staff_id INTEGER REFERENCES staff(id),
    status TEXT NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting','working','ready','delivered','cancelled')),
    purpose_stamp TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    delivered_at TEXT,
    total REAL NOT NULL DEFAULT 0,
    paid REAL NOT NULL DEFAULT 0,
    consent_shown INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    UNIQUE (day, token_no)
);

CREATE TABLE IF NOT EXISTS job_item (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES job(id) ON DELETE CASCADE,
    service_code TEXT NOT NULL,
    label TEXT NOT NULL,
    qty REAL NOT NULL,
    unit_price REAL NOT NULL,
    line_total REAL NOT NULL,
    source TEXT NOT NULL DEFAULT 'counter'
);

CREATE TABLE IF NOT EXISTS job_file (
    id INTEGER PRIMARY KEY,
    job_id INTEGER REFERENCES job(id),
    kind TEXT NOT NULL CHECK (kind IN ('id_scan','photo','pdf','print','scan','form','other')),
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    purge_at TEXT NOT NULL,
    purged_at TEXT
);

CREATE TABLE IF NOT EXISTS payment (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES job(id),
    amount REAL NOT NULL,
    method TEXT NOT NULL CHECK (method IN ('cash','jazzcash','easypaisa','raast','bank')),
    created_at TEXT NOT NULL,
    staff_id INTEGER REFERENCES staff(id)
);

CREATE TABLE IF NOT EXISTS ledger_entry (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customer(id),
    job_id INTEGER REFERENCES job(id),
    type TEXT NOT NULL CHECK (type IN ('credit','payment','adjustment')),
    amount REAL NOT NULL,
    method TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    staff_id INTEGER REFERENCES staff(id),
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS cash_out (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    amount REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    staff_id INTEGER REFERENCES staff(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cash_day (
    day TEXT PRIMARY KEY,
    opening REAL NOT NULL DEFAULT 0,
    cash_in REAL NOT NULL DEFAULT 0,
    cash_out REAL NOT NULL DEFAULT 0,
    digital_in REAL NOT NULL DEFAULT 0,
    new_udhaar REAL NOT NULL DEFAULT 0,
    expected REAL NOT NULL DEFAULT 0,
    counted REAL NOT NULL DEFAULT 0,
    closing REAL NOT NULL DEFAULT 0,
    closed_by INTEGER REFERENCES staff(id),
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    staff_id INTEGER,
    action TEXT NOT NULL,
    job_file_id INTEGER,
    detail TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS setting (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS capture_device (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    transport TEXT NOT NULL DEFAULT 'wifi' CHECK (transport IN ('wifi','usb','bluetooth')),
    paired_at TEXT NOT NULL,
    last_seen TEXT,
    key_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS printer_profile (
    printer_name TEXT PRIMARY KEY,
    duplex_mode TEXT NOT NULL DEFAULT 'auto_long'
        CHECK (duplex_mode IN ('auto_long','auto_short','manual_flip')),
    offset_x_mm REAL NOT NULL DEFAULT 0,
    offset_y_mm REAL NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS ix_job_day ON job(day);
CREATE INDEX IF NOT EXISTS ix_ledger_customer ON ledger_entry(customer_id);
CREATE INDEX IF NOT EXISTS ix_job_file_purge ON job_file(purge_at) WHERE purged_at IS NULL;
