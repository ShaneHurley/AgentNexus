-- Schema 016 (M2): stable workspace identity, explicit retention opt-in,
-- version families, selection events, byte spans, run provenance, and reuse outcomes.
CREATE TABLE IF NOT EXISTS workspace_identity (
  singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
  uid TEXT UNIQUE NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_retention (
  project_id TEXT PRIMARY KEY,
  enabled INTEGER NOT NULL DEFAULT 0,
  quota_bytes INTEGER NOT NULL DEFAULT 0 CHECK (quota_bytes >= 0),
  selection_digest TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS family_members (
  family_id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  member_id TEXT NOT NULL,
  root_ref TEXT NOT NULL,
  revision TEXT NOT NULL,
  state TEXT NOT NULL,
  PRIMARY KEY(family_id, member_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_family_one_active
  ON family_members(family_id) WHERE state='active';
CREATE TABLE IF NOT EXISTS selection_events (
  id TEXT PRIMARY KEY,
  family_id TEXT NOT NULL,
  member_id TEXT NOT NULL,
  revision TEXT NOT NULL,
  prior TEXT,
  actor TEXT NOT NULL,
  reason TEXT NOT NULL,
  g INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence_spans (
  id TEXT PRIMARY KEY,
  doc TEXT NOT NULL,
  rev TEXT NOT NULL,
  start_byte INTEGER NOT NULL,
  end_byte INTEGER NOT NULL,
  span_digest TEXT NOT NULL,
  anchor TEXT NOT NULL,
  kind TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_evidence_spans_doc_rev
  ON evidence_spans(doc, rev);
CREATE TABLE IF NOT EXISTS run_provenance (
  execution_id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  issuer TEXT NOT NULL,
  input_digest TEXT NOT NULL,
  receipt_digest TEXT NOT NULL,
  trust TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS use_outcomes (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  method_version TEXT NOT NULL,
  state TEXT NOT NULL,
  test_ref TEXT NOT NULL
);
-- Advance authority epoch and expire legacy packets so pre-016 approvals cannot carry over.
UPDATE packets SET expiry=0;
