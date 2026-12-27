-- Schema 8: Logical project identity, component boundaries, grants, policy epochs, discovery previews, forget/redaction.

CREATE TABLE IF NOT EXISTS policy_epochs (
  epoch INTEGER PRIMARY KEY AUTOINCREMENT,
  policy_hash TEXT NOT NULL,
  g INTEGER NOT NULL REFERENCES generations(g),
  reason TEXT NOT NULL,
  created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS policy_epochs_by_g ON policy_epochs(g, epoch);

CREATE TABLE IF NOT EXISTS projects (
  project_id TEXT PRIMARY KEY,
  canonical_name TEXT UNIQUE NOT NULL,
  kind TEXT NOT NULL DEFAULT 'single',
  status TEXT NOT NULL DEFAULT 'active',
  created_g INTEGER NOT NULL REFERENCES generations(g),
  updated_g INTEGER NOT NULL REFERENCES generations(g),
  policy_epoch INTEGER NOT NULL DEFAULT 1,
  metadata TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS projects_by_status ON projects(status, canonical_name);

CREATE TABLE IF NOT EXISTS components (
  component_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  name TEXT NOT NULL,
  root_path TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'component',
  evidence TEXT NOT NULL DEFAULT '{}',
  valid_from INTEGER NOT NULL REFERENCES generations(g),
  valid_to INTEGER REFERENCES generations(g),
  UNIQUE(project_id, root_path, valid_from)
);
CREATE INDEX IF NOT EXISTS components_by_project ON components(project_id, valid_to, root_path);
CREATE INDEX IF NOT EXISTS components_by_path ON components(root_path, valid_to);

CREATE TABLE IF NOT EXISTS component_roots (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  component_id TEXT REFERENCES components(component_id),
  path TEXT NOT NULL,
  ownership TEXT NOT NULL DEFAULT 'owned',
  from_g INTEGER NOT NULL REFERENCES generations(g),
  to_g INTEGER REFERENCES generations(g)
);
CREATE INDEX IF NOT EXISTS component_roots_active ON component_roots(path, from_g, to_g);
CREATE INDEX IF NOT EXISTS component_roots_project ON component_roots(project_id, from_g, to_g);

CREATE TABLE IF NOT EXISTS project_grants (
  grant_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(project_id),
  grantee TEXT NOT NULL,
  scope TEXT NOT NULL DEFAULT 'read',
  policy_epoch INTEGER NOT NULL DEFAULT 1,
  granted_g INTEGER NOT NULL REFERENCES generations(g),
  revoked_g INTEGER REFERENCES generations(g),
  reason TEXT NOT NULL,
  actor TEXT NOT NULL,
  created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS project_grants_active
  ON project_grants(project_id, grantee, scope, granted_g, revoked_g);

CREATE TABLE IF NOT EXISTS discovery_previews (
  preview_id TEXT PRIMARY KEY,
  root_path TEXT NOT NULL,
  device INTEGER NOT NULL,
  inode INTEGER NOT NULL,
  mode TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  payload TEXT NOT NULL,
  policy_hash TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'pending',
  created TEXT NOT NULL,
  confirmed_g INTEGER REFERENCES generations(g)
);
CREATE INDEX IF NOT EXISTS discovery_previews_by_state ON discovery_previews(state, created);

CREATE TABLE IF NOT EXISTS forget_events (
  forget_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  target_type TEXT NOT NULL,
  target_id TEXT NOT NULL,
  content_key TEXT,
  g INTEGER NOT NULL REFERENCES generations(g),
  policy_epoch INTEGER NOT NULL DEFAULT 1,
  reason TEXT NOT NULL,
  actor TEXT NOT NULL,
  created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS forget_events_by_target
  ON forget_events(project_id, target_type, target_id, g);
CREATE INDEX IF NOT EXISTS forget_events_by_key
  ON forget_events(project_id, content_key);

CREATE TABLE IF NOT EXISTS redaction_rules (
  rule_id TEXT PRIMARY KEY,
  project_id TEXT,
  surface TEXT NOT NULL DEFAULT 'all',
  pattern TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'path_or_secret',
  enabled INTEGER NOT NULL DEFAULT 1,
  valid_from INTEGER NOT NULL REFERENCES generations(g),
  valid_to INTEGER REFERENCES generations(g),
  created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS redaction_rules_active
  ON redaction_rules(enabled, surface, valid_from, valid_to);
