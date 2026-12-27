-- Schema 7: Wave 1 corrective repairs (version-bound obligations, execution occurrences, active-edge indexes).
ALTER TABLE obligations ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE resolution_events ADD COLUMN expected_version INTEGER;

CREATE TABLE IF NOT EXISTS execution_occurrences (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  execution_id TEXT NOT NULL,
  suite TEXT NOT NULL,
  environment TEXT NOT NULL,
  selection TEXT,
  report_digest TEXT NOT NULL,
  input_digest TEXT,
  log_sha256 TEXT,
  started REAL,
  ended REAL,
  ingested REAL NOT NULL,
  result TEXT NOT NULL,
  outcome TEXT NOT NULL REFERENCES outcomes(id),
  g INTEGER NOT NULL REFERENCES generations(g),
  is_duplicate INTEGER NOT NULL DEFAULT 0,
  is_disputed INTEGER NOT NULL DEFAULT 0,
  dispute_reasons TEXT
);
CREATE INDEX IF NOT EXISTS execution_occurrences_by_exec
  ON execution_occurrences(project, execution_id, g);
CREATE INDEX IF NOT EXISTS execution_occurrences_by_dispute
  ON execution_occurrences(project, is_disputed, g);
CREATE TRIGGER IF NOT EXISTS execution_occurrences_fixed
  BEFORE UPDATE ON execution_occurrences
  BEGIN SELECT RAISE(ABORT, 'execution occurrences are append only'); END;
CREATE TRIGGER IF NOT EXISTS execution_occurrences_kept
  BEFORE DELETE ON execution_occurrences
  BEGIN SELECT RAISE(ABORT, 'execution occurrences are append only'); END;

CREATE INDEX IF NOT EXISTS edge_active ON edges(relation, reviewed, valid_from, revoked_g);
CREATE INDEX IF NOT EXISTS edge_subject_active ON edges(subject, reviewed, valid_from, revoked_g, relation, target);
CREATE INDEX IF NOT EXISTS edge_target_active ON edges(target, reviewed, valid_from, revoked_g, relation, subject);
