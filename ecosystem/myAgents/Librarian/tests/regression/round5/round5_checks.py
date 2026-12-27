#!/usr/bin/env python3
"""Round 5 independent reviewer gates. PASS = the required behaviour is present.

Usage: .venv/bin/python -IB repair_checks/round5/round5_checks.py /path/to/nexus-librarian [--output r.json]
Each case uses its own disposable source tree and state directory.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
from common import Box, file_paths, load, run_cases

load()
Error = common.Error
from librarian.records import handoff


def hit(app, term):
    return app.search(term)["hits"][0]


def authority_of(app, path, term):
    return {h["path"]: h["authority"] for h in app.search(term)["hits"]}.get(path)


def replaced(box):
    box.put("p/plan_v1.md", "merlin plan old")
    box.put("p/plan_v2.md", "merlin plan new")
    app = box.open()
    app.relate(hit(app, "new")["revision_id"], hit(app, "old")["revision_id"], "supersedes", "v2")
    assert authority_of(app, "p/plan_v1.md", "merlin") == "superseded"
    return app


def refiled_replacement(box):
    app = replaced(box)
    (box.root / "p/archive").mkdir()
    (box.root / "p/plan_v2.md").rename(box.root / "p/archive/plan_v2.md")
    app.scan(True)
    got = authority_of(app, "p/plan_v1.md", "merlin")
    packet = app.context("merlin plan", "current_state", 8192, project="p")
    return got == "superseded", {"old_plan_after_moving_new_plan": got, "packet": file_paths(packet),
                                 "gaps": packet["gaps"]}


def unreadable_replacement(box):
    app = replaced(box)
    (box.root / "p/plan_v2.md").write_bytes(b"merlin plan new \xff saved in another encoding")
    app.scan(True)
    got = authority_of(app, "p/plan_v1.md", "merlin")
    packet = app.context("merlin plan", "current_state", 8192, project="p")
    ok = got == "superseded" or any("supersed" in gap for gap in packet["gaps"])
    return ok, {"old_plan_after_new_plan_fails_to_parse": got, "gaps": packet["gaps"]}


def ref_folder_replaced(box):
    box.put("p/a.md", "osprey")
    box.put("p/sub/ref.md", "harrier")
    app = box.open()
    handoff(app.ws, {"project": "p", "goal": "osprey", "next": "go", "refs": ["p/sub/ref.md"]}, "h")
    (box.root / "p/sub/ref.md").unlink()
    (box.root / "p/sub").rmdir()
    box.put("p/sub", "now a file")
    packet = app.context("osprey p", "continuation", 8192)
    return "handoff_references_changed" in packet["gaps"], {"gaps": packet["gaps"]}


def ref_unreadable(box):
    box.put("p/a.md", "buzzard")
    box.put("p/ref.md", "goshawk")
    app = box.open()
    handoff(app.ws, {"project": "p", "goal": "buzzard", "next": "go", "refs": ["p/ref.md"]}, "h")
    (box.root / "p/ref.md").chmod(0)
    try:
        packet = app.context("buzzard p", "continuation", 8192)
    except Error as error:
        return True, {"clean_error": error.code}
    finally:
        (box.root / "p/ref.md").chmod(0o600)
    return "handoff_references_changed" in packet["gaps"], {"gaps": packet["gaps"]}


def oversized_lockfile(box):
    box.put("tests/test_a.py", "hobby")
    lock = box.root / "requirements.lock"
    with lock.open("wb") as stream:
        stream.write(b"pkg==1")
        stream.truncate(101 * 1024**2)
    app = box.open()
    h = hit(app, "hobby")
    seen = app.observe(h["document_id"], h["revision_id"], "pytest", "fixture", "PASS")
    with lock.open("r+b") as stream:
        stream.write(b"pkg==2")
    packet = app.context("hobby", "current_state", 8192)
    still = any(e["source_type"] == "outcome" and e["quote"] == "PASS" for e in packet["evidence"])
    ok = seen["verification"] != "verified" or (not still and "stale_test_result" in packet["gaps"])
    return ok, {"verification": seen["verification"], "pass_still_shown_after_lockfile_changed": still}


def lone_identifier(box):
    box.put("p/general.md", "kestrelmount architecture design overview")
    box.put("p/error.md", "QuartzFlangeError happens when the pump starts")
    app = box.open()
    packet = app.context("architecture design QuartzFlangeError", "current_state", 8192, project="p")
    return "p/error.md" in file_paths(packet), {"paths": file_paths(packet)}


def alias_history(box):
    box.put("alpha/a.md", "peregrine")
    app = box.open()
    pinned = app.project_alias("web", "alpha")["generation"]
    before = [h["path"] for h in app.search("peregrine", project="web", generation=pinned)["hits"]]
    app.project_unalias("web")
    try:
        after = [h["path"] for h in app.search("peregrine", project="web", generation=pinned)["hits"]]
    except Error as error:
        after = error.code
    return before == after, {"same_generation_before_removal": before, "after_removal": after}


def hyphen_underscore(box):
    box.put("alpha-beta/a.md", "sparrowhawk in alpha beta hyphen")
    box.put("alpha_beta/b.md", "sparrowhawk in alpha beta underscore")
    app = box.open()
    packet = app.context("sparrowhawk in alpha-beta", "reuse", 8192)
    other = [p for p in file_paths(packet) if p.startswith("alpha_beta/")]
    ok = not other or "choose_project" in packet["gaps"]
    return ok, {"asked_for": "alpha-beta", "paths": file_paths(packet), "gaps": packet["gaps"]}


def hyphen_false_choice(box):
    box.put("alpha-beta/a.md", "eagle")
    box.put("alpha_beta/b.md", "eagle")
    box.put("beta/c.md", "eagle")
    app = box.open()
    packet = app.context("eagle alpha-beta", "reuse", 8192, project="alpha-beta")
    return "choose_project" not in packet["gaps"], {"gaps": packet["gaps"], "projects": packet.get("projects")}


def long_goals_small_budget(box):
    box.put("p/a.md", "kite")
    app = box.open()
    for i in range(3):
        handoff(app.ws, {"project": "p", "goal": f"goal {i} " + "long words " * 80, "next": "go", "refs": []}, f"h{i}")
    packet = app.context("p", "continuation", 1024, project="p")
    return "choose_task" in packet["gaps"], {"gaps": packet["gaps"]}


def dotfile_dependency(box):
    box.put("tests/test_a.py", "harrier")
    box.put(".python-version", "3.12.0")
    app = box.open()
    h = hit(app, "harrier")
    seen = app.observe(h["document_id"], h["revision_id"], "pytest", "fixture", "PASS")
    box.put(".python-version", "3.13.0")
    packet = app.context("harrier", "current_state", 8192)
    still = any(e["source_type"] == "outcome" and e["quote"] == "PASS" for e in packet["evidence"])
    return seen["verification"] != "verified" or not still, {"pass_still_shown": still}


def rescan_reads_binaries(box):
    """An unchanged rescan must not reread every byte of unsupported files."""
    box.put("p/a.md", "vulture")
    for i in range(4):
        with (box.root / f"p/video{i}.mp4").open("wb") as stream:
            stream.truncate(64 * 1024**2)
    app = box.open()
    from librarian.access import Source
    original, counted = Source.read, []

    def read(self, path, *args, **kwargs):
        result = original(self, path, *args, **kwargs)
        if path.endswith(".mp4"):
            counted.append(result[0].st_size)
        return result

    Source.read = read
    try:
        app.scan(True)
    finally:
        Source.read = original
    mib = sum(counted) // 1024**2
    return mib == 0, {"mib_reread_on_unchanged_rescan": mib}


def search_growth(box):
    """A one-hit search must not slow down in proportion to the size of the catalog."""
    import statistics
    import time
    box.put("p/seed.md", "seed")
    app = box.open()

    def measure(total, start):
        for i in range(start, total):
            box.put(f"p/f{i}.md", f"common words uniq{i}")
        app.scan(True)
        times = []
        for i in range(15):
            began = time.perf_counter()
            app.search(f"uniq{i * 7}")
            times.append((time.perf_counter() - began) * 1000)
        return statistics.median(times)

    small, large = measure(2000, 0), measure(20000, 2000)
    return large <= small * 4, {"ms_at_2000_files": round(small, 1), "ms_at_20000_files": round(large, 1)}


CASES = [
    ("R5-01", "obsolete plan returns when its replacement is moved", refiled_replacement),
    ("R5-02", "obsolete plan returns when its replacement stops parsing", unreadable_replacement),
    ("R5-03", "handoff ref whose folder became a file crashes context", ref_folder_replaced),
    ("R5-04", "unreadable handoff ref crashes context", ref_unreadable),
    ("R5-05", "oversized lockfile change keeps PASS", oversized_lockfile),
    ("R5-06", "lone identifier match is dropped", lone_identifier),
    ("R5-07", "removing an alias rewrites old generations", alias_history),
    ("R5-08", "alpha-beta request returns alpha_beta files", hyphen_underscore),
    ("R5-09", "explicit alpha-beta still asks to choose a project", hyphen_false_choice),
    ("R5-10", "long saved goals break budget 1024", long_goals_small_budget),
    ("R5-11", "hidden version file change keeps PASS", dotfile_dependency),
    ("R5-12", "unchanged rescan rereads unsupported files", rescan_reads_binaries),
    ("R5-13", "one-hit search slows with catalog size", search_growth),
]

if __name__ == "__main__":
    run_cases(CASES)
