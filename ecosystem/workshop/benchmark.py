"""Replay the first 20 existing AgentNexus benchmark questions on an explicit source set."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1] / "AgentNexus"
LIB = ROOT.parent/"myAgents/Librarian"
sys.path.insert(0, str(LIB))
from engine.catalog import Catalog, ref
from engine.runtime import Run

# Order follows oversight/agentnexus_suite.json. Match by qualified name as lines change.
SYMBOLS = ["Callers.think", "Run.copy", "Callers.blocked", "command", "Run.review",
           "Run.plan_problems", "snapshot", "Run.join", "Run.commit", "Run.event", "Run.finish"]


def benchmark():
    suite = json.loads((LIB/"oversight/agentnexus_suite.json").read_text())[:20]
    results = []
    with TemporaryDirectory() as tmp:
        target = Path(tmp)
        for file in [ROOT/"AGENTS.md", *sorted((ROOT/"core").glob("*.py"))]:
            out = target/file.relative_to(ROOT)
            out.parent.mkdir(exist_ok=True)
            out.write_bytes(file.read_bytes())
        book = target/"orchestrations"
        book.mkdir()
        (book/"README.md").write_bytes((ROOT.parent/"Orchstrations/README.md").read_bytes())
        with Catalog(target, Run(roles={"extract", "rank"}), memory=True) as db:
            for index, case in enumerate(suite):
                expected = case["source"]
                if index >= 9:
                    path = expected.split(":")[0]
                    row = db.db.execute("SELECT * FROM spans WHERE path=? AND symbol=?",
                                         (path, SYMBOLS[index-9])).fetchone()
                    if not row:
                        raise ValueError(f"Missing expected definition {SYMBOLS[index-9]}")
                    expected = ref(row)
                else:
                    db.select(expected)
                hits = [ref(s) for s in db.search(case["query"])]
                results.append(dict(query=case["query"], expected=expected,
                                    rank=hits.index(expected)+1 if expected in hits else None))
    return dict(top1=sum(r["rank"] == 1 for r in results), top5=sum(bool(r["rank"]) for r in results),
                cases=len(results), results=results)


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
