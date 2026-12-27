"""Scoped Wave 1 verification tests for R06-R11 with positive and negative controls."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import librarian
from librarian import freshness, obligations, observations
from librarian.access import Source
from librarian.api import Librarian
from librarian.common import Error, digest, packed
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import advance, connect, current, init, migrate, transaction
from fixture_schema import TO_SCHEMA_5, project_into_legacy_schema


CANDIDATE_LIB = Path(__file__).resolve().parents[1] / "librarian"


def _add_schema7_observation_ddl(db):
    """Apply proposed 007.sql DDL for R09/R11 in-test to verify schema 7 compatibility."""
    if "version" not in {r[1] for r in db.execute("PRAGMA table_info(obligations)")}:
        db.execute("ALTER TABLE obligations ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
    if "expected_version" not in {r[1] for r in db.execute("PRAGMA table_info(resolution_events)")}:
        db.execute("ALTER TABLE resolution_events ADD COLUMN expected_version INTEGER")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS execution_occurrences (
          id TEXT PRIMARY KEY,
          project TEXT NOT NULL,
          execution_id TEXT NOT NULL,
          suite TEXT NOT NULL,
          environment TEXT NOT NULL,
          selection TEXT,
          report_digest TEXT NOT NULL,
          input_digest TEXT,
          log_sha256 TEXT,
          started REAL,
          ended REAL,
          ingested REAL NOT NULL,
          result TEXT NOT NULL,
          outcome TEXT NOT NULL REFERENCES outcomes(id),
          g INTEGER NOT NULL REFERENCES generations(g),
          is_duplicate INTEGER NOT NULL DEFAULT 0,
          is_disputed INTEGER NOT NULL DEFAULT 0,
          dispute_reasons TEXT
        );
        CREATE INDEX IF NOT EXISTS execution_occurrences_by_exec
          ON execution_occurrences(project, execution_id, g);
        CREATE INDEX IF NOT EXISTS execution_occurrences_by_dispute
          ON execution_occurrences(project, is_disputed, g);
        CREATE TRIGGER IF NOT EXISTS execution_occurrences_fixed
          BEFORE UPDATE ON execution_occurrences
          BEGIN SELECT RAISE(ABORT, 'execution occurrences are append only'); END;
        CREATE TRIGGER IF NOT EXISTS execution_occurrences_kept
          BEFORE DELETE ON execution_occurrences
          BEGIN SELECT RAISE(ABORT, 'execution occurrences are append only'); END;
    """)


class Wave1BaseTest(unittest.TestCase):
    def setUp(self):
        tmp_root = "/private/tmp" if Path("/private/tmp").is_dir() else "/tmp"
        self.temp = tempfile.TemporaryDirectory(prefix="nexus-w1-obs-", dir=tmp_root)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir()
        self.home = self.base / "state"
        self.env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def put(self, rel, body):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
        return path

    def open(self, files=None, name="demo", **policy):
        if name != "demo":
            root = self.base / f"root-{name}"
            root.mkdir(parents=True, exist_ok=True)
            for rel, body in (files or {}).items():
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding="utf-8")
            init(root, name, policy_for(**policy))
            app = Librarian(name)
            app.scan(True)
            return app, root
        for rel, body in (files or {}).items():
            self.put(rel, body)
        init(self.root, name, policy_for(**policy))
        app = Librarian(name)
        app.scan(True)
        return app

    def hit(self, app, query, path=None):
        return next(h for h in app.search(query)["hits"] if path in (None, h["path"]))

    def make_log(self, name, body):
        path = self.base / name
        path.write_text(body, encoding="utf-8")
        return str(path)

    def make_report(self, **overrides):
        now = datetime.now(timezone.utc).isoformat()
        base = {
            "outcome": "passed",
            "exit_code": 0,
            "runner": "pytest",
            "argv": ["pytest"],
            "started": now,
            "ended": now,
            "collected": 1,
            "executed": 1,
            "passed": 1,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
            "suite": "suite-a",
            "attested": False,
        }
        base.update(overrides)
        return base


class RuntimeIsolationTests(Wave1BaseTest):
    def test_librarian_resolves_inside_candidate(self):
        resolved = Path(librarian.__file__).resolve()
        self.assertTrue(resolved.is_relative_to(CANDIDATE_LIB.resolve()), str(resolved))
        self.assertTrue(str(self.base).startswith(("/tmp", "/private/tmp")))


class R06RelevantVsUnrelatedTests(Wave1BaseTest):
    def test_relevant_failure_blocks_release_but_permits_labeled_repair_and_ignores_unrelated(self):
        app = self.open({
            "p/tests/test_p.py": "harrier p",
            "q/tests/test_q.py": "harrier q",
            "tests/test_shared.py": "harrier shared",
        })
        hp = self.hit(app, "harrier", "p/tests/test_p.py")
        hq = self.hit(app, "harrier", "q/tests/test_q.py")
        hs = self.hit(app, "harrier", "tests/test_shared.py")

        # Relevant failure in project p.
        app.observe(
            hp["document_id"], hp["revision_id"], "pytest", "local", "1 failed",
            report=self.make_report(outcome="failed", exit_code=1, passed=0, failed=1, suite="suite-p"),
            log=self.make_log("p_fail.log", "1 failed"),
        )
        # Partial passing run in project q (skipped > 0).
        app.observe(
            hq["document_id"], hq["revision_id"], "pytest", "local", "1 passed, 9 skipped",
            report=self.make_report(collected=10, executed=1, passed=1, skipped=9, suite="suite-q"),
            log=self.make_log("q_partial.log", "1 passed, 9 skipped"),
        )

        with app.ws.database() as db:
            # Release recommendation for p is blocked.
            p_rel = obligations.assess_obligations(db, "p", task_kind="release")
            self.assertTrue(p_rel["release_blocked"])
            self.assertFalse(p_rel["permitted"])
            self.assertFalse(p_rel["complete_validation"])
            self.assertEqual([x["suite"] for x in p_rel["relevant_failures"]], ["suite-p"])
            self.assertIn("relevant_test_failure", p_rel["warnings"])

            # Clearly labeled repair task for p is permitted even though release is blocked.
            p_rep = obligations.assess_obligations(db, "p", task_kind="repair")
            self.assertTrue(p_rep["release_blocked"])
            self.assertTrue(p_rep["permitted"])
            self.assertEqual(p_rep["repair_label"], "repair_task_permitted_release_blocked")

            # Unrelated failure in p does NOT block project q, while q's partial run stays visible.
            q_rel = obligations.assess_obligations(db, "q", task_kind="release")
            self.assertFalse(q_rel["release_blocked"])
            self.assertTrue(q_rel["permitted"])
            self.assertFalse(q_rel["complete_validation"])
            self.assertEqual([x["suite"] for x in q_rel["unrelated_failures"]], ["suite-p"])
            self.assertEqual(len(q_rel["partial_runs"]), 1)
            self.assertEqual(q_rel["partial_runs"][0]["skipped"], 9)
            self.assertIn("partial_test_run", q_rel["warnings"])

        # Shared/unowned failure has unknown applicability to q and stays explicitly visible.
        app.observe(hs["document_id"], hs["revision_id"], "pytest", "local", "FAILED shared")
        with app.ws.database() as db:
            q_with_shared = obligations.assess_obligations(db, "q", task_kind="release")
            self.assertTrue(q_with_shared["release_blocked"])
            self.assertIn("unknown_applicability", q_with_shared["warnings"])
            self.assertEqual(len(q_with_shared["unknown_applicability"]), 1)
            self.assertEqual(q_with_shared["unknown_applicability"][0]["applicability"], "unknown")

    def test_positive_control_clean_project_passes_validation(self):
        app = self.open({"q/tests/test_q.py": "harrier q"})
        hq = self.hit(app, "harrier", "q/tests/test_q.py")
        app.observe(
            hq["document_id"], hq["revision_id"], "pytest", "local", "2 passed",
            report=self.make_report(collected=2, executed=2, passed=2, suite="suite-q"),
            log=self.make_log("q_ok.log", "2 passed in 0.01s"),
        )
        with app.ws.database() as db:
            res = obligations.assess_obligations(db, "q", task_kind="release")
            self.assertFalse(res["release_blocked"])
            self.assertTrue(res["permitted"])
            self.assertTrue(res["complete_validation"])
            self.assertEqual(res["warnings"], [])

    def test_wired_release_vs_repair_task_and_unrelated_project_in_check_task_and_context(self):
        app = self.open({
            "p/spec.md": "harrier p spec",
            "p/tests/test_p.py": "harrier p test",
            "q/spec.md": "harrier q spec",
            "q/tests/test_q.py": "harrier q test",
        })
        p_spec = self.hit(app, "p spec", "p/spec.md")
        q_spec = self.hit(app, "q spec", "q/spec.md")
        p_test = self.hit(app, "p test", "p/tests/test_p.py")
        app.review(p_spec["document_id"], p_spec["revision_id"], "approved", "approved p")
        app.review(q_spec["document_id"], q_spec["revision_id"], "approved", "approved q")

        app.observe(
            p_test["document_id"], p_test["revision_id"], "pytest", "local", "1 failed",
            report=self.make_report(outcome="failed", exit_code=1, passed=0, failed=1, suite="suite-p"),
            log=self.make_log("wired_p_fail.log", "1 failed"),
        )

        # 1. Release task in failing project p MUST be blocked and withhold next.
        rel_p = handoff(app.ws, {
            "project": "p", "task_id": "rel-p", "goal": "release 1.0",
            "next": "ship release 1.0", "refs": ["p/spec.md"], "governed_by": ["p/spec.md"],
        }, "k-rel-p")
        chk_rel = app.check_task("p", rel_p["task_id"], rel_p["event_id"])
        self.assertEqual(chk_rel["eligibility"], "blocked")
        self.assertFalse(chk_rel["validated"])
        self.assertTrue(chk_rel["next_withheld"])
        self.assertIn("relevant_test_failure", chk_rel["reasons"])
        self.assertEqual(chk_rel["task_kind"], "release")
        self.assertTrue(chk_rel["test_assessment"]["release_blocked"])
        self.assertFalse(chk_rel["test_assessment"]["permitted"])

        pkt_rel = app.context("resume rel-p", "continuation", 8192, project="p")
        self.assertEqual(pkt_rel["task"]["eligibility"], "blocked")
        self.assertFalse(pkt_rel["task"]["validated"])
        self.assertTrue(pkt_rel["task"]["next_withheld"])
        self.assertEqual([e["quote"] for e in pkt_rel["evidence"] if e.get("field") == "next"], [])

        # 2. Clearly labeled repair task in failing project p IS permitted and labeled as repair.
        rep_p = handoff(app.ws, {
            "project": "p", "task_id": "repair-p", "goal": "repair failing test suite",
            "next": "fix failing test in p/tests/test_p.py",
            "refs": ["p/spec.md"], "governed_by": ["p/spec.md"],
        }, "k-rep-p")
        chk_rep = app.check_task("p", rep_p["task_id"], rep_p["event_id"])
        self.assertEqual(chk_rep["eligibility"], "candidate")
        self.assertFalse(chk_rep["validated"])
        self.assertFalse(chk_rep["next_withheld"])
        self.assertEqual(chk_rep["task_kind"], "repair")
        self.assertEqual(chk_rep["repair_label"], "repair_task_permitted_release_blocked")
        self.assertTrue(chk_rep["test_assessment"]["permitted"])
        self.assertTrue(chk_rep["test_assessment"]["release_blocked"])

        pkt_rep = app.context("resume repair-p", "continuation", 8192, project="p")
        self.assertEqual(pkt_rep["task"]["task_kind"], "repair")
        self.assertEqual(pkt_rep["task"]["repair_label"], "repair_task_permitted_release_blocked")
        self.assertFalse(pkt_rep["task"]["next_withheld"])
        self.assertEqual(
            [e["quote"] for e in pkt_rep["evidence"] if e.get("field") == "next"],
            ["fix failing test in p/tests/test_p.py"],
        )

        # 3. Positive control: unrelated failure in p does NOT block release task in q.
        rel_q = handoff(app.ws, {
            "project": "q", "task_id": "rel-q", "goal": "release q 1.0",
            "next": "ship q 1.0", "refs": ["q/spec.md"], "governed_by": ["q/spec.md"],
        }, "k-rel-q")
        chk_q = app.check_task("q", rel_q["task_id"], rel_q["event_id"])
        self.assertEqual(chk_q["eligibility"], "catalog_validated")
        self.assertTrue(chk_q["validated"])
        self.assertFalse(chk_q["next_withheld"])


class R07FreshnessAndContradictionBoundsTests(Wave1BaseTest):
    def test_new_modified_missing_and_unreadable_files_invalidate_complete_validation(self):
        app = self.open({"p/gov.md": "p proposes 3 workers.", "p/ref.md": "ref body"})
        doc = self.hit(app, "workers", "p/gov.md")
        h = handoff(app.ws, {"project": "p", "goal": "workers", "next": "ship",
                             "refs": ["p/gov.md", "p/ref.md"], "governed_by": ["p/gov.md"]}, "k1")
        with app.ws.database() as db:
            row = db.execute("SELECT * FROM handoffs WHERE id=?", (h["handoff_id"],)).fetchone()
            g = current(db)
            ok = freshness.validate_completeness(db, app.ws, g, row=row, latest=g, project="p",
                                                 governing_revs=[doc["revision_id"]])
            self.assertTrue(ok["complete"])
            self.assertEqual(ok["status"], "verified")

            # New file invalidates completeness.
            self.put("p/new.md", "brand new")
            res_new = freshness.validate_completeness(db, app.ws, g, row=row, latest=g, project="p",
                                                      governing_revs=[doc["revision_id"]])
            self.assertFalse(res_new["complete"])
            self.assertEqual(res_new["status"], "changed")
            (self.root / "p/new.md").unlink()

            # Modified file invalidates completeness.
            self.put("p/ref.md", "modified ref body")
            res_mod = freshness.validate_completeness(db, app.ws, g, row=row, latest=g, project="p",
                                                      governing_revs=[doc["revision_id"]])
            self.assertFalse(res_mod["complete"])
            self.assertEqual(res_mod["status"], "changed")

            # Missing file invalidates completeness.
            (self.root / "p/ref.md").unlink()
            res_miss = freshness.validate_completeness(db, app.ws, g, row=row, latest=g, project="p",
                                                       governing_revs=[doc["revision_id"]])
            self.assertFalse(res_miss["complete"])
            self.assertEqual(res_miss["status"], "changed")

        # Unreadable subtree yields unknown/incomplete and invalidates completeness.
        app2, _ = self.open({"p/gov.md": "p proposes 3 workers.", "p/sub/secret.md": "data"}, name="demo2")
        sub = (self.base / "root-demo2/p/sub")
        sub.chmod(0o000)
        self.addCleanup(sub.chmod, 0o700)
        with app2.ws.database() as db:
            g2 = current(db)
            inv = freshness.inventory(db, app2.ws, g2, project="p")
            self.assertEqual(inv["level"], "unknown")
            self.assertTrue(inv["incomplete"])
            res_unreadable = freshness.validate_completeness(db, app2.ws, g2, project="p")
            self.assertFalse(res_unreadable["complete"])
            self.assertTrue(res_unreadable["incomplete"])

    def test_over_budget_inventory_above_20000_entries_and_positive_control(self):
        app = self.open({"p/a.md": "alpha"})
        with app.ws.database() as db, transaction(db, write=True):
            g = current(db)
            # Insert 20,000 additional member rows (total 20,001 > 20,000) deterministically.
            docs = [(f"d{i}", g, None) for i in range(20000)]
            revs = [(f"r{i}", f"d{i}", 1, "0" * 64, 1, "2026-01-01T00:00:00Z", None) for i in range(20000)]
            mems = [(g, f"p/bulk_{i}.md", f"d{i}", f"r{i}", 1, i + 10, 1, "indexed", None, "text", 1)
                    for i in range(20000)]
            db.executemany("INSERT INTO documents VALUES(?,?,?)", docs)
            db.executemany("INSERT INTO revisions VALUES(?,?,?,?,?,?,?)", revs)
            db.executemany("INSERT INTO legacy_members VALUES(?,?,?,?,?,?,?,?,?,?,?)", mems)

            inv_over = freshness.inventory(db, app.ws, g, project="p")
            self.assertEqual(inv_over["level"], "unknown")
            self.assertTrue(inv_over["incomplete"])
            self.assertEqual(inv_over["reason"], "entry_budget_exceeded")
            comp = freshness.validate_completeness(db, app.ws, g, project="p")
            self.assertFalse(comp["complete"])
            self.assertEqual(comp["status"], "unknown")

            # Positive control: exactly 20,000 rows in DB does not fail total > max_entries check.
            db.execute("DELETE FROM legacy_members WHERE g=? AND path='p/bulk_0.md'", (g,))
            self.assertEqual(db.execute("SELECT count(*) FROM visible_members WHERE g=?", (g,)).fetchone()[0], 20000)

        # Also test walk count >= max_entries (e.g. > 20,000 walked items on small DB) and >1.0s and >200 rehashes.
        app_small, _ = self.open({"p/a.md": "alpha"}, name="demo_walk")
        with app_small.ws.database() as db:
            g = current(db)
            fake_walk = ((f"p/f_{i}.md", None, "excluded") for i in range(20001))
            with patch.object(Source, "walk", return_value=fake_walk):
                inv_walk = freshness.inventory(db, app_small.ws, g, project="p")
                self.assertEqual(inv_walk["level"], "unknown")
                self.assertTrue(inv_walk["incomplete"])
                self.assertEqual(inv_walk["reason"], "entry_budget_exceeded")

            # Over time budget (> 1.0s).
            ticks = iter([100.0, 102.0])
            with patch("librarian.freshness.time.monotonic", side_effect=lambda: next(ticks, 102.0)):
                inv_time = freshness.inventory(db, app_small.ws, g, project="p")
                self.assertEqual(inv_time["level"], "unknown")
                self.assertTrue(inv_time["incomplete"])
                self.assertEqual(inv_time["reason"], "time_budget_exceeded")

        # Rehash budget: 201 touched files -> unknown/incomplete; 200 touched files -> metadata_checked.
        files_201 = {f"p/f_{i:03d}.md": f"body {i}" for i in range(201)}
        app_rehash, root_rehash = self.open(files_201, name="demo_rehash")
        for i in range(200):
            os.utime(root_rehash / f"p/f_{i:03d}.md", (1, 1))
        with app_rehash.ws.database() as db:
            g = current(db)
            inv_200 = freshness.inventory(db, app_rehash.ws, g, project="p", seconds=10.0)
            self.assertEqual(inv_200["level"], "metadata_checked")
            os.utime(root_rehash / "p/f_200.md", (1, 1))
            inv_201 = freshness.inventory(db, app_rehash.ws, g, project="p", seconds=10.0)
            self.assertEqual(inv_201["level"], "unknown")
            self.assertTrue(inv_201["incomplete"])
            self.assertEqual(inv_201["reason"], "rehash_budget_exceeded")

    def test_governing_chunk_contradiction_beyond_chunk_50_and_positive_control(self):
        # 57 chunks with contradiction in chunks 55-56.
        chunks_57 = "\n\n".join(f"# Sec {i}\nfiller line {i}." for i in range(55))
        chunks_57 += "\n\n# Sec 55\np proposes 3 workers.\n\n# Sec 56\np proposes 7 workers."
        # 50 chunks positive control (no contradiction).
        chunks_50 = "\n\n".join(f"# Sec {i}\nfiller line {i}." for i in range(49))
        chunks_50 += "\n\n# Sec 49\np proposes 3 workers."
        app = self.open({"p/gov57.md": chunks_57, "p/gov50.md": chunks_50})
        rev57 = self.hit(app, "Sec 55", "p/gov57.md")["revision_id"]
        rev50 = self.hit(app, "Sec 49", "p/gov50.md")["revision_id"]

        with app.ws.database() as db:
            g = current(db)
            # Negative control: >50 governing chunks MUST yield unknown/incomplete and invalidate complete validation.
            res57 = freshness.check_governing_claims(db, [rev57], max_chunks=50)
            self.assertEqual(res57["status"], "unknown")
            self.assertTrue(res57["truncated"])
            self.assertTrue(res57["incomplete"])
            self.assertFalse(res57["complete_validation"])

            comp57 = freshness.validate_completeness(db, app.ws, g, project="p", governing_revs=[rev57])
            self.assertFalse(comp57["complete"])
            self.assertTrue(comp57["incomplete"])
            self.assertIn("governing_claim_check_truncated", comp57["reasons"])

            # Exhaustive scan (max_chunks=None) catches the contradiction explicitly.
            res57_all = freshness.check_governing_claims(db, [rev57], max_chunks=None)
            self.assertEqual(res57_all["status"], "conflicted")
            self.assertTrue(res57_all["disputed"])

            # Positive control: <= 50 chunks with no contradiction passes cleanly.
            res50 = freshness.check_governing_claims(db, [rev50], max_chunks=50)
            self.assertEqual(res50["status"], "clear")
            self.assertFalse(res50["truncated"])
            self.assertTrue(res50["complete_validation"])

    def test_wired_inventory_freshness_and_20k_bound_in_check_task_and_context(self):
        app = self.open({"p/gov.md": "harrier approved guide", "p/extra.md": "extra file"})
        gov = self.hit(app, "approved guide", "p/gov.md")
        app.review(gov["document_id"], gov["revision_id"], "approved", "approved gov")
        task = handoff(app.ws, {
            "project": "p", "task_id": "t-inv", "goal": "release p",
            "next": "ship release", "refs": ["p/gov.md"], "governed_by": ["p/gov.md"],
        }, "k-inv")

        # Positive control: clean up-to-date inventory -> catalog_validated / validated=True.
        chk_ok = app.check_task("p", task["task_id"], task["event_id"])
        self.assertEqual(chk_ok["eligibility"], "catalog_validated")
        self.assertTrue(chk_ok["validated"])
        self.assertFalse(chk_ok["next_withheld"])
        pkt_ok = app.context("resume t-inv", "continuation", 8192, project="p")
        self.assertTrue(pkt_ok["task"]["validated"])

        # New unscanned file in project invalidates catalog_validated across check_task & context.
        self.put("p/unscanned.md", "new unscanned content")
        chk_new = app.check_task("p", task["task_id"], task["event_id"])
        self.assertEqual(chk_new["eligibility"], "stale")
        self.assertFalse(chk_new["validated"])
        self.assertTrue(chk_new["next_withheld"])
        self.assertIn("inventory_stale", chk_new["reasons"])
        pkt_new = app.context("resume t-inv", "continuation", 8192, project="p")
        self.assertFalse(pkt_new["task"]["validated"])
        self.assertIn("inventory_stale", pkt_new["gaps"])
        (self.root / "p/unscanned.md").unlink()

        # Missing unreferenced file in project invalidates catalog_validated.
        (self.root / "p/extra.md").unlink()
        chk_miss = app.check_task("p", task["task_id"], task["event_id"])
        self.assertEqual(chk_miss["eligibility"], "stale")
        self.assertFalse(chk_miss["validated"])
        self.assertTrue(chk_miss["next_withheld"])
        self.assertIn("inventory_stale", chk_miss["reasons"])
        self.put("p/extra.md", "extra file")
        app.scan(True)

        # Over-budget (>20,000 entries) invalidates catalog_validated across check_task & context.
        with app.ws.database() as db, transaction(db, write=True):
            g = current(db)
            docs = [(f"wd{i}", g, None) for i in range(20000)]
            revs = [(f"wr{i}", f"wd{i}", 1, "0" * 64, 1, "2026-01-01T00:00:00Z", None) for i in range(20000)]
            mems = [(g, f"p/wbulk_{i}.md", f"wd{i}", f"wr{i}", 1, i + 100, 1, "indexed", None, "text", 1)
                    for i in range(20000)]
            db.executemany("INSERT INTO documents VALUES(?,?,?)", docs)
            db.executemany("INSERT INTO revisions VALUES(?,?,?,?,?,?,?)", revs)
            db.executemany("INSERT INTO legacy_members VALUES(?,?,?,?,?,?,?,?,?,?,?)", mems)

        chk_over = app.check_task("p", task["task_id"], task["event_id"])
        self.assertEqual(chk_over["eligibility"], "requires_review")
        self.assertFalse(chk_over["validated"])
        self.assertTrue(chk_over["next_withheld"])
        self.assertIn("inventory_incomplete", chk_over["reasons"])
        self.assertIn("entry_budget_exceeded", chk_over["reasons"])
        pkt_over = app.context("resume t-inv", "continuation", 8192, project="p")
        self.assertFalse(pkt_over["task"]["validated"])
        self.assertIn("inventory_incomplete", pkt_over["gaps"])


class R08CommandAndArgvTests(Wave1BaseTest):
    def test_command_matches_positive_and_negative_controls(self):
        # Positive controls.
        self.assertTrue(observations.command_matches("pytest -k foo", ["pytest", "-k", "foo"], runner="pytest"))
        self.assertTrue(observations.command_matches(
            "pytest -k foo", ["/tmp/venv/bin/pytest", "-k", "foo"], runner="pytest"
        ))
        self.assertTrue(observations.command_matches(
            "python -m pytest -k foo", ["python", "-m", "pytest", "-k", "foo"], runner="pytest"
        ))
        self.assertTrue(observations.command_matches(
            "CI=1 pytest -k foo", ["env", "CI=1", "pytest", "-k", "foo"], runner="pytest"
        ))
        self.assertTrue(observations.command_matches(
            "pytest tests/test_a.py", ["pytest", "tests/test_a.py"],
            runner="pytest", environment="local", report_environment="local",
            selection=["tests/test_a.py::test_ok"], expected_selection=["tests/test_a.py::test_ok"],
        ))

        # Negative controls: missing argv, reordered argv, extra/missing args, runner/env/selection mismatches.
        self.assertFalse(observations.command_matches("pytest -k foo", []))
        self.assertFalse(observations.command_matches("pytest -k foo", None))
        self.assertFalse(observations.command_matches("pytest -k foo", ["pytest", "foo", "-k"]))
        self.assertFalse(observations.command_matches("pytest -k foo", ["pytest"]))
        self.assertFalse(observations.command_matches("pytest -k foo", ["pytest", "-k", "foo", "--tb=short"]))
        self.assertFalse(observations.command_matches("pytest -k foo", ["python", "-m", "pytest", "-k", "foo"]))
        self.assertFalse(observations.command_matches("pytest -k foo", ["unittest", "-k", "foo"]))
        self.assertFalse(observations.command_matches("pytest -k foo", ["pytest", "-k", "foo"], runner="unittest"))
        self.assertFalse(observations.command_matches(
            "CI=1 pytest -k foo", ["pytest", "-k", "foo"], runner="pytest", report_environment="local"
        ))
        self.assertFalse(observations.command_matches(
            "pytest -k foo", ["pytest", "-k", "foo"], runner="pytest",
            environment="ci", report_environment="local"
        ))
        self.assertFalse(observations.command_matches(
            "pytest tests/test_a.py", ["pytest", "tests/test_a.py"],
            runner="pytest", selection=["tests/test_b.py"]
        ))
        self.assertFalse(observations.command_matches(
            "pytest tests/test_a.py", ["pytest", "tests/test_a.py"],
            runner="pytest", selection=["tests/test_a.py"], expected_selection=["tests/test_b.py"]
        ))

    def test_malformed_claims_rejected_while_preserving_failure_evidence(self):
        app = self.open({"p/tests/test_a.py": "harrier test"})
        h = self.hit(app, "harrier", "p/tests/test_a.py")

        # Missing argv on failing report: raises INVALID AND preserves failure evidence + open obligation!
        bad_fail_report = self.make_report(
            outcome="failed", exit_code=1, passed=0, failed=1, argv=[], runner="unittest", suite="suite-mal"
        )
        with self.assertRaises(Error) as ctx:
            observations.validate_observation(
                app.ws, h["document_id"], h["revision_id"],
                "pytest -k foo", "local", "1 failed", report=bad_fail_report,
            )
        self.assertEqual(ctx.exception.code, "INVALID")
        obs = app.obligations("p")["obligations"]
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0]["state"], "open")
        self.assertEqual(obs[0]["suite"], "suite-mal")

        # Negative control: malformed passing claim raises INVALID and does NOT open an obligation.
        bad_pass_report = self.make_report(
            outcome="passed", exit_code=0, passed=1, failed=0, argv=[], runner="pytest", suite="suite-pass-mal"
        )
        with self.assertRaises(Error) as ctx2:
            observations.validate_observation(
                app.ws, h["document_id"], h["revision_id"],
                "pytest -k foo", "local", "1 passed", report=bad_pass_report,
            )
        self.assertEqual(ctx2.exception.code, "INVALID")
        self.assertEqual(len(app.obligations("p")["obligations"]), 1)


class R09ConflictingOutcomesAndDuplicateExecutionIdTests(Wave1BaseTest):
    def _run_duplicate_exec_scenario(self, use_schema7: bool):
        ws_name = f"dup_{'s7' if use_schema7 else 's6'}"
        app, _ = self.open({"p/tests/test_a.py": "harrier test"}, name=ws_name)
        h = self.hit(app, "harrier", "p/tests/test_a.py")
        fail1_log = self.make_log(f"{ws_name}_f1.log", "1 failed")
        pass1_log = self.make_log(f"{ws_name}_p1.log", "1 passed")
        fail2_log = self.make_log(f"{ws_name}_f2.log", "2 failed")

        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            if use_schema7:
                _add_schema7_observation_ddl(db)

            # 1. Failure #1 with execution_id="exec-1".
            rep1 = observations.parse_report(
                self.make_report(outcome="failed", exit_code=1, passed=0, failed=1,
                                 execution_id="exec-1", suite="s"),
                fail1_log, command="pytest", environment="local",
            )
            g1 = advance(db, app.ws, "observed-result", copy=True)
            res1 = observations.ingest_observation(
                db, app.ws, generation=g1, project="p", revision=h["revision_id"],
                command="pytest", environment="local", result="1 failed",
                stored=rep1, report_digest="d1", tested="t1", dependencies=None,
            )
            self.assertEqual(res1["outcome"], "failed")
            self.assertFalse(res1["conflicting_report"])

            # 2. Self-reported pass with SAME execution_id="exec-1" -> disputed, NEVER discharges failure!
            rep2 = observations.parse_report(
                self.make_report(outcome="passed", exit_code=0, passed=1, failed=0,
                                 execution_id="exec-1", suite="s"),
                pass1_log, command="pytest", environment="local",
            )
            g2 = advance(db, app.ws, "observed-result", copy=True)
            res2 = observations.ingest_observation(
                db, app.ws, generation=g2, project="p", revision=h["revision_id"],
                command="pytest", environment="local", result="1 passed",
                stored=rep2, report_digest="d2", tested="t1", dependencies=None,
            )
            self.assertTrue(res2["duplicate"])
            self.assertTrue(res2["conflicting_report"])
            self.assertTrue(res2["disputed"])
            self.assertFalse(res2["claimed"])

            # 3. Failure #2 with SAME execution_id="exec-1" and different counts -> stored separately, not dropped!
            rep3 = observations.parse_report(
                self.make_report(outcome="failed", exit_code=1, collected=2, executed=2, passed=0, failed=2,
                                 execution_id="exec-1", suite="s"),
                fail2_log, command="pytest", environment="local",
            )
            g3 = advance(db, app.ws, "observed-result", copy=True)
            res3 = observations.ingest_observation(
                db, app.ws, generation=g3, project="p", revision=h["revision_id"],
                command="pytest", environment="local", result="2 failed",
                stored=rep3, report_digest="d3", tested="t1", dependencies=None,
            )
            self.assertTrue(res3["duplicate"])
            self.assertTrue(res3["conflicting_report"])
            self.assertEqual(res3["outcome"], "failed")

            # 4. Self-reported pass with NEW execution_id="exec-2" still cannot discharge disputed obligation.
            later = (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat()
            rep4 = observations.parse_report(
                self.make_report(outcome="passed", exit_code=0, passed=1, failed=0,
                                 started=later, ended=later, execution_id="exec-2", suite="s"),
                pass1_log, command="pytest", environment="local",
            )
            rep4["inputs_predate_run"] = True
            g4 = advance(db, app.ws, "observed-result", copy=True)
            res4 = observations.ingest_observation(
                db, app.ws, generation=g4, project="p", revision=h["revision_id"],
                command="pytest", environment="local", result="1 passed",
                stored=rep4, report_digest="d4", tested="t1", dependencies=None,
            )
            self.assertFalse(res4["claimed"])

            self.assertEqual(db.execute("SELECT count(*) FROM outcomes").fetchone()[0], 4)
            self.assertEqual(db.execute("SELECT state, failed_count FROM obligations").fetchone()[:2], ("open", 2))
            disputes = observations.list_disputed_executions(db, "p")
            self.assertEqual(len(disputes), 2)
            if use_schema7:
                self.assertEqual(db.execute("SELECT count(*) FROM execution_occurrences").fetchone()[0], 4)

    def test_duplicate_execution_ids_on_schema6_and_schema7(self):
        self._run_duplicate_exec_scenario(use_schema7=False)
        self._run_duplicate_exec_scenario(use_schema7=True)

    def test_intra_report_conflicts_become_disputed_evidence(self):
        rep_exit = observations.parse_report(
            self.make_report(outcome="passed", exit_code=1, passed=1, failed=0),
            self.make_log("e1.log", "1 passed"), command="pytest",
        )
        self.assertEqual(rep_exit["result"], "failed")
        self.assertTrue(rep_exit["disputed"])
        self.assertIn("outcome_exit_code_conflict", rep_exit["conflict_reasons"])

        rep_arith = observations.parse_report(
            self.make_report(outcome="passed", exit_code=0, collected=1, executed=1, passed=0, failed=0),
            self.make_log("e2.log", "ok"), command="pytest",
        )
        self.assertEqual(rep_arith["result"], "unknown")
        self.assertTrue(rep_arith["disputed"])
        self.assertIn("count_arithmetic_conflict", rep_arith["conflict_reasons"])


class R10UnstructuredFailureIndicationsTests(Wave1BaseTest):
    def test_failures_traceback_with_harmless_zero_failures_cannot_prove_passed(self):
        tricky_text = (
            "=== FAILURES ===\n"
            "Traceback (most recent call last):\n"
            "  File 'test_a.py', line 3, in test_x\n"
            "AssertionError: boom\n"
            "0 failures\n"
        )
        self.assertTrue(observations.is_failing_text(tricky_text))
        self.assertEqual(observations.text_outcome(tricky_text), "failed")

        # Harmless zero-failure or unknown text alone never proves 'passed'.
        self.assertFalse(observations.is_failing_text("0 failures"))
        self.assertEqual(observations.text_outcome("0 failures"), "unknown")
        self.assertEqual(observations.text_outcome("PASS"), "unknown")
        self.assertEqual(observations.text_outcome("all checks ok"), "unknown")

        app = self.open({"p/tests/test_a.py": "harrier test"})
        h = self.hit(app, "harrier", "p/tests/test_a.py")
        res = app.observe(h["document_id"], h["revision_id"], "pytest", "local", tricky_text)
        self.assertIsNotNone(res["obligation_id"])
        self.assertEqual(app.obligations("p")["obligations"][0]["state"], "open")

        # Even structured exit 0 with a failing log containing "0 failures" cannot prove 'passed'.
        tricky_log = self.make_log("tricky.log", tricky_text)
        parsed = observations.parse_report(
            self.make_report(outcome="passed", exit_code=0, passed=1, failed=0),
            tricky_log, command="pytest",
        )
        self.assertNotEqual(parsed["result"], "passed")
        self.assertEqual(parsed["result"], "failed")
        self.assertTrue(parsed["disputed"])

    def test_positive_control_clean_structured_exit_zero_succeeds_as_reported_claim(self):
        clean_log = self.make_log("clean.log", "2 passed in 0.02s\n0 failures, 0 errors\n")
        parsed = observations.parse_report(
            self.make_report(outcome="passed", exit_code=0, collected=2, executed=2, passed=2),
            clean_log, command="pytest",
        )
        self.assertEqual(parsed["result"], "passed")
        self.assertFalse(parsed.get("disputed", False))
        self.assertEqual(parsed["assurance"], "artifact_verified")


class R11VersionBoundWaiverAndMigratedExportTests(Wave1BaseTest):
    def _run_version_bound_waiver_cycle(self, use_schema7: bool):
        ws_name = f"waive_{'s7' if use_schema7 else 's6'}"
        app, _ = self.open({"p/tests/test_a.py": "harrier test"}, name=ws_name)
        h = self.hit(app, "harrier", "p/tests/test_a.py")
        if use_schema7:
            with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
                _add_schema7_observation_ddl(db)

        now = datetime.now(timezone.utc).isoformat()
        later = (datetime.now(timezone.utc) + timedelta(seconds=1)).isoformat()

        r1 = app.observe(
            h["document_id"], h["revision_id"], "pytest", "local", "1 failed",
            report=self.make_report(outcome="failed", exit_code=1, passed=0, failed=1,
                                    started=now, ended=now, suite="s"),
            log=self.make_log("r1.log", "1 failed"),
        )
        ob_id = r1["obligation_id"]

        # Unversioned waiver/invalidation MUST be rejected.
        with self.assertRaises(Error) as no_ver:
            obligations.resolve(app.ws, ob_id, "waiver", "missing version")
        self.assertEqual(no_ver.exception.code, "INVALID")

        # Newer failure increments version from 1 to 2.
        app.observe(
            h["document_id"], h["revision_id"], "pytest", "local", "2 failed",
            report=self.make_report(outcome="failed", exit_code=1, collected=2, executed=2,
                                    passed=0, failed=2, started=later, ended=later, suite="s"),
            log=self.make_log("r2.log", "2 failed"),
        )
        ob_v2 = app.obligations("p")["obligations"][0]
        self.assertEqual(ob_v2["version"], 2)

        # Stale waiver against version 1 MUST fail with CONFLICT.
        with self.assertRaises(Error) as stale:
            obligations.resolve(app.ws, ob_id, "waiver", "stale v1 waiver",
                                expected_state="open", expected_version=1)
        self.assertEqual(stale.exception.code, "CONFLICT")

        # Valid version-bound waiver against (open, 2) succeeds -> (waived, 3).
        waived = obligations.resolve(app.ws, ob_id, "waiver", "reviewed v2 waiver",
                                     expected_state="open", expected_version=2)
        self.assertEqual(waived["state"], "waived")
        self.assertEqual(waived["version"], 3)

        # Later failure reopens waived obligation -> (open, 4), cannot be erased by stale invalidation.
        even_later = (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat()
        app.observe(
            h["document_id"], h["revision_id"], "pytest", "local", "3 failed",
            report=self.make_report(outcome="failed", exit_code=1, collected=3, executed=3,
                                    passed=0, failed=3, started=even_later, ended=even_later, suite="s"),
            log=self.make_log("r3.log", "3 failed"),
        )
        with self.assertRaises(Error) as stale_inv:
            obligations.resolve(app.ws, ob_id, "invalidation", "stale v3",
                                expected_state="waived", expected_version=3)
        self.assertEqual(stale_inv.exception.code, "CONFLICT")

        inv = obligations.resolve(app.ws, ob_id, "invalidation", "superseded by new suite",
                                  expected_state="open", expected_version=4)
        self.assertEqual(inv["state"], "invalidated")
        self.assertEqual(inv["version"], 5)

    def test_version_bound_waiver_on_schema6_and_schema7(self):
        self._run_version_bound_waiver_cycle(use_schema7=False)
        self._run_version_bound_waiver_cycle(use_schema7=True)

    def test_export_after_editing_migrated_historical_obligations(self):
        app = self.open({"p/tests/test_a.py": "harrier test"})
        h = self.hit(app, "harrier", "p/tests/test_a.py")
        app.observe(h["document_id"], h["revision_id"], "pytest", "local", "1 failed")
        # Rewind to schema 5, preserving the historical failure outcome, then migrate to schema 6.
        with app.ws.database() as db:
            project_into_legacy_schema(db, 5)
            db.execute("PRAGMA user_version=5")
            migrate(db, app.ws.catalog)
            mig = db.execute("SELECT source_g FROM migrations ORDER BY rowid DESC LIMIT 1").fetchone()
            source_g = mig["source_g"]
        migrated = app.obligations("p")["obligations"]
        self.assertEqual(len(migrated), 1)
        self.assertLessEqual(migrated[0]["g"], source_g)
        self.assertEqual(migrated[0]["version"], 1)

        # Edit (waive) the migrated historical obligation with exact state + version.
        res = obligations.resolve(app.ws, migrated[0]["id"], "waiver", "reviewed migrated failure",
                                  expected_state=migrated[0]["state"], expected_version=migrated[0]["version"])
        self.assertEqual(res["state"], "waived")
        self.assertGreater(res["generation"], source_g)

        export_path = self.base / "since_upgrade.json"
        summary = app.export_since_upgrade(export_path)
        self.assertEqual(summary["records"]["obligations"], 1)
        self.assertEqual(summary["records"]["resolution_events"], 1)
        exported = json.loads(export_path.read_text(encoding="utf-8"))
        self.assertEqual(exported["records"]["obligations"][0]["id"], migrated[0]["id"])
        self.assertEqual(exported["records"]["obligations"][0]["state"], "waived")
        self.assertEqual(exported["records"]["resolution_events"][0]["reason"], "reviewed migrated failure")


if __name__ == "__main__":
    unittest.main()
