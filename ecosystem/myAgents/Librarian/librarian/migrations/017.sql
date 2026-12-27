-- Schema 017 (M3): output reviews and durable copy/export publish journal.
CREATE TABLE IF NOT EXISTS output_reviews (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,
  binding TEXT NOT NULL,
  subject TEXT NOT NULL,
  expiry TEXT NOT NULL,
  state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS output_journal (
  op_id TEXT PRIMARY KEY,
  approval_id TEXT UNIQUE NOT NULL,
  parent_identity TEXT NOT NULL,
  target TEXT NOT NULL,
  stage_identity TEXT NOT NULL,
  manifest_digest TEXT NOT NULL,
  phase TEXT NOT NULL
);
