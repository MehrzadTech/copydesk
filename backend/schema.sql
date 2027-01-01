-- CopyDesk cloud database (Cloudflare D1). See docs/BACKEND_ARCHITECTURE.md.
-- Never add columns for scans, photos, ID numbers, form values or customer phone numbers.

CREATE TABLE IF NOT EXISTS accounts (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL DEFAULT '',
  google_sub TEXT UNIQUE,
  created_at TEXT NOT NULL,
  last_login_at TEXT,
  trial_used_at TEXT,
  password_hash TEXT,
  email_verified INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  account_id TEXT NOT NULL REFERENCES accounts(id),
  device_name TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  last_used_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_account ON sessions(account_id);

CREATE TABLE IF NOT EXISTS shops (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  city TEXT NOT NULL DEFAULT '',
  area_type TEXT NOT NULL DEFAULT '',
  plan TEXT NOT NULL DEFAULT 'counter',
  owner_email TEXT NOT NULL DEFAULT '',
  account_id TEXT REFERENCES accounts(id),
  ledger_sync INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  phone TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS shops_owner_email ON shops(owner_email);
CREATE INDEX IF NOT EXISTS shops_account ON shops(account_id);

CREATE TABLE IF NOT EXISTS licences (
  id TEXT PRIMARY KEY,
  shop_id TEXT NOT NULL REFERENCES shops(id),
  plan TEXT NOT NULL,
  modules TEXT NOT NULL,
  issued_on TEXT NOT NULL,
  valid_until TEXT NOT NULL,
  grace_days INTEGER NOT NULL DEFAULT 15,
  machine_hash TEXT,
  activation_key_hash TEXT UNIQUE,
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked')),
  key_id TEXT NOT NULL DEFAULT '',
  transfers INTEGER NOT NULL DEFAULT 0,
  activated_at TEXT,
  last_checkin_at TEXT,
  app_version TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  seats INTEGER NOT NULL DEFAULT 1,
  key_enc TEXT
);
CREATE INDEX IF NOT EXISTS licences_shop ON licences(shop_id);

CREATE TABLE IF NOT EXISTS devices (
  id TEXT PRIMARY KEY,
  shop_id TEXT NOT NULL REFERENCES shops(id),
  licence_id TEXT,
  kind TEXT NOT NULL CHECK (kind IN ('desktop','capture')),
  name TEXT NOT NULL DEFAULT '',
  token_hash TEXT UNIQUE,
  app_version TEXT NOT NULL DEFAULT '',
  last_seen TEXT,
  created_at TEXT NOT NULL,
  removed_at TEXT,
  machine_hash TEXT
);
CREATE INDEX IF NOT EXISTS devices_shop ON devices(shop_id);

-- One row per PC per day (pc = start of the PC's machine hash); the owner's view adds a shop's PCs.
CREATE TABLE IF NOT EXISTS daily_totals (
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
  pages INTEGER NOT NULL DEFAULT 0,
  stock TEXT NOT NULL DEFAULT '',
  printed INTEGER,
  printed_billed INTEGER,
  PRIMARY KEY (shop_id, pc, day)
);

-- Token lines: services and money only. No customer name, purpose, phone or file.
CREATE TABLE IF NOT EXISTS token_lines (
  shop_id TEXT NOT NULL REFERENCES shops(id),
  pc TEXT NOT NULL DEFAULT '',
  day TEXT NOT NULL,
  token_no INTEGER NOT NULL,
  time TEXT NOT NULL DEFAULT '',
  services TEXT NOT NULL DEFAULT '',
  total INTEGER NOT NULL DEFAULT 0,
  paid INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'waiting',
  pages INTEGER NOT NULL DEFAULT 0,
  pay TEXT NOT NULL DEFAULT '',
  customer TEXT NOT NULL DEFAULT '',
  staff TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (shop_id, pc, day, token_no)
);

-- Opt-in ledger sync: display name and balance only.
CREATE TABLE IF NOT EXISTS ledger_sync (
  shop_id TEXT NOT NULL REFERENCES shops(id),
  pc TEXT NOT NULL DEFAULT '',
  display_name TEXT NOT NULL,
  balance INTEGER NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (shop_id, pc, display_name)
);

CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS rate_limits (
  bucket TEXT PRIMARY KEY,
  count INTEGER NOT NULL,
  window_start INTEGER NOT NULL
);

-- Package orders placed on the website. Payment is checked by hand by Mehrzad Technologies.
CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY,
  shop_id TEXT NOT NULL REFERENCES shops(id),
  account_id TEXT NOT NULL REFERENCES accounts(id),
  package TEXT NOT NULL,
  plan TEXT NOT NULL,
  period TEXT NOT NULL CHECK (period IN ('month','quarter','year')),
  amount INTEGER NOT NULL,
  method TEXT NOT NULL,
  reference TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','cancelled')),
  note TEXT NOT NULL DEFAULT '',
  licence_id TEXT,
  created_at TEXT NOT NULL,
  decided_at TEXT,
  pcs INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS orders_shop ON orders(shop_id);
CREATE INDEX IF NOT EXISTS orders_status ON orders(status);
-- Admin page: prices and payment details saved from copydesk.mehrzad.pk/admin.
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- PCs activated on each licence. A licence for N PCs takes at most N; only the admin frees a place.
CREATE TABLE IF NOT EXISTS licence_pcs (
  licence_id TEXT NOT NULL,
  machine_hash TEXT NOT NULL,
  added_at TEXT NOT NULL,
  last_checkin_at TEXT,
  app_version TEXT NOT NULL DEFAULT '',
  pc_no INTEGER NOT NULL DEFAULT 0,
  pc_name TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (licence_id, machine_hash)
);

-- Every key issued and every PC activated or freed, for the admin's key log.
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

-- One-use links sent by email (password reset, email check). Only a hash of the link is kept.
CREATE TABLE IF NOT EXISTS auth_tokens (
  token_hash TEXT PRIMARY KEY,
  account_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('reset','verify')),
  expires_at TEXT NOT NULL,
  used_at TEXT,
  created_at TEXT NOT NULL
);

-- Job Portal (26 Dec 2026): government jobs, results, admissions, scholarships and notices posted by
-- Mehrzad Technologies on /admin. Shops read them on the desktop, the phone and the website; the
-- forms are kept as base64 text in pieces (D1 hands BLOBs back as number arrays, which is slow).
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL DEFAULT 'job' CHECK (kind IN ('job','result','admit_card','admission','scholarship','notice')),
  title TEXT NOT NULL,
  department TEXT NOT NULL DEFAULT '',
  test_body TEXT NOT NULL DEFAULT '',
  province TEXT NOT NULL DEFAULT 'All Pakistan',
  district TEXT NOT NULL DEFAULT '',
  posts INTEGER,
  qualification TEXT NOT NULL DEFAULT '',
  age_limit TEXT NOT NULL DEFAULT '',
  fee TEXT NOT NULL DEFAULT '',
  how_to_apply TEXT NOT NULL DEFAULT '',
  official_url TEXT NOT NULL DEFAULT '',
  last_date TEXT,
  published_on TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
  created_by TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_live ON jobs(status, last_date);
CREATE TABLE IF NOT EXISTS job_files (
  id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  name TEXT NOT NULL,
  mime TEXT NOT NULL,
  size INTEGER NOT NULL,
  pieces INTEGER NOT NULL,
  label TEXT NOT NULL DEFAULT 'Application form',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS job_files_job ON job_files(job_id);
CREATE TABLE IF NOT EXISTS job_file_pieces (
  file_id TEXT NOT NULL,
  n INTEGER NOT NULL,
  data TEXT NOT NULL,
  PRIMARY KEY (file_id, n)
);

-- One shop setup shared by all of a shop's PCs (rate list, document presets, certificate header,
-- shop name). rev numbers rise per shop, so a PC asks only for what changed since its last look.
CREATE TABLE IF NOT EXISTS shop_settings (
  shop_id TEXT NOT NULL,
  key TEXT NOT NULL,
  value TEXT NOT NULL,
  rev INTEGER NOT NULL,
  updated_at TEXT NOT NULL,
  pc TEXT NOT NULL DEFAULT '',
  pc_name TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (shop_id, key)
);

-- Support: crash reports and feedback sent from the apps, for /admin.
CREATE TABLE IF NOT EXISTS app_reports (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('crash','feedback')),
  at TEXT NOT NULL,
  shop_id TEXT NOT NULL DEFAULT '',
  pc_name TEXT NOT NULL DEFAULT '',
  app TEXT NOT NULL DEFAULT 'desktop',
  app_version TEXT NOT NULL DEFAULT '',
  os TEXT NOT NULL DEFAULT '',
  message TEXT NOT NULL DEFAULT '',
  detail TEXT NOT NULL DEFAULT '',
  contact TEXT NOT NULL DEFAULT '',
  screenshot TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','seen','done'))
);
CREATE INDEX IF NOT EXISTS app_reports_kind ON app_reports(kind, id);

-- The counter phone asks a PC to record a payment on one of its tokens; the PC picks it up and reports back.
CREATE TABLE IF NOT EXISTS shop_commands (
  id INTEGER PRIMARY KEY,
  shop_id TEXT NOT NULL,
  pc TEXT NOT NULL,
  kind TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL,
  created_by TEXT NOT NULL DEFAULT '',
  done_at TEXT,
  ok INTEGER NOT NULL DEFAULT 0,
  result TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS shop_commands_pc ON shop_commands(shop_id, pc, done_at);

-- Word and Excel templates and public government forms, managed on /admin; the file sits in job_files
-- under the template's id. Shops download published ones.
CREATE TABLE IF NOT EXISTS doc_templates (
  id TEXT PRIMARY KEY,
  folder TEXT NOT NULL,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'docx',
  layout TEXT NOT NULL DEFAULT 'a4',
  tags TEXT NOT NULL DEFAULT '',
  source_name TEXT NOT NULL DEFAULT '',
  source_url TEXT NOT NULL DEFAULT '',
  checked_on TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
