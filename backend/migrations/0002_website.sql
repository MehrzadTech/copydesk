-- 2026-12-26: website sign-up, free trial and package orders.
ALTER TABLE accounts ADD COLUMN trial_used_at TEXT;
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
  decided_at TEXT
);
CREATE INDEX IF NOT EXISTS orders_shop ON orders(shop_id);
CREATE INDEX IF NOT EXISTS orders_status ON orders(status);
