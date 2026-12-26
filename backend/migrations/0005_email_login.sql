-- Email and password sign-in, email links, licence timing (26 Dec 2026).
ALTER TABLE accounts ADD COLUMN password_hash TEXT;
ALTER TABLE accounts ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0;
UPDATE accounts SET email_verified = 1 WHERE google_sub IS NOT NULL;
CREATE TABLE IF NOT EXISTS auth_tokens (
  token_hash TEXT PRIMARY KEY,
  account_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('reset','verify')),
  expires_at TEXT NOT NULL,
  used_at TEXT,
  created_at TEXT NOT NULL
);
UPDATE licences SET grace_days = 3 WHERE status = 'active' AND plan <> 'trial';
