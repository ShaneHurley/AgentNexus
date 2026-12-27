import json
from pathlib import Path
import sys

TESTS_DIR = str(Path(__file__).resolve().parent)
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from test_round3 import IsolatedWorkspaceTest
from librarian import context, records
from librarian.common import Error
from librarian.privacy import record_forget_event
from librarian.scope import grant_project, revoke_project_grant
from librarian.store import transaction


class ContextCacheAndReuseRefsTests(IsolatedWorkspaceTest):
    def _resume(self, app, project="p", generation=None, task="resume p"):
        return app.context(task, "continuation", 8192, project=project, generation=generation)

    def _next_items(self, packet):
        return [e for e in packet["evidence"] if e.get("slot") == "next"]

    def test_inventory_recipes_includes_reuse(self):
        self.assertIn("reuse", context.INVENTORY_RECIPES)

    def test_supersede_invalidates_pinned_cache(self):
        self.file("p/plan.md", "harrier obsolete plan")
        self.file("p/new.md", "harrier replacement plan")
        app = self.open()
        app.scan(True)
        records.handoff(
            app.ws,
            {"project": "p", "task_id": "t1", "goal": "harrier rollout",
             "done": "drafted", "next": "old route step", "refs": ["p/plan.md"]},
            "r1",
        )
        parent = self._resume(app)
        pinned = parent["generation"]
        hits = app.search("harrier")["hits"]
        old_rev = next(h["revision_id"] for h in hits if h["path"] == "p/plan.md")
        new_rev = next(h["revision_id"] for h in hits if h["path"] == "p/new.md")
        app.relate(new_rev, old_rev, "supersedes", "reviewed")

        with self.assertRaises(Error) as cm:
            app.expand(parent["packet_id"], "harrier", 8192)
        self.assertEqual(cm.exception.code, "STALE")

        old = self._resume(app, generation=pinned)
        self.assertNotEqual(old["packet_id"], parent["packet_id"])
        self.assertTrue(old["task"]["next_withheld"])
        self.assertEqual(self._next_items(old), [])
        self.assertIn("noncurrent_generation", old["gaps"])

    def test_observe_failed_invalidates_cached_packet(self):
        self.file("p/tests/test_app.py", "def test_harrier():\n    assert True\n")
        self.file("p/src/app.py", "def harrier():\n    return 1\n")
        app = self.open()
        app.scan(True)
        records.handoff(
            app.ws,
            {"project": "p", "task_id": "t1", "goal": "harrier app",
             "done": "impl", "next": "ship it", "refs": ["p/src/app.py"]},
            "r-obs-0",
        )
        pkt1 = self._resume(app)
        hits = app.search("test_harrier")["hits"]
        test_hit = next(h for h in hits if h["path"] == "p/tests/test_app.py")
        records.observe(
            app.ws,
            test_hit["document_id"],
            test_hit["revision_id"],
            "pytest",
            "py312",
            "failed: 1 failure",
            report={
                "suite": "unit",
                "execution_id": "exec-1",
                "runner": "pytest",
                "argv": ["pytest"],
                "environment": "py312",
                "outcome": "failed",
                "exit_code": 1,
                "passed": 0,
                "failed": 1,
                "errors": 0,
                "skipped": 0,
                "executed": 1,
                "collected": 1,
                "started": "2026-01-01T00:00:00Z",
                "ended": "2026-01-01T00:00:01Z",
                "attested": False,
            },
        )
        pkt2_pinned = self._resume(app, generation=pkt1["generation"])
        self.assertNotEqual(pkt2_pinned["packet_id"], pkt1["packet_id"])
        self.assertIn("noncurrent_generation", pkt2_pinned["gaps"])
        self.assertEqual(self._next_items(pkt2_pinned), [])
        self.assertTrue(pkt2_pinned["task"]["next_withheld"])
        pkt2 = self._resume(app)
        self.assertNotEqual(pkt2["packet_id"], pkt1["packet_id"])
        self.assertIn("failing_test_result", pkt2["gaps"])
        self.assertEqual(self._next_items(pkt2), [])
        self.assertTrue(pkt2["task"]["next_withheld"])

    def test_handoff_invalidates_cached_packet_same_generation(self):
        self.file("p/plan.md", "harrier plan doc")
        app = self.open()
        app.scan(True)
        h1 = records.handoff(
            app.ws,
            {"project": "p", "task_id": "t1", "goal": "harrier plan",
             "done": "step 1", "next": "first step", "refs": ["p/plan.md"]},
            "r-h1",
        )
        pkt1 = self._resume(app)
        records.handoff(
            app.ws,
            {"project": "p", "task_id": "t1", "expected_event": h1["event_id"],
             "event": "update", "goal": "harrier plan",
             "done": "step 2", "next": "second step", "refs": ["p/plan.md"]},
            "r-h2",
        )
        pkt2_pinned = self._resume(app, generation=pkt1["generation"])
        self.assertNotEqual(pkt2_pinned["packet_id"], pkt1["packet_id"])
        self.assertIn("noncurrent_generation", pkt2_pinned["gaps"])
        self.assertTrue(pkt2_pinned["task"]["next_withheld"])
        self.assertEqual(self._next_items(pkt2_pinned), [])
        pkt2 = self._resume(app)
        self.assertNotEqual(pkt2["packet_id"], pkt1["packet_id"])
        quotes = [e.get("quote") for e in pkt2["evidence"]]
        self.assertIn("second step", quotes)
        self.assertNotIn("first step", quotes)

    def test_reuse_refs_filters_before_limit_and_reads_all_handoffs(self):
        for i in range(6):
            self.file(f"p/bad{i}.py", f"def bad{i}(): return {i}\n")
        self.file("p/a6.py", "def calculate_zeta(): return 42\n")
        self.file("p/second_handoff_ref.py", "def helper_theta(): return 99\n")
        self.file("q/other_mod.py", "def q_other(): return 7\n")
        from librarian.config import policy_for
        from librarian.store import init
        from librarian.api import Librarian
        pol = policy_for()
        pol.setdefault("privacy", {})["allow_forget"] = True
        init(self.root, "demo", pol)
        app = Librarian("demo")
        app.scan(True)

        bad_refs = [f"p/bad{i}.py" for i in range(6)]
        records.handoff(
            app.ws,
            {"project": "p", "task_id": "w1", "goal": "widget engine alpha",
             "done": "first", "next": "review",
             "refs": [*bad_refs, "p/a6.py"]},
            "w-h1",
        )
        records.handoff(
            app.ws,
            {"project": "p", "task_id": "w2", "goal": "widget engine alpha",
             "done": "second", "next": "review",
             "refs": ["p/second_handoff_ref.py"]},
            "w-h2",
        )
        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            for path in bad_refs:
                record_forget_event(db, app.ws, "p", "path", path, "ineligible", purge=False)

        packet = app.context("widget engine alpha", "reuse", 16384, project="p")
        paths = [e.get("path") for e in packet["evidence"] if e.get("source_type") == "file"]
        self.assertIn("p/a6.py", paths)
        self.assertIn("p/second_handoff_ref.py", paths)
        for path in bad_refs:
            self.assertNotIn(path, paths)
        self.assertNotIn("q/other_mod.py", paths)

    def test_reuse_refs_tolerates_denied_without_leaking_revoked_beta(self):
        self.file("alpha/core.py", "def alpha_widget(): return 1\n")
        self.file("beta/module.py", "def beta_widget(): return 2\n")
        app = self.open()
        app.scan(True)
        grant_project(app.ws, "alpha", "reader", scope="read")
        beta_grant = grant_project(app.ws, "beta", "reader", scope="read")

        beta_hit = app.search("beta_widget", project="beta")["hits"][0]
        alpha_hit = app.search("alpha_widget", project="alpha")["hits"][0]
        refs = [
            {"document_id": beta_hit["document_id"], "revision_id": beta_hit["revision_id"], "governed": False},
            {"document_id": alpha_hit["document_id"], "revision_id": alpha_hit["revision_id"], "governed": False},
        ]
        records.handoff(
            app.ws,
            {"project": "alpha", "task_id": "t-cross", "goal": "alpha widget reuse",
             "done": "done", "next": "verify", "refs": ["alpha/core.py"]},
            "cross-1",
        )
        # Inject cross-project non-governed ref directly into stored handoff refs JSON.
        with app.ws.writer(), app.ws.database() as db, transaction(db, write=True):
            db.execute("UPDATE handoffs SET refs=? WHERE g<=?", (json.dumps(refs), 999))

        revoke_project_grant(app.ws, beta_grant["grant_id"], reason="revoked beta")
        with app.ws.database() as db:
            pinned, _ = context.selected_generation(db, None)
            handoffs = context.matching_handoffs(db, pinned, ["alpha", "widget", "reuse"], "alpha", "reuse")
            added = context._mandatory_evidence_hits(
                db, app.ws, pinned, "alpha", handoffs, [], set(), True, True,
                include_reuse_refs=True, grantee="reader",
            )
            paths = [h["path"] for h in added]
            self.assertIn("alpha/core.py", paths)
            self.assertNotIn("beta/module.py", paths)
            added_ws = context._mandatory_evidence_hits(
                db, app.ws, pinned, None, handoffs, [], set(), True, True,
                include_reuse_refs=True, grantee="reader",
            )
            ws_paths = [h["path"] for h in added_ws]
            self.assertIn("alpha/core.py", ws_paths)
            self.assertNotIn("beta/module.py", ws_paths)

    def test_api_context_and_expand_accept_project_and_grantee(self):
        self.file("alpha/doc.md", "harrier alpha guide")
        self.file("beta/doc.md", "harrier beta guide")
        app = self.open()
        app.scan(True)
        grant_project(app.ws, "alpha", "alice", scope="read")

        pkt = app.context("harrier", "current_state", 8192, project="alpha", grantee="alice")
        self.assertEqual(pkt["expansion_handle"]["project"], "alpha")
        expanded = app.expand(pkt["packet_id"], "harrier", 8192, project="alpha", grantee="alice")
        self.assertEqual(expanded["parent_packet_id"], pkt["packet_id"])

        with self.assertRaises(Error) as cm:
            app.context("harrier", "current_state", 8192, project="beta", grantee="alice")
        self.assertEqual(cm.exception.code, "DENIED")

        with self.assertRaises(Error) as cm2:
            app.expand(pkt["packet_id"], "harrier", 8192, project="beta", grantee="alice")
        self.assertEqual(cm2.exception.code, "DENIED")

        with self.assertRaises(Error) as cm3:
            app.expand(pkt["packet_id"], "harrier", 8192, project="alpha", grantee="bob")
        self.assertEqual(cm3.exception.code, "DENIED")
