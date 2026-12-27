CREATE TABLE IF NOT EXISTS dependency_files (
  file_g INTEGER NOT NULL REFERENCES generations(g),
  path TEXT NOT NULL,
  sha256 TEXT,
  size INTEGER NOT NULL,
  status TEXT NOT NULL,
  PRIMARY KEY(file_g, path)
);
CREATE VIEW IF NOT EXISTS visible_dependencies AS
  SELECT f.g, d.path, d.sha256, d.size, d.status
  FROM generation_files f JOIN dependency_files d ON d.file_g=f.file_g;
