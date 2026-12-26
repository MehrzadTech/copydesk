-- PCs per licence, per-PC daily totals, client records and key log (26 Dec 2026).
ALTER TABLE orders ADD COLUMN pcs INTEGER NOT NULL DEFAULT 1;
ALTER TABLE licences ADD COLUMN seats INTEGER NOT NULL DEFAULT 1;
ALTER TABLE devices ADD COLUMN machine_hash TEXT;
ALTER TABLE shops ADD COLUMN phone TEXT NOT NULL DEFAULT '';
ALTER TABLE licences ADD COLUMN key_enc TEXT;

CREATE TABLE IF NOT EXISTS licence_pcs (
  licence_id TEXT NOT NULL,
  machine_hash TEXT NOT NULL,
  added_at TEXT NOT NULL,
  last_checkin_at TEXT,
  app_version TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (licence_id, machine_hash)
);
INSERT OR IGNORE INTO licence_pcs(licence_id, machine_hash, added_at, last_checkin_at, app_version)
  SELECT id, machine_hash, COALESCE(activated_at, created_at), last_checkin_at, app_version FROM licences WHERE machine_hash IS NOT NULL;

CREATE TABLE IF NOT EXISTS key_log (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  kind TEXT NOT NULL,
  shop_id TEXT NOT NULL,
  licence_id TEXT NOT NULL DEFAULT '',
  pcs INTEGER NOT NULL DEFAULT 1,
  pc TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS key_log_shop ON key_log(shop_id);

CREATE TABLE daily_totals_new (
  shop_id TEXT NOT NULL REFERENCES shops(id),
  pc TEXT NOT NULL DEFAULT '',
  day TEXT NOT NULL,
  jobs INTEGER NOT NULL DEFAULT 0,
  delivered INTEGER NOT NULL DEFAULT 0,
  billed INTEGER NOT NULL DEFAULT 0,
  opening INTEGER NOT NULL DEFAULT 0,
  cash_in INTEGER NOT NULL DEFAULT 0,
  cash_out INTEGER NOT NULL DEFAULT 0,
  digital_in INTEGER NOT NULL DEFAULT 0,
  new_udhaar INTEGER NOT NULL DEFAULT 0,
  udhaar_received INTEGER NOT NULL DEFAULT 0,
  udhaar_total INTEGER NOT NULL DEFAULT 0,
  closed INTEGER NOT NULL DEFAULT 0,
  counted INTEGER,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (shop_id, pc, day)
);
INSERT INTO daily_totals_new(shop_id, pc, day, jobs, delivered, billed, opening, cash_in, cash_out, digital_in, new_udhaar, udhaar_received, udhaar_total, closed, counted, updated_at)
  SELECT shop_id, '', day, jobs, delivered, billed, opening, cash_in, cash_out, digital_in, new_udhaar, udhaar_received, udhaar_total, closed, counted, updated_at FROM daily_totals;
DROP TABLE daily_totals;
ALTER TABLE daily_totals_new RENAME TO daily_totals;

CREATE TABLE token_lines_new (
  shop_id TEXT NOT NULL REFERENCES shops(id),
  pc TEXT NOT NULL DEFAULT '',
  day TEXT NOT NULL,
  token_no INTEGER NOT NULL,
  time TEXT NOT NULL DEFAULT '',
  services TEXT NOT NULL DEFAULT '',
  total INTEGER NOT NULL DEFAULT 0,
  paid INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'waiting',
  PRIMARY KEY (shop_id, pc, day, token_no)
);
INSERT INTO token_lines_new(shop_id, pc, day, token_no, time, services, total, paid, status)
  SELECT shop_id, '', day, token_no, time, services, total, paid, status FROM token_lines;
DROP TABLE token_lines;
ALTER TABLE token_lines_new RENAME TO token_lines;

CREATE TABLE ledger_sync_new (
  shop_id TEXT NOT NULL REFERENCES shops(id),
  pc TEXT NOT NULL DEFAULT '',
  display_name TEXT NOT NULL,
  balance INTEGER NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (shop_id, pc, display_name)
);
INSERT INTO ledger_sync_new(shop_id, pc, display_name, balance, updated_at)
  SELECT shop_id, '', display_name, balance, updated_at FROM ledger_sync;
DROP TABLE ledger_sync;
ALTER TABLE ledger_sync_new RENAME TO ledger_sync;
