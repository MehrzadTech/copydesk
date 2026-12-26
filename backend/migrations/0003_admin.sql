-- Admin page: prices and payment details saved from copydesk.mehrzad.pk/admin.
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
