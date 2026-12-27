"""End-to-end disposable messy-project demonstration for Nexus Librarian 0.3.1."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import mkdtemp

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from librarian import backup, context, docs_publish, history, onboard, records, scan, search, store
from librarian.common import digest
from librarian.config import policy_for


def snapshot(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): digest(p.read_bytes())
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


def create_messy_fixture(root: Path) -> dict[str, str]:
    """Create a disposable messy multi-component project for D05 and X01 walkthroughs."""
    files = {
        "README.md": (
            "# Atlas Scoring Service\n\n"
            "Purpose: Deterministic user risk and relevance scoring service.\n"
        ),
        "pyproject.toml": "[project]\nname = \"atlas-scoring\"\nversion = \"0.3.0\"\n",
        "src/scoring.py": (
            "def calculateUserScore(events: list[int]) -> int:\n"
            "    \"\"\"Primary scoring implementation using weighted event counts.\"\"\"\n"
            "    return sum(events)\n"
        ),
        "components/cache_utils.py": (
            "def normalizeCacheKey(raw: str) -> str:\n"
            "    return raw.strip().lower()\n"
        ),
        "decisions/scoring_v2.md": (
            "# Scoring Architecture v2\n\n"
            "Approved decision: use bounded integer weights in calculateUserScore.\n"
            "Legacy paragraph removed in v3: older threshold multiplier was 42.\n"
        ),
        "drafts/scoring_v1.md": (
            "# Scoring Draft v1 (Obsolete)\n\n"
            "Superseded draft: unbounded floating-point scoring prototype.\n"
        ),
        "drafts/scoring_v1_twin.md": (
            "# Scoring Draft v1 (Obsolete)\n\n"
            "Superseded draft: unbounded floating-point scoring prototype.\n"
        ),
        "tests/test_scoring.py": (
            "def test_scoring_overflow():\n"
            "    assert False, 'overflow check pending'\n"
        ),
    }
    for rel, body in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    return files


def run_walkthrough(source: Path, state_dir: Path, work_dir: Path, workspace: str = "demo") -> dict:
    """Execute full 0.3.1 onboarding, lookup, docs, history, refresh, and backup/restore flow."""
    prev_home = os.environ.get("LIBRARIAN_HOME")
    os.environ["LIBRARIAN_HOME"] = str(state_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        before = snapshot(source)
        preview = onboard.preview_onboarding(source, workspace, mode="single")
        confirmed = onboard.confirm_onboarding(
            source, workspace, preview_id=preview["preview_id"], mode="single"
        )
        ws = store.Workspace(workspace)
        scan.refresh(ws)

        with ws.database() as db:
            v2_row = db.execute(
                "SELECT doc, rev FROM member_intervals WHERE path='decisions/scoring_v2.md' AND to_g IS NULL"
            ).fetchone()
            v1_row = db.execute(
                "SELECT doc, rev FROM member_intervals WHERE path='drafts/scoring_v1.md' AND to_g IS NULL"
            ).fetchone()
            test_row = db.execute(
                "SELECT doc, rev FROM member_intervals WHERE path='tests/test_scoring.py' AND to_g IS NULL"
            ).fetchone()
            proj_name = confirmed["projects"][0] if confirmed.get("projects") else workspace

        records.review(ws, v2_row["doc"], v2_row["rev"], "approved", "Governing v2 decision")
        records.relate(ws, v2_row["rev"], v1_row["rev"], "supersedes", "v2 supersedes v1")

        # Record a failing test observation so blockers surface clearly
        now = datetime.now(timezone.utc).isoformat()
        records.observe(
            ws,
            test_row["doc"],
            test_row["rev"],
            "pytest tests/test_scoring.py",
            "macos-py312",
            "1 failed",
            report={
                "outcome": "failed",
                "exit_code": 1,
                "runner": "pytest",
                "argv": ["pytest", "tests/test_scoring.py"],
                "started": now,
                "ended": now,
                "collected": 1,
                "executed": 1,
                "passed": 0,
                "failed": 1,
                "errors": 0,
                "skipped": 0,
                "suite": "scoring-tests",
                "attested": True,
            },
        )

        # Capture lossless Markdown history A -> B -> A for decisions/scoring_v2.md
        original_v2_bytes = (source / "decisions/scoring_v2.md").read_bytes()
        edited_v2_bytes = (
            b"# Scoring Architecture v2\r\n\r\n"
            b"Approved decision: use bounded integer weights in calculateUserScore.\r\n"
        )
        with ws.writer(), ws.database() as db, store.transaction(db, write=True):
            cap1 = history.capture_version(
                db, proj_name, "decisions/scoring_v2.md", "decisions/scoring_v2.md",
                original_v2_bytes, origin="import", reason="initial v2 decision",
            )
            cap2 = history.capture_version(
                db, proj_name, "decisions/scoring_v2.md", "decisions/scoring_v2.md",
                edited_v2_bytes, origin="import", reason="removed legacy paragraph",
            )

        # Build private single docs/ tree (0 source writes)
        docs_res = docs_publish.publish_docs(ws, publish=False)
        assert snapshot(source) == before, "Source mutated during onboarding/docs"

        # Lookups: primary symbol, ambiguous/obsolete copy check, unanswerable query
        with ws.database() as db:
            sym_res = search.lookup(db, ws, "calculateUserScore", mode="auto")
            ambig_res = search.lookup(db, ws, "unbounded floating-point scoring", mode="auto")
            none_res = search.lookup(db, ws, "nonexistent_quantum_flux_symbol", mode="auto")
            hist_res = history.search_history(db, proj_name, "older threshold multiplier 42")
            diff_res = history.diff_versions(db, proj_name, cap1["version_id"], cap2["version_id"])
            verify_res = history.verify_history(db, proj_name, raise_on_error=True)

        export_path = work_dir / "exported_v2_original.md"
        with ws.database() as db:
            history.export_version(db, ws, proj_name, cap1["version_id"], export_path)
        assert export_path.read_bytes() == original_v2_bytes

        pkt = context.build(ws, "Resume scoring service task", "current_state", 4096, "bytes")

        # Refresh after a source edit in a disposable copy or verify no-op refresh before backup
        backup_dir = work_dir / "backup-030"
        backup.backup(ws, backup_dir)

        # Restore into clean isolated LIBRARIAN_HOME and clean root copy
        restored_home = work_dir / "restored-home"
        restored_root = work_dir / "restored-root"
        shutil.copytree(source, restored_root)
        os.environ["LIBRARIAN_HOME"] = str(restored_home)
        restore_res = backup.restore(backup_dir, workspace, root=restored_root)
        ws_restored = store.Workspace(workspace)
        from librarian import scope
        scope.grant_project(ws_restored, proj_name, "default", scope="history",
                            reason="Owner re-authorizes disposable demo after restore")
        with ws_restored.database() as db:
            restored_lookup = search.lookup(db, ws_restored, "calculateUserScore", mode="auto")
            restored_hist = history.search_history(db, proj_name, "older threshold multiplier 42")

        assert snapshot(source) == before, "Original source tree modified"
        return {
            "confirmed": confirmed,
            "docs_home": docs_res["home_path"],
            "symbol_hits": [h["path"] for h in sym_res.get("hits", [])],
            "ambiguous_gaps": ambig_res.get("gaps", []),
            "unanswerable_gaps": none_res.get("gaps", []),
            "history_hits": len(hist_res.get("hits", [])),
            "diff_changed": diff_res["changed"],
            "history_verified": verify_res["ok"],
            "exported_exact_bytes": export_path.read_bytes() == original_v2_bytes,
            "packet_risks": len(pkt.get("risks", [])),
            "restore": restore_res,
            "restored_symbol_hits": [h["path"] for h in restored_lookup.get("hits", [])],
            "restored_history_hits": len(restored_hist.get("hits", [])),
        }
    finally:
        if prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = prev_home


def main():
    tmp = Path(mkdtemp(dir="/private/tmp", prefix="librarian-demo-"))
    try:
        source = tmp / "messy-project"
        source.mkdir()
        create_messy_fixture(source)
        result = run_walkthrough(source, tmp / "state", tmp / "work", workspace="demo")
        print(json.dumps(result, indent=2))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
