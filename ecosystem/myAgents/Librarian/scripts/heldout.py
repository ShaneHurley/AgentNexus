"""Score additional fixed cases with known independent evidence scopes."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT))
from librarian.api import Librarian
from librarian.common import digest, packed
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import init

LABELS = KIT / "tests/regression/heldout.json"


def evaluate(base, labels):
    os.environ["LIBRARIAN_HOME"] = str(base / "catalog")
    root = base / "fixture"
    root.mkdir()
    for data in labels:
        project, term = data["project"], data["term"]
        for folder, filename, quote in [(project, "plan.md", f"{term} methodology"),
                                         (project, "alternate.md", f"Use a manual alternate for {term}"),
                                         (project, "budget.md", f"{project} budgeting delta"),
                                         ("common", f"{project}.md", f"{term} crosscutmanual")]:
            (root / folder).mkdir(exist_ok=True)
            (root / folder / filename).write_text(quote)
    init(root, "proof", policy_for())
    app = Librarian("proof")
    app.scan(True)
    for data in labels:
        if data["kind"] != "alias":
            continue
        project, term = data["project"], data["term"]
        handoff(app.ws, {"project": project, "goal": data["topic"],
                         "next": data["expected_next"], "refs": [f"{project}/plan.md"]}, f"{project}-initial")
        handoff(app.ws, {"project": project, "goal": "budgeting",
                         "next": "review spend", "refs": [f"{project}/budget.md"]}, f"{project}-budget")
        app.project_alias(data["alias"], project)
        hits = {row["path"]: row["revision_id"] for row in app.search(term, project=project)["hits"]}
        app.relate(hits[f"{project}/plan.md"], hits[f"{project}/alternate.md"], "contradicts", "review fixture")
    outcomes = []
    for index, data in enumerate(sorted(labels, key=lambda row: row["kind"] == "stale")):
        project, kind = data["project"], data["kind"]
        if kind == "stale":
            old = root / project / "plan.md"
            old.rename(old.with_name("renamed.md"))
            app.scan(True)
        packet = app.context(data["task"], data["recipe"], 8192)
        evidence = packet["evidence"]
        paths = {item["path"] for item in evidence if item.get("path")}
        actions = [item["quote"] for item in evidence if item["slot"] == "next"]
        allowed = [project + "/"] if kind != "reuse" else [project + "/", "common/"]
        wrong = [path for path in paths if not any(path.startswith(prefix) for prefix in allowed)]
        stale = kind == "stale" and bool(actions)
        missed = kind == "reviewed" and "conflicting_claims" not in packet["gaps"]
        exact = {
            "alias": lambda: actions == [data["expected_next"]],
            "named": lambda: actions == [data["expected_next"]],
            "reviewed": lambda: {f"{project}/plan.md", f"{project}/alternate.md"} <= paths,
            "stale": lambda: not actions and "handoff_references_changed" in packet["gaps"],
            "missing": lambda: not evidence and "no_matching_evidence" in packet["gaps"],
            "reuse": lambda: f"common/{project}.md" in paths,
        }[kind]()
        invalid = 0
        for item in evidence:
            if item["source_type"] == "file":
                fetched = app.get(item["document_id"], item["revision_id"], item["chunk_id"], packet["generation"])
                invalid += not all(item[key] == fetched[key] for key in ("path", "quote", "locator", "sha256"))
        outcomes.append({"id": index, "project": project, "kind": kind, "exact": exact,
                         "scope_violations": wrong, "stale_action": stale, "missed_reviewed_dispute": missed,
                         "invalid_citations": invalid, "bytes": len(packed(packet).encode())})
    return outcomes


if __name__ == "__main__":
    raw = LABELS.read_bytes()
    with TemporaryDirectory(prefix="nexus-heldout-") as temporary:
        outcomes = evaluate(Path(temporary).resolve(), json.loads(raw))
    report = {"labels_sha256": digest(raw), "cases": outcomes,
              "passed": all(o["exact"] and not (o["scope_violations"] or o["stale_action"] or
                            o["missed_reviewed_dispute"] or o["invalid_citations"]) for o in outcomes)}
    print(json.dumps(report, indent=2))
    sys.exit(not report["passed"])
