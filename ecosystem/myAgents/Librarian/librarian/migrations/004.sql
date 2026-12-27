CREATE TABLE IF NOT EXISTS project_alias_spans (
  alias TEXT NOT NULL,
  project TEXT NOT NULL,
  from_g INTEGER NOT NULL REFERENCES generations(g),
  to_g INTEGER REFERENCES generations(g),
  PRIMARY KEY(alias, from_g)
);
INSERT OR IGNORE INTO project_alias_spans(alias,project,from_g,to_g)
  SELECT alias,project,g,NULL FROM project_aliases;
CREATE INDEX IF NOT EXISTS revisions_by_sha ON revisions(sha256);
