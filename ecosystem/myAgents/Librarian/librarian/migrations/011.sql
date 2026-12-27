-- Support current scoped chunk joins without repeatedly scanning the active corpus.
CREATE INDEX IF NOT EXISTS active_chunks_by_rev_path ON active_chunks(rev, path);
