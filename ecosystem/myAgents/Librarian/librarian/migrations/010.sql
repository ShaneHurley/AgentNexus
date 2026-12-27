-- Schema 10: Lossless Markdown history store, safe docs publication, and virtual collections.

CREATE TABLE IF NOT EXISTS md_objects (
  project_id TEXT NOT NULL,
  content_key TEXT NOT NULL,
  raw_bytes INTEGER NOT NULL CHECK(raw_bytes >= 0),
  stored_bytes INTEGER NOT NULL CHECK(stored_bytes >= 0),
  codec TEXT NOT NULL CHECK(codec IN ('raw', 'zlib')),
  codec_version INTEGER NOT NULL DEFAULT 1,
  payload BLOB NOT NULL,
  integrity_meta TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  PRIMARY KEY(project_id, content_key)
);

CREATE TABLE IF NOT EXISTS md_versions (
  version_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  logical_doc_id TEXT NOT NULL,
  rel_path TEXT NOT NULL,
  source_rev TEXT REFERENCES revisions(rev),
  generation INTEGER NOT NULL REFERENCES generations(g),
  content_key TEXT NOT NULL,
  origin TEXT NOT NULL,
  captured_at TEXT NOT NULL,
  parent_version_id TEXT REFERENCES md_versions(version_id),
  reason TEXT NOT NULL,
  policy_state TEXT NOT NULL DEFAULT 'active',
  FOREIGN KEY(project_id, content_key) REFERENCES md_objects(project_id, content_key)
);
CREATE INDEX IF NOT EXISTS md_versions_doc ON md_versions(project_id, logical_doc_id, captured_at);
CREATE INDEX IF NOT EXISTS md_versions_path ON md_versions(project_id, rel_path, generation);
CREATE INDEX IF NOT EXISTS md_versions_key ON md_versions(project_id, content_key);

CREATE TRIGGER IF NOT EXISTS md_versions_immutable_delete
  BEFORE DELETE ON md_versions
  BEGIN SELECT RAISE(ABORT, 'md_versions are immutable'); END;

CREATE TRIGGER IF NOT EXISTS md_versions_immutable_fields
  BEFORE UPDATE ON md_versions
  WHEN OLD.version_id != NEW.version_id
    OR OLD.project_id != NEW.project_id
    OR OLD.logical_doc_id != NEW.logical_doc_id
    OR OLD.rel_path != NEW.rel_path
    OR coalesce(OLD.source_rev, '') != coalesce(NEW.source_rev, '')
    OR OLD.generation != NEW.generation
    OR OLD.content_key != NEW.content_key
    OR OLD.origin != NEW.origin
    OR OLD.captured_at != NEW.captured_at
    OR coalesce(OLD.parent_version_id, '') != coalesce(NEW.parent_version_id, '')
    OR OLD.reason != NEW.reason
  BEGIN SELECT RAISE(ABORT, 'md_versions historical fields are immutable'); END;

CREATE TABLE IF NOT EXISTS md_heads (
  project_id TEXT NOT NULL,
  logical_doc_id TEXT NOT NULL,
  rel_path TEXT NOT NULL,
  head_version_id TEXT NOT NULL REFERENCES md_versions(version_id),
  expected_predecessor TEXT,
  last_published_hash TEXT,
  branch_state TEXT NOT NULL DEFAULT 'clean',
  updated_at TEXT NOT NULL,
  PRIMARY KEY(project_id, logical_doc_id, rel_path)
);
CREATE INDEX IF NOT EXISTS md_heads_version ON md_heads(head_version_id);

CREATE TABLE IF NOT EXISTS md_search_entries (
  rowid INTEGER PRIMARY KEY,
  project_id TEXT NOT NULL,
  content_key TEXT NOT NULL,
  rel_paths TEXT NOT NULL DEFAULT '',
  headings TEXT NOT NULL DEFAULT '',
  UNIQUE(project_id, content_key),
  FOREIGN KEY(project_id, content_key) REFERENCES md_objects(project_id, content_key)
);

CREATE VIRTUAL TABLE IF NOT EXISTS md_search USING fts5(
  project_id UNINDEXED,
  content_key UNINDEXED,
  rel_paths,
  headings,
  body,
  content='',
  tokenize='unicode61'
);

CREATE TABLE IF NOT EXISTS md_publications (
  pub_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL DEFAULT '',
  generation INTEGER NOT NULL REFERENCES generations(g),
  destination TEXT NOT NULL,
  expected_old_hash TEXT,
  new_hash TEXT NOT NULL,
  temp_location TEXT,
  operation_id TEXT NOT NULL,
  state TEXT NOT NULL,
  recovery_outcome TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS md_publications_op ON md_publications(operation_id, state);
CREATE INDEX IF NOT EXISTS md_publications_dest ON md_publications(destination, generation);

CREATE TABLE IF NOT EXISTS docs_manifests (
  manifest_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL DEFAULT '',
  generation INTEGER NOT NULL REFERENCES generations(g),
  mode TEXT NOT NULL,
  docs_root TEXT NOT NULL,
  home_path TEXT NOT NULL,
  renderer_version INTEGER NOT NULL,
  files_json TEXT NOT NULL,
  manifest_hash TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS docs_manifests_active ON docs_manifests(project_id, active, generation);

CREATE TABLE IF NOT EXISTS virtual_collections (
  collection_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'virtual',
  generation INTEGER NOT NULL REFERENCES generations(g),
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS virtual_collections_project ON virtual_collections(project_id, generation);
