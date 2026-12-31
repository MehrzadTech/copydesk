-- Generated from desktop/app/storage/schema.py. Shared with the Android app and website.
-- catalog.db: presets and templates shipped by Mehrzad Technologies in signed packs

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
