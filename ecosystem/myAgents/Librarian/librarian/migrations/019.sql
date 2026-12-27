-- Schema 019 (H8): soft-tombstone withdrawn citations so audit history survives
-- while withdrawn evidence never reappears in active reads, briefs, or reuse.
ALTER TABLE citations ADD COLUMN withdrawn_at TEXT;
ALTER TABLE citations ADD COLUMN withdrawn_reason TEXT;
CREATE INDEX IF NOT EXISTS citations_active ON citations(project, kind, recorded)
  WHERE withdrawn_at IS NULL;
