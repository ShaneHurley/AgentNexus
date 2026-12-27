"""Prove the 0.2.3 to 0.2.4 upgrade, its failure modes and the rollback, using the real 0.2.3 release.

Usage: python -IB repair_checks/round8/gates/migration_proof.py --old-zip Nexus_Librarian_Portable_0.2.3.zip
Everything runs in temporary homes on disposable files. Builder-written and not yet approved by a reviewer.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from zipfile import ZipFile

NEW = Path(__file__).resolve().parents[3]
OLD_ZIP_SHA = "ffe0a9fce744ba79b85e6295a049a806bcb7ba48817f069d29f273f9f2dcc583"

HEAD = """
import json, os, sys, time
sys.path.insert(0, sys.argv[1])
from librarian.api import Librarian
"""

# Old release: a catalog with a review revived over a supersession, a done task with a later note,
# a passing and a failing run report, an open task, and a verified backup taken before the upgrade.
BUILD = HEAD + """
from datetime import datetime, timedelta, timezone
from pathlib import Path
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import init
root, out = sys.argv[2], sys.argv[3]
init(Path(root), "demo", policy_for(retain_mib=1))
app = Librarian("demo")
app.scan(True)
hit = lambda word: app.search(word)["hits"][0]
old, new, test = hit("oldplan"), hit("newplan"), hit("parsercheck")
app.relate(new["revision_id"], old["revision_id"], "supersedes", "v2")
app.review(old["document_id"], old["revision_id"], "approved", "approved by mistake after replacement")
handoff(app.ws, {"project": "alpha", "goal": "ship parser", "next": "release", "status": "done",
                 "task_id": "ship", "refs": ["alpha/plan_v2.md"]}, "h1")
handoff(app.ws, {"project": "alpha", "goal": "ship parser", "next": "note only", "task_id": "ship",
                 "refs": ["alpha/plan_v2.md"]}, "h2")
handoff(app.ws, {"project": "alpha", "goal": "upgrade parser", "next": "check the parser", "status": "open",
                 "task_id": "up", "refs": ["alpha/plan_v2.md", "alpha/test_parser.py"]}, "h3")
now = datetime.now(timezone.utc)
for outcome, code, passed, failed, minutes in (("passed", 0, 1, 0, 20), ("failed", 1, 0, 1, 10)):
    report = {"outcome": outcome, "exit_code": code, "runner": "pytest", "collected": 1, "executed": 1,
              "passed": passed, "failed": failed, "errors": 0, "skipped": 0,
              "started": (now - timedelta(minutes=minutes)).isoformat(),
              "ended": (now - timedelta(minutes=minutes - 1)).isoformat()}
    app.observe(test["document_id"], test["revision_id"], "pytest", "local", outcome, ["alpha/plan_v2.md"],
                report=report)
app.backup(out)
"""

# Old release: everything a person would expect to get back.
SNAPSHOT = HEAD + """
from librarian.store import registry
app = Librarian("demo")
ws = app.ws
with registry(ws.home) as db:
    roots = [dict(row) for row in db.execute("SELECT * FROM roots")]
tables = ("generations", "workspace", "documents", "revisions", "members", "assertions", "edges", "handoffs",
          "outcomes", "dependency_files", "project_roots", "requests")
with ws.database() as db:
    dump = {name: sorted(json.dumps(dict(row), sort_keys=True, default=repr)
                         for row in db.execute(f"SELECT * FROM {name}")) for name in tables}
    schema = db.execute("PRAGMA user_version").fetchone()[0]
    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
import hashlib
packet = app.context("upgrade parser", "continuation", 8192)
print(json.dumps({
    "schema": schema, "integrity": integrity, "registry": roots,
    "policy": (ws.directory / "policy.json").read_text(),
    "retained": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted((ws.directory / "blobs").iterdir())},
    "tables": dump,
    "authority": {item["path"]: item["authority"] for item in app.search("plan")["hits"]},
    "handoff_status": packet.get("handoff_freshness", {}).get("status"),
}, sort_keys=True))
"""

RESTORE = """
import sys
sys.path.insert(0, sys.argv[1])
from librarian.backup import restore
restore(sys.argv[2], "demo", sys.argv[3])
"""

INSPECT = HEAD + """
app = Librarian("demo")
report = app.migration_report()
with app.ws.database() as db:
    print(json.dumps({
        "schema": db.execute("PRAGMA user_version").fetchone()[0],
        "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
        "foreign_key_errors": len(db.execute("PRAGMA foreign_key_check").fetchall()),
        "migrations": [dict(r) for r in db.execute("SELECT id, from_version, backup FROM migrations")]
        if "from_version" in {r[1] for r in db.execute("PRAGMA table_info(migrations)")}
        else [list(r)[:4] for r in db.execute("SELECT * FROM migrations")],
        "handoffs": db.execute("SELECT count(*) FROM handoffs").fetchone()[0],
        "outcomes": db.execute("SELECT count(*) FROM outcomes").fetchone()[0],
        "report": report["migration"],
        "backup_files": sorted(os.listdir(report["backup"])) if report["migration"] else [],
        "ship": app.task_show("alpha", "ship")["status"],
        "up": app.task_show("alpha", "up")["status"],
        "authority": {item["path"]: item["authority"] for item in app.search("oldplan")["hits"]},
        "open_obligations": sum(o["state"] == "open" for o in app.obligations()["obligations"]),
    }))
"""

AFTER = HEAD + """
export = sys.argv[2]
app = Librarian("demo")
from librarian.records import handoff
head = app.task_show("alpha", "up")["head_event"]
handoff(app.ws, {"project": "alpha", "goal": "upgrade parser", "next": "AFTER-UPGRADE step", "task_id": "up",
                 "event": "update", "expected_event": head, "refs": ["alpha/plan_v2.md"]}, "after")
print(json.dumps(app.export_since_upgrade(export)))
"""

OPEN = HEAD + """
Librarian("demo").status()
"""

CRASH_BEFORE_COMMIT = HEAD + """
import librarian.upgrade as upgrade
real = upgrade.convert
def crash(db, attempt):
    real(db, attempt)
    os._exit(77)
upgrade.convert = crash
Librarian("demo")
"""

CRASH_AFTER_COMMIT = HEAD + """
import librarian.store as store
real = store.migrate
def crash(db, path):
    real(db, path)
    os._exit(78)
store.migrate = crash
Librarian("demo")
"""

FULL_DISK = HEAD + """
import librarian.store as store
real = store.connect
def capped(path):
    db = real(path)
    if str(path).endswith("workspaces/demo/catalog.sqlite"):
        db.execute("PRAGMA max_page_count=%d" % db.execute("PRAGMA page_count").fetchone()[0])
    return db
store.connect = capped
Librarian("demo")
"""

FULL_DISK_DURING_BACKUP = HEAD + """
import errno
import librarian.upgrade as upgrade
def full(path, data):
    raise OSError(errno.ENOSPC, "No space left on device")
upgrade._write = full
Librarian("demo")
"""

SLOW = HEAD + """
from pathlib import Path
import librarian.upgrade as upgrade
real = upgrade.convert
def slow(db, attempt):
    Path(sys.argv[2]).write_text("converting")
    time.sleep(1.5)
    real(db, attempt)
upgrade.convert = slow
Librarian("demo").status()
"""


def start(code, kit, home, *args):
    env = dict(os.environ, LIBRARIAN_HOME=str(home))
    return subprocess.Popen([sys.executable, "-IB", "-c", code, str(kit), *map(str, args)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def run(code, kit, home, *args, expect=0):
    process = start(code, kit, home, *args)
    out, err = process.communicate(timeout=120)
    if expect is None:
        return process.returncode, out, err
    if process.returncode != expect:
        raise AssertionError(f"exit {process.returncode}, expected {expect}: {err[-2000:]}")
    return out


def clone(base, label):
    target = base / label
    shutil.copytree(base / "old-home", target)
    return target


def backups(home):
    folder = home / "workspaces/demo/upgrade-backups"
    return sorted(item.name for item in folder.iterdir()) if folder.is_dir() else []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-zip", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=NEW / "reports/migration_proof.json")
    args = parser.parse_args()
    sha = hashlib.sha256(args.old_zip.read_bytes()).hexdigest()
    assert sha == OLD_ZIP_SHA, f"not the released 0.2.3 archive: {sha}"
    results = {}

    with TemporaryDirectory(prefix="nexus-migration-") as temp:
        base = Path(temp).resolve()
        with ZipFile(args.old_zip) as archive:
            archive.extractall(base / "kit")
        old = base / "kit/nexus-librarian"
        root = base / "root"
        (root / "alpha").mkdir(parents=True)
        (root / "alpha/plan_v1.md").write_text("oldplan plan\n")
        (root / "alpha/plan_v2.md").write_text("newplan plan\n")
        (root / "alpha/test_parser.py").write_text("# parsercheck\ndef test_parser():\n    assert True\n")
        run(BUILD, old, base / "old-home", root, base / "rollback-source")
        before = json.loads(run(SNAPSHOT, old, base / "old-home"))
        assert before["schema"] == 5 and before["retained"] and before["handoff_status"] == "verified", before

        def untouched(home, label, completes=True):
            """Old release still opens it with nothing changed, then the upgrade succeeds."""
            assert json.loads(run(SNAPSHOT, old, home)) == before, label
            if completes:
                state = json.loads(run(INSPECT, NEW, home))
                assert state["schema"] == 6 and state["integrity"] == "ok" and not state["foreign_key_errors"], state
                assert len(state["migrations"]) == 1, state

        # Interruption before commit.
        home = clone(base, "crash-before")
        run(CRASH_BEFORE_COMMIT, NEW, home, expect=77)
        stale = backups(home)
        untouched(home, "crash before commit")
        assert len(backups(home)) == len(stale) + 1 == 2, "each attempt must make its own backup"
        results["interrupted_before_commit"] = "catalog unchanged for 0.2.3; retry made a new backup and completed"

        # Interruption after commit, before the registry was updated.
        home = clone(base, "crash-after")
        run(CRASH_AFTER_COMMIT, NEW, home, expect=78)
        state = json.loads(run(INSPECT, NEW, home))
        assert state["schema"] == 6 and len(state["migrations"]) == 1 and len(backups(home)) == 1, state
        code, _, err = run(OPEN, old, home, expect=None)
        assert code and "newer" in err, err[-500:]
        results["interrupted_after_commit"] = "0.2.4 reopens it once; 0.2.3 refuses the newer catalog"

        # Full disk while changing the catalog, full disk while backing up, and an unwritable backup folder.
        for label, fault in (("full_disk_during_upgrade", FULL_DISK),
                             ("full_disk_during_backup", FULL_DISK_DURING_BACKUP)):
            home = clone(base, label)
            code, _, err = run(fault, NEW, home, expect=None)
            assert code and ("full" in err or "space" in err), (label, code, err[-800:])
            if label == "full_disk_during_backup":
                assert not backups(home), "a failed backup must not be left looking usable"
            untouched(home, label)
            results[label] = "upgrade refused, 0.2.3 state unchanged, later retry completed"
        home = clone(base, "bad-backup")
        blocker = home / "workspaces/demo/upgrade-backups"
        blocker.write_text("not a folder")
        blocker.chmod(0o600)
        code, _, err = run(OPEN, NEW, home, expect=None)
        assert code, "upgrade must not run without a backup"
        blocker.unlink()
        untouched(home, "failed backup")
        results["failed_backup"] = "nothing changed without a verified backup"

        # Two upgrades at once.
        home = clone(base, "two-at-once")
        marker = base / "converting"
        first = start(SLOW, NEW, home, marker)
        while not marker.exists():
            assert first.poll() is None, first.communicate()[1][-1500:]
            time.sleep(0.02)
        second = start(OPEN, NEW, home)
        for process in (first, second):
            _, err = process.communicate(timeout=60)
            assert process.returncode == 0, err[-1500:]
        state = json.loads(run(INSPECT, NEW, home))
        assert state["schema"] == 6 and len(state["migrations"]) == 1 and len(backups(home)) == 1, state
        results["two_upgrades_at_once"] = "one migration, one backup, both processes succeeded"

        # The real upgrade and what it must say.
        home = base / "old-home"
        upgraded = json.loads(run(INSPECT, NEW, home))
        assert upgraded["schema"] == 6 and upgraded["integrity"] == "ok" and not upgraded["foreign_key_errors"]
        assert upgraded["handoffs"] == 3 and upgraded["outcomes"] == 2, upgraded
        assert upgraded["ship"] == "done", "a note after done must not reopen the task"
        assert upgraded["authority"]["alpha/plan_v1.md"] == "superseded", "a review must not revive a replaced file"
        assert upgraded["open_obligations"] == 1, "the failure stays open; the earlier pass closes nothing"
        assert upgraded["report"]["from_schema"] == 5 and upgraded["report"]["open_obligations"], upgraded
        assert {"catalog.sqlite", "policy.json", "registry.sqlite"} <= set(upgraded["backup_files"]), upgraded
        results["in_place_upgrade"] = {"report_counts": upgraded["report"]["counts"],
                                       "superseded": upgraded["report"]["superseded_or_requires_review"]}

        # Writes after the upgrade are exported before rollback, because restoring discards them.
        export = base / "since-upgrade.json"
        summary = json.loads(run(AFTER, NEW, home, export))
        assert "AFTER-UPGRADE step" in export.read_text(), summary
        results["export_before_rollback"] = summary["records"]

        # Rollback: the released 0.2.3 restores its own pre-upgrade backup into a new home.
        rolled = base / "rolled-back-home"
        run(RESTORE, old, rolled, base / "rollback-source", root)
        after = json.loads(run(SNAPSHOT, old, rolled))
        differences = [key for key in before if before[key] != after[key]]
        if differences == ["tables"]:
            differences = [name for name in before["tables"] if before["tables"][name] != after["tables"][name]]
        assert not differences, {"differs after rollback": differences}
        assert "AFTER-UPGRADE" not in json.dumps(after)
        results["rollback"] = {"restored_by": "0.2.3 release", "schema": after["schema"],
                               "matched": sorted(before), "tables_matched": sorted(before["tables"])}

        # Upgrading again after rollback makes a new backup and reaches the same state.
        again = json.loads(run(INSPECT, NEW, rolled))
        assert again["schema"] == 6 and len(again["migrations"]) == 1, again
        assert again["report"]["migration_id"] != upgraded["report"]["migration_id"]
        for key in ("ship", "up", "authority", "open_obligations"):
            assert again[key] == upgraded[key], key
        results["second_upgrade_after_rollback"] = "new migration id and backup; same tasks, authority, failures"

    args.output.write_text(json.dumps({"passed": True, "old_archive_sha256": sha, "checks": results},
                                      indent=2) + "\n")
    print(json.dumps({"passed": True, "checks": sorted(results)}))


if __name__ == "__main__":
    main()
