-- Schema 9: Scale and retrieval — path-validity intervals, active FTS5, symbol index, dirty tracking, refresh journal.

CREATE TABLE IF NOT EXISTS member_intervals (
  interval_id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL,
  doc TEXT REFERENCES documents(doc),
  rev TEXT REFERENCES revisions(rev),
  device INTEGER,
  inode INTEGER,
  mtime_ns INTEGER,
  ctime_ns INTEGER,
  size INTEGER,
  sha256 TEXT,
  status TEXT NOT NULL,
  reason TEXT,
  parser TEXT,
  project_id TEXT NOT NULL DEFAULT '',
  from_g INTEGER NOT NULL REFERENCES generations(g),
  to_g INTEGER REFERENCES generations(g),
  UNIQUE(path, from_g)
);
CREATE INDEX IF NOT EXISTS member_intervals_active
  ON member_intervals(to_g, from_g, path);
CREATE INDEX IF NOT EXISTS member_intervals_range
  ON member_intervals(from_g, to_g, path);
CREATE INDEX IF NOT EXISTS member_intervals_doc
  ON member_intervals(doc, from_g, to_g);
CREATE INDEX IF NOT EXISTS member_intervals_rev
  ON member_intervals(rev);
CREATE INDEX IF NOT EXISTS member_intervals_project
  ON member_intervals(project_id, to_g, from_g, status, path);
CREATE INDEX IF NOT EXISTS member_intervals_sha
  ON member_intervals(sha256) WHERE sha256 IS NOT NULL;

CREATE VIEW IF NOT EXISTS visible_member_intervals AS
  SELECT g.g, m.interval_id, m.path, m.doc, m.rev, m.device, m.inode, m.mtime_ns,
         m.ctime_ns, m.size, m.sha256, m.status, m.reason, m.parser, m.project_id,
         m.from_g, m.to_g
  FROM generations g
  JOIN member_intervals m
    ON m.from_g <= g.g AND (m.to_g IS NULL OR m.to_g > g.g);

CREATE TABLE IF NOT EXISTS active_chunks (
  rowid INTEGER PRIMARY KEY,
  chunk TEXT UNIQUE NOT NULL,
  project_id TEXT NOT NULL DEFAULT '',
  doc TEXT NOT NULL REFERENCES documents(doc),
  rev TEXT NOT NULL REFERENCES revisions(rev),
  path TEXT NOT NULL,
  title TEXT NOT NULL,
  heading TEXT NOT NULL,
  body TEXT NOT NULL,
  symbols TEXT NOT NULL DEFAULT '',
  locator TEXT NOT NULL,
  sha256 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS active_chunks_by_project ON active_chunks(project_id, doc, rev);
CREATE INDEX IF NOT EXISTS active_chunks_by_path ON active_chunks(project_id, path);

CREATE VIRTUAL TABLE IF NOT EXISTS active_chunks_fts USING fts5(
  project_id UNINDEXED,
  title,
  heading,
  body,
  path,
  symbols,
  content='active_chunks',
  content_rowid='rowid',
  tokenize='unicode61'
);

CREATE TRIGGER IF NOT EXISTS active_chunks_ai AFTER INSERT ON active_chunks BEGIN
  INSERT INTO active_chunks_fts(rowid, project_id, title, heading, body, path, symbols)
  VALUES (new.rowid, new.project_id, new.title, new.heading, new.body, new.path, new.symbols);
END;
CREATE TRIGGER IF NOT EXISTS active_chunks_ad AFTER DELETE ON active_chunks BEGIN
  INSERT INTO active_chunks_fts(active_chunks_fts, rowid, project_id, title, heading, body, path, symbols)
  VALUES ('delete', old.rowid, old.project_id, old.title, old.heading, old.body, old.path, old.symbols);
END;
CREATE TRIGGER IF NOT EXISTS active_chunks_au AFTER UPDATE ON active_chunks BEGIN
  INSERT INTO active_chunks_fts(active_chunks_fts, rowid, project_id, title, heading, body, path, symbols)
  VALUES ('delete', old.rowid, old.project_id, old.title, old.heading, old.body, old.path, old.symbols);
  INSERT INTO active_chunks_fts(rowid, project_id, title, heading, body, path, symbols)
  VALUES (new.rowid, new.project_id, new.title, new.heading, new.body, new.path, new.symbols);
END;

CREATE TABLE IF NOT EXISTS symbols (
  symbol_id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id TEXT NOT NULL DEFAULT '',
  doc TEXT NOT NULL REFERENCES documents(doc),
  rev TEXT NOT NULL REFERENCES revisions(rev),
  chunk TEXT REFERENCES chunks(chunk),
  path TEXT NOT NULL,
  raw_symbol TEXT NOT NULL,
  normalized_symbol TEXT NOT NULL,
  split_tokens TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'identifier',
  locator TEXT
);
CREATE INDEX IF NOT EXISTS symbols_raw ON symbols(project_id, raw_symbol);
CREATE INDEX IF NOT EXISTS symbols_norm ON symbols(project_id, normalized_symbol);
CREATE INDEX IF NOT EXISTS symbols_rev ON symbols(rev);

CREATE TABLE IF NOT EXISTS dirty_paths (
  path TEXT PRIMARY KEY,
  reason TEXT NOT NULL,
  observed_at TEXT NOT NULL,
  generation INTEGER NOT NULL REFERENCES generations(g),
  state TEXT NOT NULL DEFAULT 'pending'
);
CREATE INDEX IF NOT EXISTS dirty_paths_state ON dirty_paths(state, path);

CREATE TABLE IF NOT EXISTS refresh_journal (
  op_id TEXT PRIMARY KEY,
  base_g INTEGER NOT NULL REFERENCES generations(g),
  target_g INTEGER REFERENCES generations(g),
  kind TEXT NOT NULL,
  state TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '{}',
  started_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX IF NOT EXISTS refresh_journal_state ON refresh_journal(state, started_at);
