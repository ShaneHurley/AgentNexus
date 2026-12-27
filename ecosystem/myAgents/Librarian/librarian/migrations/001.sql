CREATE TABLE generations(
 g INTEGER PRIMARY KEY, parent INTEGER REFERENCES generations(g), created TEXT NOT NULL,
 policy_hash TEXT NOT NULL, counts TEXT NOT NULL, kind TEXT NOT NULL
);
CREATE TABLE workspace(
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 current_g INTEGER NOT NULL REFERENCES generations(g), last_success TEXT, dirty INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE documents(
 doc TEXT PRIMARY KEY, created_g INTEGER NOT NULL REFERENCES generations(g),
 retired_g INTEGER REFERENCES generations(g)
);
CREATE TABLE revisions(
 rev TEXT PRIMARY KEY, doc TEXT NOT NULL REFERENCES documents(doc), ordinal INTEGER NOT NULL,
 sha256 TEXT NOT NULL, size INTEGER NOT NULL, observed TEXT NOT NULL, blob TEXT,
 UNIQUE(doc, ordinal)
);
CREATE TABLE members(
 g INTEGER NOT NULL REFERENCES generations(g), path TEXT NOT NULL, doc TEXT REFERENCES documents(doc),
 rev TEXT REFERENCES revisions(rev), device INTEGER, inode INTEGER, mtime_ns INTEGER,
 status TEXT NOT NULL, reason TEXT, parser TEXT, PRIMARY KEY(g, path), UNIQUE(g, doc)
);
CREATE INDEX membership_revision ON members(g, rev);
CREATE TABLE chunks(
 rowid INTEGER PRIMARY KEY, chunk TEXT UNIQUE NOT NULL, rev TEXT NOT NULL REFERENCES revisions(rev),
 parser TEXT NOT NULL, sequence INTEGER NOT NULL, locator TEXT NOT NULL,
 heading TEXT NOT NULL, body TEXT NOT NULL, sha256 TEXT NOT NULL, UNIQUE(rev, parser, sequence)
);
CREATE VIRTUAL TABLE chunks_fts USING fts5(title, heading, body, path, tokenize='unicode61');
CREATE TABLE assertions(
 id TEXT PRIMARY KEY, rev TEXT NOT NULL REFERENCES revisions(rev), role TEXT NOT NULL,
 locator TEXT, actor TEXT NOT NULL, reason TEXT NOT NULL,
 valid_from INTEGER NOT NULL REFERENCES generations(g), valid_to INTEGER REFERENCES generations(g)
);
CREATE TABLE edges(
 id TEXT PRIMARY KEY, subject TEXT NOT NULL REFERENCES revisions(rev),
 target TEXT NOT NULL REFERENCES revisions(rev), relation TEXT NOT NULL, basis TEXT NOT NULL,
 reviewed INTEGER NOT NULL, valid_from INTEGER REFERENCES generations(g), UNIQUE(subject,target,relation)
);
CREATE INDEX edge_subject ON edges(subject);
CREATE INDEX edge_target ON edges(target);
CREATE TABLE handoffs(
 sequence INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, g INTEGER NOT NULL REFERENCES generations(g),
 payload TEXT NOT NULL, refs TEXT NOT NULL, sha256 TEXT NOT NULL, author TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE packets(
 id TEXT PRIMARY KEY, g INTEGER NOT NULL REFERENCES generations(g), parent TEXT REFERENCES packets(id),
 policy_hash TEXT NOT NULL, task TEXT NOT NULL, data TEXT NOT NULL, sha256 TEXT NOT NULL,
 created TEXT NOT NULL, expiry REAL NOT NULL
);
CREATE TABLE requests(
 kind TEXT NOT NULL, key TEXT NOT NULL, sha256 TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(kind,key)
);
CREATE TABLE jobs(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, key TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL,
 input TEXT NOT NULL, base_g INTEGER NOT NULL REFERENCES generations(g), state TEXT NOT NULL,
 attempt INTEGER NOT NULL DEFAULT 0, owner TEXT, token TEXT, lease REAL, due REAL NOT NULL,
 result TEXT, error TEXT, updated TEXT NOT NULL
);
CREATE INDEX job_lease ON jobs(state, lease, due);
CREATE TABLE plans(id TEXT PRIMARY KEY, body TEXT NOT NULL, sha256 TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE operations(
 plan TEXT NOT NULL REFERENCES plans(id), seq INTEGER NOT NULL, state TEXT NOT NULL,
 observed TEXT, PRIMARY KEY(plan,seq)
);
CREATE TABLE events(id INTEGER PRIMARY KEY, plan TEXT REFERENCES plans(id), created TEXT NOT NULL, code TEXT NOT NULL);
CREATE TABLE artifacts(
 id TEXT PRIMARY KEY, job TEXT NOT NULL UNIQUE REFERENCES jobs(id),
 rev TEXT NOT NULL REFERENCES revisions(rev), path TEXT NOT NULL,
 metadata TEXT NOT NULL, refs TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE outcomes(
 id TEXT PRIMARY KEY, rev TEXT NOT NULL REFERENCES revisions(rev), command TEXT NOT NULL,
 environment TEXT NOT NULL, result TEXT NOT NULL, actor TEXT NOT NULL,
 g INTEGER NOT NULL REFERENCES generations(g), created TEXT NOT NULL
);
