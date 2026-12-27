-- Schema 018 (M4): claims, reverse support dependencies, and automatic drift queue.
CREATE TABLE IF NOT EXISTS claims (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  document_span TEXT NOT NULL,
  predicate TEXT NOT NULL,
  expected TEXT NOT NULL,
  unit TEXT NOT NULL,
  conditions TEXT NOT NULL,
  date TEXT NOT NULL,
  locked INTEGER NOT NULL DEFAULT 0,
  historical_rev TEXT,
  state TEXT NOT NULL,
  base_digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claim_support (
  claim_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  source_id TEXT NOT NULL,
  span_id TEXT,
  receipt_id TEXT,
  FOREIGN KEY(claim_id) REFERENCES claims(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_claim_support_lookup
  ON claim_support(kind, source_id, claim_id);
CREATE TABLE IF NOT EXISTS claim_queue (
  claim_id TEXT NOT NULL,
  g INTEGER NOT NULL,
  reason TEXT NOT NULL,
  state TEXT NOT NULL,
  PRIMARY KEY(claim_id, g)
);
