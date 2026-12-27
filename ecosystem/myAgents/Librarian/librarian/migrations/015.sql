-- No original text in the new index. Only owner-reviewed lines of live,
-- granted documents can be read. Revision changes suspend distribution.
CREATE TABLE IF NOT EXISTS citations (
  id TEXT PRIMARY KEY, project TEXT NOT NULL, source TEXT NOT NULL,
  revision TEXT NOT NULL, locator INTEGER NOT NULL, kind TEXT NOT NULL,
  target TEXT, target_rev TEXT, recorded TEXT NOT NULL, epoch INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS citations_project ON citations(project,kind,recorded);
CREATE INDEX IF NOT EXISTS citations_source ON citations(project,source,revision);
CREATE TABLE IF NOT EXISTS method_terms (
  destination TEXT NOT NULL, term TEXT NOT NULL, item TEXT NOT NULL REFERENCES citations(id) ON DELETE CASCADE,
  grant_id TEXT NOT NULL, PRIMARY KEY(destination,term,item)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS method_item ON method_terms(item);
