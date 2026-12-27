CREATE TABLE generation_files (
  g INTEGER PRIMARY KEY REFERENCES generations(g),
  file_g INTEGER NOT NULL REFERENCES generations(g)
);
CREATE INDEX generation_files_by_file ON generation_files(file_g);
CREATE VIEW visible_members AS
 SELECT f.g,m.path,m.doc,m.rev,m.device,m.inode,m.mtime_ns,m.status,m.reason,m.parser
 FROM generation_files f JOIN members m ON m.g=f.file_g;
CREATE TABLE packet_scope (
 id TEXT PRIMARY KEY REFERENCES packets(id), body TEXT NOT NULL, digest TEXT NOT NULL
);
ALTER TABLE outcomes ADD COLUMN input_digest TEXT;
ALTER TABLE outcomes ADD COLUMN input_scope TEXT;
CREATE TABLE project_aliases (
 alias TEXT PRIMARY KEY, project TEXT NOT NULL, g INTEGER NOT NULL REFERENCES generations(g)
);

CREATE TABLE manifest_projects (
 file_g INTEGER NOT NULL REFERENCES generations(g), name TEXT NOT NULL,
 PRIMARY KEY(file_g,name)
);
CREATE TABLE project_roots (
 path TEXT PRIMARY KEY, project TEXT NOT NULL, g INTEGER NOT NULL REFERENCES generations(g)
);
