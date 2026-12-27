"""Wave 1 integration tests across api, cli, mcp, context, eligibility, records, views, and schema 7."""
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fixture_schema import project_into_legacy_schema

from librarian import cli, obligations, observations, store
from librarian.adapter import connect
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for
from librarian.records import handoff
from librarian.server import tools_for


class Wave1IntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp_root = "/private/tmp" if Path("/private/tmp").is_dir() else "/tmp"
        self.temp = tempfile.TemporaryDirectory(prefix="nexus-w1-int-", dir=tmp_root)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir()
        self.home = self.base / "state"
        self.env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def put(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def open_app(self, files: dict[str, str], **policy) -> Librarian:
        for rel, text in files.items():
            self.put(rel, text)
        store.init(self.root, "demo", policy_for(**policy))
        app = Librarian("demo")
        app.scan(True)
        return app

    def hit(self, app: Librarian, term: str, path: str | None = None) -> dict:
        return next(h for h in app.search(term)["hits"] if path in (None, h["path"]))

    def run_cli(self, *argv: str) -> tuple[int, dict]:
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main([*argv, "--workspace", "demo", "--json"])
        return code, json.loads(buf.getvalue())

    def test_schema6_to_7_migration_rollback_and_post_upgrade_export(self):
        app = self.open_app({"p/a.md": "harrier alpha", "p/tests/test_a.py": "harrier test"})
        h_test = self.hit(app, "harrier test", "p/tests/test_a.py")
        pkt = app.context("harrier", "current_state", 8192, project="p")
        with app.ws.database() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], store.SCHEMA)
            project_into_legacy_schema(db, 6)
            with patch("librarian.upgrade.record_migration", side_effect=RuntimeError("boom")):
                with self.assertRaisesRegex(RuntimeError, "boom"):
                    store.migrate(db, app.ws.catalog)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 6)
            store.migrate(db, app.ws.catalog)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], store.SCHEMA)
            self.assertEqual(db.execute("SELECT expiry FROM packets WHERE id=?", (pkt["packet_id"],)).fetchone()[0], 0)
            mig = db.execute("SELECT from_version, to_version FROM migrations WHERE to_version=7").fetchone()
            self.assertEqual((mig["from_version"], mig["to_version"]), (6, 7))
            # Verify append-only triggers on execution_occurrences and new edge indexes.
            idxs = {r[1] for r in db.execute("PRAGMA index_list(edges)")}
            self.assertTrue({"edge_active", "edge_subject_active", "edge_target_active"} <= idxs)

        now = datetime.now(timezone.utc).isoformat()
        log = self.base / "run.log"
        log.write_text("1 failed", encoding="utf-8")
        rep_fail = {"outcome": "failed", "exit_code": 1, "runner": "pytest", "argv": ["pytest"],
                    "started": now, "ended": now, "collected": 1, "executed": 1,
                    "passed": 0, "failed": 1, "errors": 0, "skipped": 0,
                    "suite": "s", "execution_id": "dup-1", "attested": True}
        r1 = app.observe(h_test["document_id"], h_test["revision_id"], "pytest", "local", "1 failed",
                         report=rep_fail, log=str(log))
        log2 = self.base / "run2.log"
        log2.write_text("1 passed", encoding="utf-8")
        rep_pass = dict(rep_fail, outcome="passed", exit_code=0, passed=1, failed=0)
        r2 = app.observe(h_test["document_id"], h_test["revision_id"], "pytest", "local", "1 passed",
                         report=rep_pass, log=str(log2))
        self.assertTrue(r2["duplicate"])
        self.assertTrue(r2["conflicting_report"])
        self.assertTrue(r2["disputed"])
        with app.ws.database() as db:
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("UPDATE execution_occurrences SET result='passed'")
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("DELETE FROM execution_occurrences")

        out_path = self.base / "since_v7.json"
        exp = app.export_since_upgrade(out_path)
        self.assertEqual(exp["records"]["execution_occurrences"], 2)
        self.assertEqual(exp["records"]["obligations"], 1)

    def test_wired_insufficient_budget_retryable_and_incomplete_inventory(self):
        app = self.open_app({"p/a.md": "harrier alpha", "p/b.md": "harrier beta"})
        handoff(app.ws, {
            "project": "p", "goal": "harrier task", "next": "run step",
            "refs": ["p/a.md"], "status": "blocked", "blocker": "B" * 1100,
        }, "k-big-blocker")
        app.grant_project("p", "default", reason="test")

        # Insufficient budget raises INVALID with reason + minimum_required in API, CLI, and MCP.
        with self.assertRaises(Error) as caught:
            app.context("resume p", "continuation", 1024, project="p")
        self.assertEqual(caught.exception.code, "INVALID")
        self.assertFalse(caught.exception.retryable)
        self.assertEqual(caught.exception.details.get("reason"), "insufficient_budget")
        self.assertGreater(caught.exception.details.get("minimum_required", 0), 1024)

        code, env = self.run_cli("context", "--task", "resume p", "--recipe", "continuation",
                                 "--budget", "1024", "--project", "p")
        self.assertEqual(code, 2)
        self.assertEqual(env["error"]["code"], "INVALID")
        self.assertFalse(env["error"]["retryable"])
        self.assertEqual(env["error"]["reason"], "insufficient_budget")
        self.assertGreater(env["error"]["minimum_required"], 1024)

        async def check_mcp_budget():
            async with connect("demo") as client:
                res = await client.session.call_tool("build_context", {
                    "workspace_id": "demo", "task": "resume p", "recipe": "continuation",
                    "budget": 1024, "project": "p",
                })
                return res
        mcp_res = asyncio.run(check_mcp_budget())
        self.assertTrue(mcp_res.isError)
        self.assertEqual(mcp_res.structuredContent["code"], "INVALID")
        self.assertFalse(mcp_res.structuredContent["retryable"])
        self.assertEqual(mcp_res.structuredContent["reason"], "insufficient_budget")
        self.assertGreater(mcp_res.structuredContent["minimum_required"], 1024)

        # Incomplete "unknown" inventory must NOT be overwritten to selected_content_verified.
        with patch("librarian.context.inventory", return_value={"level": "unknown", "incomplete": True, "reason": "rehash_budget_exceeded"}):
            pkt = app.context("harrier", "current_state", 8192, project="p")
        self.assertEqual(pkt["inventory"]["level"], "unknown")
        self.assertTrue(pkt["inventory"]["incomplete"])
        self.assertIn("inventory_incomplete", pkt["gaps"])
        self.assertEqual(pkt["authorization"], "not_evaluated")

    def test_wired_related_linked_hits_views_and_governing_chunk_truncation(self):
        chunks_55 = "\n\n".join(f"# S{i}\nharrier section {i}" for i in range(55))
        app = self.open_app({
            "p/spec.md": "harrier specification anchor",
            "p/impl.md": "kestrel implementation detail",
            "p/revoked_ref.md": "harrier revoked neighbor",
            "p/gov55.md": chunks_55,
            "p/old.md": "harrier obsolete wording",
            "p/new.md": "harrier replacement wording",
        })
        spec = self.hit(app, "specification", "p/spec.md")
        impl = self.hit(app, "implementation", "p/impl.md")
        revoked_ref = self.hit(app, "revoked neighbor", "p/revoked_ref.md")
        gov55 = self.hit(app, "section 0", "p/gov55.md")
        old_h = self.hit(app, "obsolete wording", "p/old.md")
        new_h = self.hit(app, "replacement wording", "p/new.md")

        # Relate: impl implements spec (inverse traversal), spec references revoked_ref (then revoked), new supersedes old.
        app.relate(impl["revision_id"], spec["revision_id"], "implements", "impl covers spec")
        e_rev = app.relate(spec["revision_id"], revoked_ref["revision_id"], "references", "wrong link")
        app.revoke_link(e_rev["relationship_id"], "bad link")
        app.relate(new_h["revision_id"], old_h["revision_id"], "supersedes", "v2 replaces v1")

        # Add unreviewed obsolete twin copy in p/specs/twin.md.
        self.put("p/specs/twin.md", "harrier obsolete wording")
        app.scan(True)
        twin_h = self.hit(app, "obsolete wording", "p/specs/twin.md")

        # Related API & MCP exclude revoked_ref, include inbound impl, and flag twin on exact_copy.
        rel = app.related(spec["document_id"])["related"]
        rel_paths = [r["path"] for r in rel]
        self.assertIn("p/impl.md", rel_paths)
        self.assertNotIn("p/revoked_ref.md", rel_paths)

        rel_old = app.related(old_h["document_id"])["related"]
        twin_entry = next(r for r in rel_old if r["path"] == "p/specs/twin.md")
        self.assertTrue(twin_entry["requires_review"])
        self.assertEqual(twin_entry["content_matches_superseded_revision"]["path"], "p/old.md")

        # Context linked_hits includes inbound impl and excludes revoked_ref.
        ctx = app.context("specification anchor", "current_state", 8192, project="p")
        ctx_paths = [e.get("path") for e in ctx["evidence"] if e["source_type"] == "file"]
        self.assertIn("p/impl.md", ctx_paths)
        self.assertNotIn("p/revoked_ref.md", ctx_paths)
        self.assertEqual(ctx["authorization"], "not_evaluated")

        # Views logical_map & map pages expose requires_review for unreviewed twin.
        lmap = app.project_map()
        twin_map = next(e for e in lmap["entries"] if e["path"] == "p/specs/twin.md")
        self.assertTrue(twin_map["requires_review"])
        self.assertEqual(twin_map["content_matches_superseded_revision"]["path"], "p/old.md")

        # >50 chunks in governing doc prevents catalog_validated.
        app.review(gov55["document_id"], gov55["revision_id"], "approved", "approved long gov")
        t_long = handoff(app.ws, {
            "project": "p", "goal": "long gov", "next": "ship long",
            "task_id": "t-long", "refs": ["p/gov55.md"], "governed_by": ["p/gov55.md"],
        }, "k-long")
        chk_long = app.check_task("p", "t-long", t_long["event_id"])
        self.assertEqual(chk_long["eligibility"], "requires_review")
        self.assertIn("governing_claim_check_truncated", chk_long["reasons"])
        self.assertFalse(chk_long["validated"])
        self.assertTrue(chk_long["next_withheld"])

        # Candidate next_slot_state sets coverage["next"] == "candidate" (not "satisfied").
        t_cand = handoff(app.ws, {
            "project": "p", "goal": "cand task", "next": "do cand",
            "task_id": "t-cand", "refs": ["p/spec.md"],
        }, "k-cand")
        cand_pkt = app.context("resume t-cand", "continuation", 8192, project="p")
        self.assertEqual(cand_pkt["coverage"]["next"], "candidate")
        self.assertFalse(cand_pkt["task"]["validated"])
        self.assertEqual(cand_pkt["task"]["authorization"], "not_evaluated")

        # Positive control: single <=50 chunk approved gov sets coverage["next"] == "satisfied".
        app.review(spec["document_id"], spec["revision_id"], "approved", "approved spec")
        handoff(app.ws, {
            "project": "p", "goal": "val task", "next": "do val",
            "task_id": "t-val", "refs": ["p/spec.md"], "governed_by": ["p/spec.md"],
        }, "k-val")
        val_pkt = app.context("resume t-val", "continuation", 8192, project="p")
        self.assertEqual(val_pkt["coverage"]["next"], "satisfied")
        self.assertTrue(val_pkt["task"]["validated"])

        # Default MCP server remains strictly read-only.
        default_tools = set(tools_for(False))
        for forbidden in ("waive", "invalidate", "review", "relate", "handoff", "observe", "propose_reorganization"):
            self.assertNotIn(forbidden, default_tools)

    def test_wired_observe_malformed_failure_and_versioned_waive_cli(self):
        app = self.open_app({"p/tests/test_a.py": "harrier test"})
        ht = self.hit(app, "harrier", "p/tests/test_a.py")
        now = datetime.now(timezone.utc).isoformat()
        log = self.base / "fail.log"
        log.write_text("FAILURES\nAssertionError: bad\n0 failures in other check\n", encoding="utf-8")

        # Malformed claim (wrong argv) with failure signal preserves obligation before raising INVALID.
        bad_report = {
            "outcome": "failed", "exit_code": 1, "runner": "pytest", "argv": ["echo", "nope"],
            "started": now, "ended": now, "collected": 1, "executed": 1,
            "passed": 0, "failed": 1, "errors": 0, "skipped": 0, "suite": "unit", "attested": False,
        }
        with self.assertRaises(Error) as err:
            app.observe(ht["document_id"], ht["revision_id"], "pytest", "local", "1 failed",
                        report=bad_report, log=str(log))
        self.assertEqual(err.exception.code, "INVALID")
        obs = app.obligations("p")["obligations"]
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0]["state"], "open")

        # Stale version waiver via CLI fails with CONFLICT (exit 5), exact version succeeds (exit 0).
        bad_code, _ = self.run_cli("waive", obs[0]["id"], "--reason", "stale",
                                   "--expected-state", "open", "--expected-version", "99")
        self.assertEqual(bad_code, 5)
        ok_code, _ = self.run_cli("waive", obs[0]["id"], "--reason", "checked",
                                  "--expected-state", "open", "--expected-version", str(obs[0]["version"]))
        self.assertEqual(ok_code, 0)

        # Unstructured text with FAILURES + "0 failures" records failing outcome, never "passed".
        res_unstruct = app.observe(ht["document_id"], ht["revision_id"], "pytest", "local",
                                   "FAILURES: 1 error (other: 0 failures)")
        self.assertEqual(res_unstruct["outcome"], "failed")


if __name__ == "__main__":
    unittest.main()
