#!/usr/bin/env python3
"""Independent reproduction of R4-01..R4-15. PASS = the required behaviour is present.

The R4 claims are taken from the builder's test names; the fixtures and assertions here are new.
Usage: .venv/bin/python -IB r4_repro.py /path/to/nexus-librarian
"""
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
from common import Box, file_paths, load, run_cases

load()
Error = common.Error
from librarian.api import Librarian
from librarian.records import handoff
from librarian.backup import restore


def rev(app, term):
    return app.search(term)["hits"][0]["revision_id"]


def hit(app, term):
    return app.search(term)["hits"][0]


def superseded_dispute(box):
    for name, term in (("old", "ravenold"), ("new", "ravennew"), ("other", "ravenother"), ("cur", "ravencur")):
        box.put(f"p/{name}.md", f"{term} note")
    app = box.open()
    old, new, other, cur = (rev(app, t) for t in ("ravenold", "ravennew", "ravenother", "ravencur"))
    app.relate(new, old, "supersedes", "x")
    app.relate(old, other, "contradicts", "x")
    app.relate(cur, old, "references", "x")
    packet = app.context("ravencur", "research", 8192, project="p")
    ok = "p/old.md" not in file_paths(packet) and "conflicting_claims" not in packet["gaps"]
    return ok, {"paths": file_paths(packet), "gaps": packet["gaps"]}


def transitive(box):
    for n in "abc":
        box.put(f"p/{n}.md", f"heron{n} text")
    app = box.open()
    a, b, c = (rev(app, f"heron{n}") for n in "abc")
    app.relate(b, a, "supersedes", "x")
    app.relate(c, b, "supersedes", "x")
    (box.root / "p/b.md").unlink()
    app.scan(True)
    authority = hit(app, "herona")["authority"]
    return authority == "superseded", {"a_after_middle_deleted": authority}


def symlink_ref(box):
    box.put("p/a.md", "finch")
    box.put("p/ref.md", "kestrel")
    box.put("../outside.md", "secretword")
    app = box.open()
    handoff(app.ws, {"project": "p", "goal": "finch", "next": "go", "refs": ["p/ref.md"]}, "h")
    (box.root / "p/ref.md").unlink()
    (box.root / "p/ref.md").symlink_to(box.base / "outside.md")
    try:
        packet = app.context("finch p", "continuation", 8192)
    except Error as error:
        return error.code == "DENIED", {"code": error.code}
    return "secretword" not in json.dumps(packet), {"gaps": packet["gaps"]}


def ancestor_lineage(box):
    for n, t in (("a", "plover"), ("ref", "curlew"), ("other", "dunlin")):
        box.put(f"p/{n}.md", t)
    app = box.open()
    handoff(app.ws, {"project": "p", "goal": "plover", "next": "go", "refs": ["p/ref.md"]}, "h")
    parent = app.context("plover p", "continuation", 8192)
    box.put("p/ref.md", "changed")
    child = app.expand(parent["packet_id"], "dunlin", 8192)
    flagged = "handoff_references_changed" in child["gaps"]
    box.put("p/a.md", "mutated")
    try:
        app.expand(parent["packet_id"], "dunlin", 8192)
        stale = False
    except Error as error:
        stale = error.code == "STALE"
    return flagged and stale, {"flagged": flagged, "stale": stale}


def longest_span(box):
    box.put("app/a.md", "avocet")
    box.put("app-web/b.md", "avocet")
    app = box.open()
    packet = app.context("resume app-web avocet", "reuse", 8192)
    paths = file_paths(packet)
    app.project_alias("webby", "app-web")
    codes = []
    for call in (lambda: handoff(app.ws, {"project": "webby", "goal": "g", "next": "n", "refs": []}, "h"),
                 lambda: app.register("app/a.md", {"project": "webby", "refs": []}, "k")):
        try:
            call()
            codes.append(None)
        except Error as error:
            codes.append(error.code)
    return paths == ["app-web/b.md"] and codes == ["CONFLICT", "CONFLICT"], {"paths": paths, "codes": codes}


def twenty_refs(box):
    box.put("p/a.md", "godwit")
    refs = [f"p/r{i:02d}.md" for i in range(20)]
    for path in refs:
        box.put(path, path)
    app = box.open()
    handoff(app.ws, {"project": "p", "goal": "godwit", "next": "go", "refs": refs}, "h")
    for path in refs:
        box.put(path, "changed")
    packet = app.context("godwit p", "continuation", 1024)
    fresh = packet.get("handoff_freshness") or {}
    ok = ("handoff_references_changed" in packet["gaps"] and fresh.get("status") == "changed"
          and fresh.get("changed_count", len(fresh.get("paths", []))) == 20)
    return ok, {"gaps": packet["gaps"], "freshness": fresh}


def upgrade_restore(box):
    """Back up with the real 0.2.0 code, restore with the candidate under test."""
    old_kit = os.environ.get("R5_KIT_020")
    if not old_kit:
        raise RuntimeError("R5_KIT_020 (an extracted 0.2.0 kit) is required")
    box.put("p/a.md", "whimbrel")
    box.run_kit(old_kit, """
from librarian.api import Librarian
from librarian.store import init
from librarian.config import policy_for
init(ROOT, 'demo', policy_for()); a = Librarian('demo'); a.scan(True)
a.context('whimbrel', 'current_state', 8192); a.backup(BASE / 'backup')
""")
    schema = json.loads((box.base / "backup/manifest.json").read_text())["schema"]
    os.environ["LIBRARIAN_HOME"] = str(box.base / "restored")
    restore(box.base / "backup", "demo", box.root)
    found = [h["path"] for h in Librarian("demo").search("whimbrel")["hits"]]
    return schema == 2 and found == ["p/a.md"], {"backup_schema": schema, "found": found}


def generation_scoped_map(box):
    box.put("alpha/a.md", "sanderling")
    app = box.open()
    first = app.status()["generation"]
    box.put("shared/note.md", "knot")
    receipt = app.register("shared/note.md", {"project": "beta", "refs": ["alpha/a.md"]}, "k")
    app.run_job(receipt["job_id"])
    try:
        app.search("knot", project="beta", generation=first)
        leaked = True
    except Error as error:
        leaked = error.code != "INVALID"
    index = Path(app.map()["index"])
    pages = [p.read_text() for p in index.parent.rglob("*.md")]
    listed = any(page.startswith("# ") and "beta" in page.split("\n", 1)[0] and "shared/note" in page
                 for page in pages)
    return not leaked and listed, {"leaked_to_old_generation": leaked, "beta_page_lists_note": listed}


def parity_failing_test(box):
    box.put("tests/test_x.py", "turnstone")
    app = box.open()
    h = hit(app, "turnstone")
    app.observe(h["document_id"], h["revision_id"], "pytest", "fixture", "FAIL")
    api = app.context("turnstone", "current_state", 8192)

    async def mcp():
        from librarian.adapter import ContextRequest, connect
        async with connect("demo") as client:
            return await client.context(ContextRequest(task="turnstone", recipe="current_state", budget=8192))

    remote = asyncio.run(mcp())
    cli = box.cli("context", "--task", "turnstone", "--recipe", "current_state", "--budget", "8192",
                  "--workspace", "demo").stdout
    got = {"api": "failing_test_result" in api["gaps"], "mcp": "failing_test_result" in remote["gaps"],
           "cli": "failing_test_result" in cli, "coverage": api["coverage"].get("tests")}
    return got["api"] and got["mcp"] and got["cli"] and got["coverage"] != "satisfied", got


def inplace_edit(box):
    box.put("p/v1.md", "sandpiper one")
    box.put("p/v2.md", "sandpiper two")
    app = box.open()
    app.relate(hit(app, "two")["revision_id"], hit(app, "one")["revision_id"], "supersedes", "x")
    box.put("p/v2.md", "sandpiper two edited")
    app.scan(True)
    roles = {h["path"]: h["authority"] for h in app.search("sandpiper")["hits"]}
    return roles.get("p/v1.md") == "superseded", roles


def invalid_utf8(box):
    box.put("tests/test_u.py", "phalarope")
    box.put("docs/inbox/item.md", "inbox")
    (box.root / "bad.txt").write_bytes(b"\xff\xfe\x00bad")
    app = box.open()
    h = hit(app, "phalarope")
    seen = app.observe(h["document_id"], h["revision_id"], "pytest", "fixture", "PASS")
    plan = app.organize("docs/inbox")
    (box.root / "bad.txt").write_bytes(b"\xff\xfe\x00worse")
    packet = app.context("phalarope", "current_state", 8192)
    got = {"verification": seen["verification"], "plan": "plan_id" in plan, "gaps": packet["gaps"]}
    return seen["verification"] == "verified" and "plan_id" in plan and "stale_test_result" in packet["gaps"], got


def root_lockfile(box):
    box.put("alpha/tests/test_a.py", "oystercatcher")
    box.put("requirements.lock", "pkg==1")
    app = box.open()
    h = app.search("oystercatcher", project="alpha")["hits"][0]
    app.observe(h["document_id"], h["revision_id"], "pytest", "fixture", "PASS")
    box.put("requirements.lock", "pkg==2")
    packet = app.context("oystercatcher", "current_state", 8192, project="alpha")
    return "stale_test_result" in packet["gaps"], {"gaps": packet["gaps"]}


def unalias_recovery(box):
    box.put("alpha/a.md", "lapwing")
    box.put("docs/b.md", "snipe")
    app = box.open()
    app.project_alias("beta", "alpha")
    try:
        app.project_root("docs", "beta")
        conflict = False
    except Error as error:
        conflict = error.code == "CONFLICT"
    done = box.cli("project-alias", "beta", "--remove", "--workspace", "demo", "--json")
    if done.returncode:
        return False, {"conflict": conflict, "cli_exit": done.returncode}
    project = app.project_root("docs", "beta")["project"]
    return conflict and project == "beta", {"conflict": conflict, "project": project}


def views_v3(box):
    box.put("alpha/src/app.py", "redshank")
    app = box.open()
    index = Path(app.map()["index"])
    manifest = json.loads((index.parent / "manifest.json").read_text())
    got = {"directory": index.parent.name, "renderer": manifest["renderer"]}
    return index.parent.name.startswith("v3-") and manifest["renderer"] == 3, got


def nested_role_and_related(box):
    box.put("alpha/notes/memo.md", "greenshank")
    box.put("alpha/a.md", "claimfirst")
    box.put("alpha/b.md", "claimsecond")
    app = box.open()
    role = app.search("greenshank", project="alpha")["hits"][0]["authority"]
    a, b = hit(app, "claimfirst"), hit(app, "claimsecond")
    app.relate(a["revision_id"], b["revision_id"], "contradicts", "x")
    related = app.related(b["document_id"], edge_types=["contradicts"])["related"]
    ok = role == "unknown" and any(r["document_id"] == a["document_id"] and "authority" in r for r in related)
    return ok, {"role": role, "related": [r["path"] for r in related]}


CASES = [
    ("R4-01", "superseded disputes and linked hits", superseded_dispute),
    ("R4-02", "transitive supersession survives middle deletion", transitive),
    ("R4-03", "symlinked handoff ref leaks nothing", symlink_ref),
    ("R4-04", "ancestor handoff and file lineage in expand", ancestor_lineage),
    ("R4-05", "longest project span and alias collisions", longest_span),
    ("R4-06", "20 changed refs at budget 1024", twenty_refs),
    ("R4-07", "0.2.0 backup restores into candidate", upgrade_restore),
    ("R4-08", "generation-scoped artifacts and map pages", generation_scoped_map),
    ("R4-09", "API, MCP and CLI parity on failing test", parity_failing_test),
    ("R4-10", "in-place edit of v2 does not revive v1", inplace_edit),
    ("R4-11", "invalid UTF-8 does not break observe or organize", invalid_utf8),
    ("R4-12", "root lockfile in project-scoped digest", root_lockfile),
    ("R4-13", "alias conflict and unalias recovery", unalias_recovery),
    ("R4-14", "views v3 directory and renderer", views_v3),
    ("R4-15", "nested unknown role, bidirectional contradicts", nested_role_and_related),
]

if __name__ == "__main__":
    run_cases(CASES)
