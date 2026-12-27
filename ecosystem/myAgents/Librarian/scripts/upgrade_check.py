"""Prove upgrade and restore from catalogs written by earlier releases, in temporary homes."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

KIT = Path(__file__).resolve().parents[1]

# Runs inside the OLD kit: build a catalog with a supersession, a handoff and, where supported, an alias.
BUILD = """
import json, sys
from pathlib import Path
kit, root, out = sys.argv[1:4]
sys.path.insert(0, kit)
from librarian.api import Librarian
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import init
init(Path(root), "demo", policy_for(retain_mib=1))
app = Librarian("demo")
app.scan(True)
old = app.search("oldplan")["hits"][0]["revision_id"]
new = app.search("newplan")["hits"][0]["revision_id"]
app.relate(new, old, "supersedes", "v2")
handoff(app.ws, {"project": "alpha", "goal": "upgrade", "next": "check", "refs": ["alpha/plan_v2.md"]}, "h")
alias = hasattr(app, "project_alias")
if alias:
    app.project_alias("web", "alpha")
app.backup(out)
print(json.dumps({"alias": alias}))
"""

# Runs inside THIS kit: read the upgraded or restored catalog.
CHECK = """
import json, sys
kit, alias = sys.argv[1], sys.argv[2] == "yes"
sys.path.insert(0, kit)
from librarian.api import Librarian
app = Librarian("demo")
roles = {h["path"]: h["authority"] for h in app.search("plan")["hits"]}
with app.ws.database() as db:
    result = {"schema": db.execute("PRAGMA user_version").fetchone()[0],
              "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
              "foreign_key_errors": len(db.execute("PRAGMA foreign_key_check").fetchall())}
result["roles"] = roles
if alias:
    result["alias_hits"] = sorted(h["path"] for h in app.search("plan", project="web")["hits"])
packet = app.context("upgrade alpha", "continuation", 8192)
result["handoff_status"] = packet.get("handoff_freshness", {}).get("status")
app.map()
print(json.dumps(result))
"""

RESTORE = """
import sys
sys.path.insert(0, sys.argv[1])
from librarian.backup import restore
restore(sys.argv[2], "demo", sys.argv[3])
"""


def run(code, home, *args):
    env = dict(os.environ, LIBRARIAN_HOME=str(home))
    done = subprocess.run([sys.executable, "-IB", "-c", code, *map(str, args)],
                          env=env, capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise RuntimeError(done.stderr[-1500:])
    return done.stdout


def check(result, alias, expected_schema=None):
    if expected_schema is None:
        sys.path.insert(0, str(KIT))
        from librarian.store import SCHEMA as expected_schema
    if not (result["schema"] == expected_schema and result["integrity"] == "ok" and result["foreign_key_errors"] == 0):
        raise ValueError(result)
    if not (result["roles"]["alpha/plan_v1.md"] == "superseded"):
        raise ValueError(result)
    if not (result["roles"]["alpha/plan_v2.md"] != "superseded"):
        raise ValueError(result)
    if not (result["handoff_status"] == "verified"):
        raise ValueError(result)
    if alias:
        if not (result["alias_hits"] == ["alpha/plan_v1.md", "alpha/plan_v2.md"]):
            raise ValueError(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kits", nargs="+", help="VERSION=EXTRACTED_KIT_DIRECTORY")
    parser.add_argument("--output", type=Path, default=KIT / "reports/upgrade.json")
    args = parser.parse_args()
    report = {}
    for item in args.kits:
        version, kit = item.split("=", 1)
        with TemporaryDirectory(prefix="nexus-upgrade-") as temp:
            base = Path(temp).resolve()
            root = base / "root"
            (root / "alpha").mkdir(parents=True)
            (root / "alpha/plan_v1.md").write_text("oldplan plan\n")
            (root / "alpha/plan_v2.md").write_text("newplan plan\n")
            alias = json.loads(run(BUILD, base / "old-home", Path(kit).resolve(), root, base / "backup"))["alias"]
            flag = "yes" if alias else "no"
            run(RESTORE, base / "restored-home", KIT, base / "backup", root)
            restored = json.loads(run(CHECK, base / "restored-home", KIT, flag))
            upgraded = json.loads(run(CHECK, base / "old-home", KIT, flag))
            for result in (restored, upgraded):
                check(result, alias)
            report[version] = {"alias_checked": alias, "restore": restored, "in_place": upgraded}
            print(version, "restore and in-place upgrade passed")
    args.output.write_text(json.dumps({"passed": True, "from": report}, indent=2) + "\n")


if __name__ == "__main__":
    main()
