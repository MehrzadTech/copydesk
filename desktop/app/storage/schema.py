"""SQL schema for shop.db and catalog.db.

shared/models/schema.sql and catalog.sql hold the same text for the Android app and website.
"""

SHOP_SCHEMA = """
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

-- Stock the shop counts (paper, toner, lamination pouches). What was used comes from the jobs billed
-- since the last count, so nothing has to be typed after each job.
CREATE TABLE IF NOT EXISTS stock_item (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT 'ream',
    per_unit REAL NOT NULL DEFAULT 500,
    uses TEXT NOT NULL DEFAULT '',
    counted_qty REAL NOT NULL DEFAULT 0,
    counted_at TEXT NOT NULL,
    alert_at REAL NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1
);

-- Customer forms service: details a customer agreed to have kept on THIS PC to fill their forms
-- faster. Never sent to the cloud or to the shop's other PCs; removed after 90 days unused.
CREATE TABLE IF NOT EXISTS customer_profile (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    father_name TEXT NOT NULL DEFAULT '',
    cnic TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    dob TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    qualification TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    consent_at TEXT NOT NULL,
    consent_by INTEGER,
    last_used TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- Daily job folders on the shop's drive (a CopyDesk folder on D: or the Desktop, one folder per day). ID copies go after id_keep_days
-- (default 30) unless the job is kept for the customer; other files stay until deleted (or other_keep_days).
CREATE TABLE IF NOT EXISTS archive_file (
    id INTEGER PRIMARY KEY,
    job_id INTEGER REFERENCES job(id),
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    delete_after TEXT,
    deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS archive_file_job ON archive_file(job_id);

-- School papers typed at the counter, kept so a teacher can come back for changes or the next term.
CREATE TABLE IF NOT EXISTS school_paper (
    id INTEGER PRIMARY KEY,
    school TEXT NOT NULL DEFAULT '',
    class TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    exam TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Printer page counters read at the start and end of the day, against the pages billed.
CREATE TABLE IF NOT EXISTS printer_count (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    printer TEXT NOT NULL,
    start_count INTEGER,
    end_count INTEGER,
    staff_id INTEGER,
    updated_at TEXT NOT NULL,
    UNIQUE (day, printer)
);

-- Pages each print job sent to this PC's printers, read from the Windows print queue. Never the document's name.
CREATE TABLE IF NOT EXISTS print_log (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    at TEXT NOT NULL,
    printer TEXT NOT NULL,
    job_no INTEGER NOT NULL,
    submitted TEXT NOT NULL,
    pages INTEGER NOT NULL,
    UNIQUE (printer, job_no, submitted)
);
CREATE INDEX IF NOT EXISTS print_log_day ON print_log(day);

-- Optional: the shop's own expenses, for monthly profit (Main PC only).
CREATE TABLE IF NOT EXISTS expense (
    id INTEGER PRIMARY KEY,
    day TEXT NOT NULL,
    category TEXT NOT NULL,
    amount REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    staff_id INTEGER,
    created_at TEXT NOT NULL
);

-- Document lists of job adverts the shop changed ("ad:<id>") or added itself ("own:<n>").
CREATE TABLE IF NOT EXISTS job_checklist (
    key TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT '',
    last_date TEXT NOT NULL DEFAULT '',
    fee_type TEXT NOT NULL DEFAULT 'ask',
    fee_note TEXT NOT NULL DEFAULT '',
    ad_url TEXT NOT NULL DEFAULT '',
    items_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- What a customer (token) already has ready from a list.
CREATE TABLE IF NOT EXISTS job_checklist_tick (
    job_id INTEGER NOT NULL REFERENCES job(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    item TEXT NOT NULL,
    PRIMARY KEY (job_id, key, item)
);

"""

CATALOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS portal_preset (
    id INTEGER PRIMARY KEY,
    portal TEXT NOT NULL,
    doc_type TEXT NOT NULL CHECK (doc_type IN ('photo','signature','thumb','document')),
    width_px INTEGER,
    height_px INTEGER,
    dpi INTEGER NOT NULL DEFAULT 300,
    min_kb INTEGER NOT NULL DEFAULT 0,
    max_kb INTEGER NOT NULL,
    format TEXT NOT NULL DEFAULT 'jpg' CHECK (format IN ('jpg','png','pdf')),
    background TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    verified_on TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS id_layout (
    id INTEGER PRIMARY KEY,
    doc_kind TEXT NOT NULL,
    width_mm REAL NOT NULL,
    height_mm REAL NOT NULL,
    per_page INTEGER NOT NULL DEFAULT 1,
    margin_mm REAL NOT NULL DEFAULT 10
);

CREATE TABLE IF NOT EXISTS photo_spec (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    width_mm REAL NOT NULL,
    height_mm REAL NOT NULL,
    face_ratio_min REAL NOT NULL,
    face_ratio_max REAL NOT NULL,
    background TEXT NOT NULL DEFAULT 'white',
    sheet_layouts TEXT NOT NULL DEFAULT '4,6,8,12'
);

CREATE TABLE IF NOT EXISTS form_category (
    id TEXT PRIMARY KEY,
    name_en TEXT NOT NULL,
    name_ur TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS template (
    id TEXT PRIMARY KEY,
    category_id TEXT NOT NULL REFERENCES form_category(id),
    language TEXT NOT NULL,
    title TEXT NOT NULL,
    keywords TEXT NOT NULL DEFAULT '',
    fields_json TEXT NOT NULL,
    body TEXT NOT NULL,
    paper TEXT NOT NULL DEFAULT 'A4'
);

CREATE TABLE IF NOT EXISTS checklist (
    id INTEGER PRIMARY KEY,
    exam_or_portal TEXT NOT NULL,
    items_json TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    verified_on TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS official_link (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    url TEXT NOT NULL,
    free_service_note TEXT NOT NULL DEFAULT '',
    verified_on TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    charge TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS blocked_pattern (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('keyword','colour','layout','crest')),
    value TEXT NOT NULL
);
"""
