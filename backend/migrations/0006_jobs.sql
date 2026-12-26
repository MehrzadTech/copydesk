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

-- Job records from every PC, for the shop's other PCs and the owner's phone: pages, how it was paid,
-- and the customer's display name only when the owner switched ledger sync on. No phone numbers.
ALTER TABLE token_lines ADD COLUMN pages INTEGER NOT NULL DEFAULT 0;
ALTER TABLE token_lines ADD COLUMN pay TEXT NOT NULL DEFAULT '';
ALTER TABLE token_lines ADD COLUMN customer TEXT NOT NULL DEFAULT '';

-- PC names from the subscription: one PC is named after the shop; with two or more, the first is
-- "<Shop> Main PC" and the others "<Shop> PC-2", "PC-3" and so on.
ALTER TABLE licence_pcs ADD COLUMN pc_no INTEGER NOT NULL DEFAULT 0;
ALTER TABLE licence_pcs ADD COLUMN pc_name TEXT NOT NULL DEFAULT '';

-- Day report for the owner's phone: pages printed and stock running low, per PC.
ALTER TABLE daily_totals ADD COLUMN pages INTEGER NOT NULL DEFAULT 0;
ALTER TABLE daily_totals ADD COLUMN stock TEXT NOT NULL DEFAULT '';
