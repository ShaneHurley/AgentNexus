"""Build a review-only source manifest from the two Librarian previews. Never move anything."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1] / "AgentNexus"
PARENT = ROOT.parent
REVIEW = Path(os.environ.get("NEXUS_HOME", Path.home()/".nexus")).resolve()/"workshop/review"
GROUPS = {
    "Mark3": ["core/agents/ide/mark3", "agents/ide/scripts/mark3", "agents/ide/scripts/mark3_*",
              "agents/ide/scripts/mark3lib", "agents/ide/tests/test_mark3*.py", "agents/ide/tests/fixtures/mark3"],
    "Mark2": ["mark2test"],
    "sxMark2": ["sxMark2"],
    "Daily-Coder": ["agents/coding/daily-coder-ecosystem"],
    "Research-Forge": ["agents/research/research-forge"],
}


def preview():
    os.umask(0o077)
    REVIEW.mkdir(exist_ok=True, parents=True)
    subprocess.run([PARENT/"projects/organize/.librarian/lib", "preview", "--root", ROOT,
                    "--out", REVIEW/"upkeep-preview.md"], cwd=ROOT, check=True)
    data = subprocess.check_output([PARENT/"myAgents/Librarian/agents","preview",ROOT], cwd=ROOT)
    source = json.loads(data)
    (REVIEW/"librarian-preview.json").write_bytes(data)
    indexed = {row["path"]: row["sha256"] for row in source["files"]}
    targets, rows, holds = set(), [], []
    for package, patterns in GROUPS.items():
        for pattern in patterns:
            for entry in sorted(ROOT.glob(pattern)):
                if entry.is_symlink() or (entry/".git").exists():
                    holds.append(str(entry.relative_to(ROOT)))
                    continue
                files = entry.rglob("*") if entry.is_dir() else [entry]
                for file in sorted(files):
                    if not file.is_file():
                        continue
                    rel = file.relative_to(ROOT)
                    # Retain Mark3's current internal path relationships during extraction.
                    dest = rel if package == "Mark3" else file.relative_to(entry)
                    out = PARENT/"myAgents"/package/dest
                    if (str(rel) not in indexed or file.resolve() != file or out.resolve() != out
                            or os.path.lexists(out) or str(out).casefold() in targets):
                        holds.append(str(rel))
                        continue
                    digest = hashlib.sha256(file.read_bytes()).hexdigest()
                    if digest != indexed[str(rel)]:
                        raise RuntimeError(f"Changed while reviewing {rel}")
                    rows.append(dict(agent=package, source=str(file), destination=str(out), sha256=digest))
                    targets.add(str(out).casefold())
    report = dict(status="Review only. Moves require approval. Excluded dependencies must be resolved first.",
                  root=str(ROOT), candidates=rows, excluded_count=len(holds),
                  excluded_by_group={k:sum(any(p == v or p.startswith(v + "/") for v in patterns)
                                           for p in holds) for k,patterns in GROUPS.items()},
                  totals={k:sum(r["agent"]==k for r in rows) for k in GROUPS})
    (REVIEW/"candidates.json").write_text(json.dumps(report,indent=2))
    print(report["totals"], "held", len(holds))


if __name__ == "__main__":
    preview()
