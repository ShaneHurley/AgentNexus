"""Build legacy catalog fixtures for migration tests."""
from contextlib import closing
from importlib.resources import files
import sqlite3


def project_into_legacy_schema(db, version):
    """Project shared fixture records onto the original DDL, without later schema objects."""
    with closing(sqlite3.connect(":memory:")) as legacy:
        for number in range(1, version + 1):
            ddl = files("librarian").joinpath(f"migrations/{number:03}.sql").read_text()
            legacy.executescript(ddl)
            if number == 5:
                legacy.execute("ALTER TABLE outcomes ADD COLUMN report TEXT")
        legacy.execute(f"PRAGMA user_version={version}")
        tables = legacy.execute(
            "SELECT name, type FROM pragma_table_list WHERE schema='main' AND type IN ('table','virtual')"
        ).fetchall()
        for name, kind in tables:
            if name.startswith("sqlite_"):
                continue
            fields = [f'"{row[1]}"' for row in legacy.execute(f'PRAGMA table_info("{name}")')]
            if kind == "virtual":
                fields.insert(0, "rowid")
            columns = ",".join(fields)
            placeholders = ",".join("?" for _ in fields)
            legacy.executemany(
                f'INSERT INTO "{name}" ({columns}) VALUES ({placeholders})',
                db.execute(f'SELECT {columns} FROM "{'visible_members' if name == 'members' and version == 1 else name}"'),
            )
        legacy.commit()
        assert not legacy.execute("PRAGMA foreign_key_check").fetchall()
        assert legacy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        legacy.backup(db)

TO_SCHEMA_5 = """
DROP TABLE resolution_events; DROP TABLE executions; DROP TABLE obligations;
DROP TABLE task_events; DROP TABLE tasks; DROP TABLE reactivations; DROP TABLE migrations;
DROP INDEX members_by_path;
DROP VIEW visible_members;
ALTER TABLE members DROP COLUMN ctime_ns;
CREATE VIEW visible_members AS
 SELECT f.g,m.path,m.doc,m.rev,m.device,m.inode,m.mtime_ns,m.status,m.reason,m.parser
 FROM generation_files f JOIN members m ON m.g=f.file_g;
DROP INDEX edge_live; DROP INDEX edge_subject; DROP INDEX edge_target;
CREATE TABLE edges_old(
 id TEXT PRIMARY KEY, subject TEXT NOT NULL REFERENCES revisions(rev),
 target TEXT NOT NULL REFERENCES revisions(rev), relation TEXT NOT NULL, basis TEXT NOT NULL,
 reviewed INTEGER NOT NULL, valid_from INTEGER REFERENCES generations(g), UNIQUE(subject,target,relation)
);
INSERT INTO edges_old SELECT id,subject,target,relation,basis,reviewed,valid_from FROM edges;
DROP TABLE edges;
ALTER TABLE edges_old RENAME TO edges;
CREATE INDEX edge_subject ON edges(subject);
CREATE INDEX edge_target ON edges(target);
PRAGMA user_version=5;
"""
