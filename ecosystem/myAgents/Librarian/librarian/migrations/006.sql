-- Schema 6: task state, test obligations, explicit lineage decisions and upgrade records.
CREATE TABLE tasks (
  project TEXT NOT NULL, task_id TEXT NOT NULL, goal TEXT NOT NULL,
  head TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(project, task_id)
);
CREATE TABLE task_events (
  sequence INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, project TEXT NOT NULL,
  task_id TEXT NOT NULL, prior TEXT, kind TEXT NOT NULL, status TEXT NOT NULL,
  handoff TEXT NOT NULL REFERENCES handoffs(id), actor TEXT NOT NULL, reason TEXT, review TEXT,
  g INTEGER NOT NULL REFERENCES generations(g), created TEXT NOT NULL
);
CREATE UNIQUE INDEX task_one_successor ON task_events(project, task_id, prior)
  WHERE kind!='note' AND prior IS NOT NULL;
CREATE UNIQUE INDEX task_one_start ON task_events(project, task_id) WHERE kind='create';
CREATE INDEX task_events_by_task ON task_events(project, task_id, sequence);
CREATE TABLE executions (
  project TEXT NOT NULL, execution_id TEXT NOT NULL, suite TEXT NOT NULL, environment TEXT NOT NULL,
  selection TEXT, report_digest TEXT NOT NULL, input_digest TEXT, log_sha256 TEXT,
  started REAL, ended REAL, ingested REAL NOT NULL, result TEXT NOT NULL,
  outcome TEXT NOT NULL REFERENCES outcomes(id), g INTEGER NOT NULL REFERENCES generations(g),
  PRIMARY KEY(project, execution_id)
);
CREATE INDEX executions_by_report ON executions(project, report_digest);
CREATE TABLE obligations (
  id TEXT PRIMARY KEY, project TEXT NOT NULL, suite TEXT NOT NULL, environment TEXT NOT NULL,
  selection TEXT, failed_count INTEGER, failed_ended REAL, state TEXT NOT NULL,
  outcome TEXT NOT NULL REFERENCES outcomes(id), g INTEGER NOT NULL REFERENCES generations(g),
  opened TEXT NOT NULL
);
CREATE UNIQUE INDEX obligation_one_unresolved ON obligations(project, suite, environment)
  WHERE state IN ('open','resolution_claimed','waived');
CREATE TABLE resolution_events (
  id TEXT PRIMARY KEY, obligation TEXT NOT NULL REFERENCES obligations(id), kind TEXT NOT NULL,
  execution TEXT, reason TEXT NOT NULL, actor TEXT NOT NULL, expected_state TEXT,
  g INTEGER NOT NULL REFERENCES generations(g), created TEXT NOT NULL
);
CREATE TRIGGER executions_fixed BEFORE UPDATE ON executions
  BEGIN SELECT RAISE(ABORT, 'executions are append only'); END;
CREATE TRIGGER executions_kept BEFORE DELETE ON executions
  BEGIN SELECT RAISE(ABORT, 'executions are append only'); END;
CREATE TRIGGER resolutions_fixed BEFORE UPDATE ON resolution_events
  BEGIN SELECT RAISE(ABORT, 'resolution events are append only'); END;
CREATE TRIGGER resolutions_kept BEFORE DELETE ON resolution_events
  BEGIN SELECT RAISE(ABORT, 'resolution events are append only'); END;

ALTER TABLE edges RENAME TO edges_v5;
CREATE TABLE edges(
  id TEXT PRIMARY KEY, subject TEXT NOT NULL REFERENCES revisions(rev),
  target TEXT NOT NULL REFERENCES revisions(rev), relation TEXT NOT NULL, basis TEXT NOT NULL,
  reviewed INTEGER NOT NULL, valid_from INTEGER REFERENCES generations(g),
  revoked_g INTEGER REFERENCES generations(g), revoked_by TEXT, revoke_reason TEXT
);
INSERT INTO edges(id,subject,target,relation,basis,reviewed,valid_from)
  SELECT id,subject,target,relation,basis,reviewed,valid_from FROM edges_v5;
DROP TABLE edges_v5;
CREATE UNIQUE INDEX edge_live ON edges(subject,target,relation) WHERE revoked_g IS NULL;
CREATE INDEX edge_subject ON edges(subject);
CREATE INDEX edge_target ON edges(target);

CREATE TABLE reactivations (
  id TEXT PRIMARY KEY, doc TEXT NOT NULL REFERENCES documents(doc),
  rev TEXT NOT NULL REFERENCES revisions(rev), g INTEGER NOT NULL REFERENCES generations(g),
  actor TEXT NOT NULL, reason TEXT NOT NULL, created TEXT NOT NULL
);
CREATE INDEX reactivations_by_rev ON reactivations(rev);

ALTER TABLE members ADD COLUMN ctime_ns INTEGER;
DROP VIEW visible_members;
CREATE VIEW visible_members AS
  SELECT f.g,m.path,m.doc,m.rev,m.device,m.inode,m.mtime_ns,m.status,m.reason,m.parser,m.ctime_ns
  FROM generation_files f JOIN members m ON m.g=f.file_g;
CREATE INDEX members_by_path ON members(path);

CREATE TABLE migrations (
  id TEXT PRIMARY KEY, from_version INTEGER NOT NULL, to_version INTEGER NOT NULL,
  backup TEXT NOT NULL, catalog_digest TEXT NOT NULL, source_g INTEGER NOT NULL,
  report TEXT NOT NULL, created TEXT NOT NULL
);
