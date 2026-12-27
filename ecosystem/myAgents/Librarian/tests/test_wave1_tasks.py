"""Wave 1 scoped tests for R02 (task creation & blocked invariants) and R03 (reasons, replay, concurrency, imported uncertainty)."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import librarian
from librarian import tasks
from librarian.api import Librarian
from librarian.common import Error, digest, packed, uid, utc
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import init, migrate
try:
    from tests.fixture_schema import TO_SCHEMA_5, project_into_legacy_schema
except ImportError:
    from fixture_schema import TO_SCHEMA_5, project_into_legacy_schema

CAND_ROOT = Path(__file__).resolve().parents[1]


class Wave1TaskTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="/tmp", prefix="nexus-wave1-tasks-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir(parents=True)
        self.home = self.base / "state"
        self.home.mkdir(mode=0o700, parents=True)
        env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def put(self, rel_path: str, text: str) -> Path:
        path = self.root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def open_ws(self, files=None) -> Librarian:
        for rel, body in (files or {"p/plan.md": "harrier task plan"}).items():
            self.put(rel, body)
        init(self.root, "demo", policy_for())
        app = Librarian("demo")
        app.scan(True)
        return app

    def assert_error(self, code: str, fn, *args, **kwargs):
        with self.assertRaises(Error) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def test_librarian_resolves_inside_candidate(self):
        resolved = Path(librarian.__file__).resolve()
        self.assertTrue(resolved.is_relative_to(CAND_ROOT / "librarian"), str(resolved))

    # --- R02: Task creation & blocked invariants ---

    def test_r02_positive_open_and_blocked_creation_invariants(self):
        app = self.open_ws()

        # Positive control 1: valid open task
        open_res = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "ship open feature",
                "next": "run integration suite",
                "refs": ["p/plan.md"],
                "status": "open",
            },
            "k-open",
        )
        self.assertEqual(open_res["recorded_as"], "create")
        self.assertEqual(open_res["status"], "open")
        self.assertFalse(open_res["next_withheld"])
        self.assertNotIn("blocker", open_res)

        pkt_open = app.context(f"resume {open_res['task_id']}", "continuation", 8192, project="p")
        self.assertEqual(pkt_open["task"]["eligibility"], "candidate")
        self.assertEqual(
            [e["quote"] for e in pkt_open["evidence"] if e.get("field") == "next"],
            ["run integration suite"],
        )

        # Positive control 2: valid blocked task with explicit blocker
        blocked_res = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "deploy release",
                "next": "deploy to prod",
                "refs": ["p/plan.md"],
                "status": "blocked",
                "blocker": "waiting on security signoff",
            },
            "k-blocked",
        )
        self.assertEqual(blocked_res["recorded_as"], "create")
        self.assertEqual(blocked_res["status"], "blocked")
        self.assertEqual(blocked_res["blocker"], "waiting on security signoff")
        self.assertTrue(blocked_res["next_withheld"])
        self.assertNotIn("next", blocked_res)

        chk = app.check_task("p", blocked_res["task_id"], blocked_res["event_id"])
        self.assertEqual(chk["eligibility"], "blocked")
        self.assertEqual(chk["reasons"], ["task_is_blocked"])
        self.assertEqual(chk["authorization"], "not_evaluated")

        pkt_blocked = app.context(f"resume {blocked_res['task_id']}", "continuation", 8192, project="p")
        self.assertEqual(pkt_blocked["task"]["eligibility"], "blocked")
        self.assertIn("task_blocked", pkt_blocked["gaps"])
        self.assertEqual(
            [e["quote"] for e in pkt_blocked["evidence"] if e.get("field") == "next"],
            [],
        )
        self.assertEqual(
            [e["quote"] for e in pkt_blocked["evidence"] if e.get("slot") == "blockers"],
            ["waiting on security signoff"],
        )

        view_text = Path(app.map()["index"]).read_text(encoding="utf-8")
        self.assertIn("Next action withheld", view_text)
        self.assertIn("waiting on security signoff", view_text)
        self.assertNotIn("deploy to prod", view_text)

        with app.ws.database() as db:
            head_row, head_data = tasks.heads(db, app.status()["generation"])[("p", blocked_res["task_id"])]
            summary = tasks.present(head_row, head_data)
            self.assertEqual(summary["status"], "blocked")
            self.assertEqual(summary["blocker"], "waiting on security signoff")
            self.assertIsNone(summary["next"])
            self.assertTrue(summary["next_withheld"])

    def test_r02_negative_rejects_blocked_without_blocker_and_invalid_payloads(self):
        app = self.open_ws()

        # Missing, empty, and whitespace-only blockers must be rejected on creation
        for idx, extra in enumerate(
            [
                {},
                {"blocker": None},
                {"blocker": ""},
                {"blocker": "   \t\n  "},
                {"event": "create"},
                {"event": "create", "blocker": "   "},
            ]
        ):
            payload = {
                "project": "p",
                "goal": f"blocked-bad-{idx}",
                "next": "deploy anyway",
                "refs": ["p/plan.md"],
                "status": "blocked",
                **extra,
            }
            self.assert_error("INVALID", handoff, app.ws, payload, f"k-bad-block-{idx}")

        # Invalid status and event fields
        self.assert_error(
            "INVALID",
            handoff,
            app.ws,
            {"project": "p", "goal": "g1", "next": "n1", "refs": ["p/plan.md"], "status": "bogus"},
            "k-bad-status",
        )
        self.assert_error(
            "INVALID",
            handoff,
            app.ws,
            {"project": "p", "goal": "g2", "next": "n2", "refs": ["p/plan.md"], "event": "bogus"},
            "k-bad-event",
        )
        self.assert_error(
            "INVALID",
            handoff,
            app.ws,
            {
                "project": "p",
                "goal": "g3",
                "next": "n3",
                "refs": ["p/plan.md"],
                "event": "create",
                "expected_event": "nonexistent",
            },
            "k-create-expected",
        )
        self.assert_error(
            "CONFLICT",
            handoff,
            app.ws,
            {
                "project": "p",
                "goal": "g4",
                "next": "n4",
                "refs": ["p/plan.md"],
                "event": "block",
                "blocker": "b",
            },
            "k-block-missing-task",
        )

        # Direct tasks.apply validation also rejects whitespace blocker / invalid status / missing task_id
        with app.ws.database() as db:
            self.assert_error(
                "INVALID",
                tasks.apply,
                db,
                {"project": "p", "goal": "direct", "next": "n", "status": "blocked", "blocker": "   "},
                "h-direct-1",
                1,
                "tester",
                utc(),
            )
            self.assert_error(
                "INVALID",
                tasks.apply,
                db,
                {"project": "p", "goal": "direct", "next": "n", "status": "invalid"},
                "h-direct-2",
                1,
                "tester",
                utc(),
            )
            self.assert_error(
                "INVALID",
                tasks.apply,
                db,
                {"project": "p", "goal": "direct", "next": "n", "expected_event": "e1"},
                "h-direct-3",
                1,
                "tester",
                utc(),
            )

        # Transitioning open -> blocked without blocker / whitespace blocker fails
        created = handoff(
            app.ws,
            {"project": "p", "goal": "trans-test", "next": "step 1", "refs": ["p/plan.md"]},
            "k-trans-open",
        )
        for idx, extra in enumerate(
            [
                {"event": "block"},
                {"event": "block", "blocker": "   "},
                {"status": "blocked"},
                {"status": "blocked", "blocker": "\t\n"},
                {"event": "block", "status": "open", "blocker": "b"},
                {"event": "update", "status": "blocked", "blocker": "b"},
                {"event": "note", "status": "done"},
            ]
        ):
            self.assert_error(
                "INVALID",
                handoff,
                app.ws,
                {
                    "project": "p",
                    "goal": "trans-test",
                    "next": "step 1",
                    "refs": ["p/plan.md"],
                    "task_id": created["task_id"],
                    "expected_event": created["event_id"],
                    **extra,
                },
                f"k-bad-trans-{idx}",
            )

        # Updating a blocked task cannot change `next` or drop `blocker`, while keeping both succeeds
        blk = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "trans-test",
                "next": "step 1",
                "refs": ["p/plan.md"],
                "task_id": created["task_id"],
                "expected_event": created["event_id"],
                "event": "block",
                "blocker": "waiting on db",
            },
            "k-block-ok",
        )
        self.assert_error(
            "CONFLICT",
            handoff,
            app.ws,
            {
                "project": "p",
                "goal": "trans-test",
                "next": "sneaky new step",
                "refs": ["p/plan.md"],
                "task_id": blk["task_id"],
                "expected_event": blk["event_id"],
                "event": "update",
                "blocker": "waiting on db",
            },
            "k-blocked-new-next",
        )
        self.assert_error(
            "INVALID",
            handoff,
            app.ws,
            {
                "project": "p",
                "goal": "trans-test",
                "next": "step 1",
                "refs": ["p/plan.md"],
                "task_id": blk["task_id"],
                "expected_event": blk["event_id"],
                "event": "update",
            },
            "k-blocked-drop-blocker",
        )
        kept = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "trans-test",
                "next": "step 1",
                "refs": ["p/plan.md"],
                "task_id": blk["task_id"],
                "expected_event": blk["event_id"],
                "event": "update",
                "blocker": "waiting on db (escalated)",
            },
            "k-blocked-keep-blocker",
        )
        self.assertEqual(kept["status"], "blocked")
        self.assertEqual(kept["blocker"], "waiting on db (escalated)")
        self.assertTrue(kept["next_withheld"])

        # Note on a blocked task preserves head_event, status, and blocker
        noted = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "trans-test",
                "next": "note text",
                "refs": ["p/plan.md"],
                "task_id": blk["task_id"],
                "event": "note",
            },
            "k-blocked-note",
        )
        self.assertEqual(noted["recorded_as"], "note")
        self.assertEqual(noted["head_event"], kept["event_id"])
        self.assertEqual(noted["status"], "blocked")
        self.assertEqual(noted["blocker"], "waiting on db (escalated)")
        self.assertTrue(noted["next_withheld"])

    # --- R03: Explicit reasons, replay, stale, concurrent edits, imported uncertainty ---

    def test_r03_unblock_and_reopen_require_non_empty_reason(self):
        app = self.open_ws()
        created = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "r03 reasons",
                "next": "step 1",
                "refs": ["p/plan.md"],
                "status": "blocked",
                "blocker": "blocked on fixture",
            },
            "k1",
        )
        head = created["event_id"]
        tid = created["task_id"]

        # Unblock without reason or with whitespace-only reason is rejected
        for idx, extra in enumerate(
            [
                {"event": "unblock"},
                {"event": "unblock", "reason": "   \t\n"},
                {"status": "open"},
                {"status": "open", "reason": "   "},
            ]
        ):
            self.assert_error(
                "INVALID",
                handoff,
                app.ws,
                {
                    "project": "p",
                    "goal": "r03 reasons",
                    "next": "step 2",
                    "refs": ["p/plan.md"],
                    "task_id": tid,
                    "expected_event": head,
                    **extra,
                },
                f"k-unblock-bad-{idx}",
            )
        # Head must be unchanged after rejected unblocks
        self.assertEqual(app.task_show("p", tid)["head_event"], head)

        # Positive control: unblock with explicit reason succeeds
        unblocked = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "r03 reasons",
                "next": "step 2",
                "refs": ["p/plan.md"],
                "task_id": tid,
                "expected_event": head,
                "event": "unblock",
                "reason": "fixture ready",
            },
            "k-unblock-ok",
        )
        self.assertEqual(unblocked["recorded_as"], "unblock")
        self.assertEqual(unblocked["status"], "open")
        self.assertFalse(unblocked["next_withheld"])
        pkt = app.context(f"resume {tid}", "continuation", 8192, project="p")
        self.assertEqual([e["quote"] for e in pkt["evidence"] if e.get("field") == "next"], ["step 2"])

        # Unblock on non-blocked task fails with CONFLICT
        self.assert_error(
            "CONFLICT",
            handoff,
            app.ws,
            {
                "project": "p",
                "goal": "r03 reasons",
                "next": "step 2b",
                "refs": ["p/plan.md"],
                "task_id": tid,
                "expected_event": unblocked["event_id"],
                "event": "unblock",
                "reason": "already open",
            },
            "k-unblock-open",
        )

        # Close task, then reject reopen without / whitespace-only reason
        closed = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "r03 reasons",
                "next": "done",
                "refs": ["p/plan.md"],
                "task_id": tid,
                "expected_event": unblocked["event_id"],
                "event": "complete",
            },
            "k-complete",
        )
        for idx, extra in enumerate(
            [
                {"event": "reopen"},
                {"event": "reopen", "reason": "  \n\t "},
                {"status": "open"},
                {"status": "open", "reason": "   "},
            ]
        ):
            self.assert_error(
                "INVALID",
                handoff,
                app.ws,
                {
                    "project": "p",
                    "goal": "r03 reasons",
                    "next": "step 3",
                    "refs": ["p/plan.md"],
                    "task_id": tid,
                    "expected_event": closed["event_id"],
                    **extra,
                },
                f"k-reopen-bad-{idx}",
            )

        # Positive control: reopen with explicit reason succeeds
        reopened = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "r03 reasons",
                "next": "step 3",
                "refs": ["p/plan.md"],
                "task_id": tid,
                "expected_event": closed["event_id"],
                "event": "reopen",
                "reason": "regression observed in CI",
            },
            "k-reopen-ok",
        )
        self.assertEqual(reopened["recorded_as"], "reopen")
        self.assertEqual(reopened["status"], "open")
        show = app.task_show("p", tid)
        self.assertEqual(show["events"][-1]["reason"], "regression observed in CI")

    def test_r03_replay_stale_and_concurrent_conflicts(self):
        app = self.open_ws()
        created = handoff(
            app.ws,
            {"project": "p", "goal": "concurrency", "next": "step 1", "refs": ["p/plan.md"]},
            "k-create",
        )
        tid, e1 = created["task_id"], created["event_id"]

        # Exact replay with same key & payload returns identical result and adds no duplicate event
        gen_before = app.status()["generation"]
        replayed = handoff(
            app.ws,
            {"project": "p", "goal": "concurrency", "next": "step 1", "refs": ["p/plan.md"]},
            "k-create",
        )
        self.assertEqual(replayed, created)
        self.assertEqual(app.status()["generation"], gen_before)

        # Same key with different payload -> CONFLICT
        self.assert_error(
            "CONFLICT",
            handoff,
            app.ws,
            {"project": "p", "goal": "concurrency", "next": "different", "refs": ["p/plan.md"]},
            "k-create",
        )

        # Transition e1 -> e2
        update_payload = {
            "project": "p",
            "goal": "concurrency",
            "next": "step 2",
            "refs": ["p/plan.md"],
            "task_id": tid,
            "expected_event": e1,
            "event": "update",
        }
        e2_res = handoff(app.ws, update_payload, "k-u2")
        self.assertEqual(handoff(app.ws, update_payload, "k-u2"), e2_res)

        # Stale expected_event (even with identical payload under a new key) -> CONFLICT
        self.assert_error("CONFLICT", handoff, app.ws, update_payload, "k-u2-stale-new-key")
        self.assert_error(
            "CONFLICT",
            handoff,
            app.ws,
            {
                "project": "p",
                "goal": "concurrency",
                "next": "step 3",
                "refs": ["p/plan.md"],
                "task_id": tid,
                "expected_event": e1,
                "event": "complete",
            },
            "k-stale-complete",
        )

        # Concurrent conflicting edits from two threads targeting e2_res["event_id"]
        def compete(label: str):
            try:
                res = handoff(
                    app.ws,
                    {
                        "project": "p",
                        "goal": "concurrency",
                        "next": f"branch-{label}",
                        "refs": ["p/plan.md"],
                        "task_id": tid,
                        "expected_event": e2_res["event_id"],
                        "event": "update",
                    },
                    f"k-race-{label}",
                )
                return ("ok", res["event_id"])
            except Error as err:
                return ("err", err.code)

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(compete, ("a", "b")))
        statuses = sorted(item[0] for item in outcomes)
        self.assertEqual(statuses, ["err", "ok"], outcomes)
        self.assertIn(("err", "CONFLICT"), outcomes)

        # Direct tasks.apply replay with same handoff_id is idempotent, different payload conflicts
        with app.ws.database() as db:
            row = db.execute("SELECT * FROM task_events WHERE event_id=?", (e2_res["event_id"],)).fetchone()
            same = tasks.apply(db, update_payload, row["handoff"], row["g"], "tester", row["created"])
            self.assertEqual(same["event_id"], e2_res["event_id"])
            self.assert_error(
                "CONFLICT",
                tasks.apply,
                db,
                dict(update_payload, next="mutated"),
                row["handoff"],
                row["g"],
                "tester",
                row["created"],
            )

    def test_r03_imported_uncertainty_preserved_across_transitions(self):
        app = self.open_ws()
        hit = app.search("harrier")["hits"][0]
        ref_binding = packed(
            [
                {
                    "path": hit["path"],
                    "document_id": hit["document_id"],
                    "revision_id": hit["revision_id"],
                    "sha256": hit["sha256"],
                    "governed": False,
                }
            ]
        )

        # Reconstitute schema 5 with legacy handoffs triggering:
        # 1. reopened_without_a_reason (done -> open without reason)
        # 2. new_step_while_blocked (blocked -> handoff with status=None)
        with app.ws.database() as db:
            project_into_legacy_schema(db, 5)
            gen = db.execute("SELECT current_g FROM workspace").fetchone()[0]
            legacy_rows = [
                # Task 1: done -> open (no reason) => reopened_without_a_reason
                {
                    "project": "p",
                    "goal": "legacy reopen task",
                    "next": "finish",
                    "refs": [hit["path"]],
                    "task_id": "leg-reopen",
                    "status": "done",
                },
                {
                    "project": "p",
                    "goal": "legacy reopen task",
                    "next": "retry",
                    "refs": [hit["path"]],
                    "task_id": "leg-reopen",
                    "status": "open",
                },
                # Task 2: blocked -> handoff without status => new_step_while_blocked
                {
                    "project": "p",
                    "goal": "legacy blocked task",
                    "next": "wait",
                    "refs": [hit["path"]],
                    "task_id": "leg-blocked",
                    "status": "blocked",
                    "blocker": "legacy blocker",
                },
                {
                    "project": "p",
                    "goal": "legacy blocked task",
                    "next": "new step while blocked",
                    "refs": [hit["path"]],
                    "task_id": "leg-blocked",
                },
            ]
            for payload in legacy_rows:
                hid = uid()
                db.execute(
                    "INSERT INTO handoffs(id,g,payload,refs,sha256,author,created) VALUES(?,?,?,?,?,?,?)",
                    (hid, gen, packed(payload), ref_binding, digest(packed(payload).encode()), "legacy", utc()),
                )
            migrate(db, app.ws.catalog)

        # Verify legacy task 1 has reopened_without_a_reason and keeps it across update/block/unblock
        show1 = app.task_show("p", "leg-reopen")
        chk1 = app.check_task("p", "leg-reopen", show1["head_event"])
        self.assertEqual(chk1["eligibility"], "requires_review")
        self.assertEqual(chk1["reasons"], ["reopened_without_a_reason"])

        u1 = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "legacy reopen task",
                "next": "updated next",
                "refs": [hit["path"]],
                "task_id": "leg-reopen",
                "expected_event": show1["head_event"],
                "event": "update",
            },
            "k-leg1-update",
        )
        self.assertEqual(u1["review"], "reopened_without_a_reason")
        chk1_after = app.check_task("p", "leg-reopen", u1["event_id"])
        self.assertEqual(chk1_after["eligibility"], "requires_review")
        self.assertEqual(chk1_after["reasons"], ["reopened_without_a_reason"])
        pkt1 = app.context("resume leg-reopen", "continuation", 8192, project="p")
        self.assertEqual([e["quote"] for e in pkt1["evidence"] if e.get("field") == "next"], [])

        # Verify legacy task 2 has new_step_while_blocked and STILL keeps it after explicit unblock
        show2 = app.task_show("p", "leg-blocked")
        with app.ws.database() as db:
            ev2 = db.execute("SELECT review FROM task_events WHERE event_id=?", (show2["head_event"],)).fetchone()
            self.assertEqual(ev2["review"], "new_step_while_blocked")

        u2 = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "legacy blocked task",
                "next": "step after unblock",
                "refs": [hit["path"]],
                "task_id": "leg-blocked",
                "expected_event": show2["head_event"],
                "event": "unblock",
                "reason": "blocker cleared",
            },
            "k-leg2-unblock",
        )
        self.assertEqual(u2["status"], "open")
        self.assertEqual(u2["review"], "new_step_while_blocked")
        chk2_after = app.check_task("p", "leg-blocked", u2["event_id"])
        self.assertEqual(chk2_after["eligibility"], "requires_review")
        self.assertEqual(chk2_after["reasons"], ["new_step_while_blocked"])
        pkt2 = app.context("resume leg-blocked", "continuation", 8192, project="p")
        self.assertEqual([e["quote"] for e in pkt2["evidence"] if e.get("field") == "next"], [])
        self.assertIn("next_requires_review", pkt2["gaps"])

        # Verify ambiguous_task_identity is also preserved across transitions
        d_res = handoff(
            app.ws,
            {"project": "p", "goal": "ambig goal", "next": "n1", "refs": [hit["path"]]},
            "k-ambig-derived",
        )
        e_res = handoff(
            app.ws,
            {"project": "p", "goal": "ambig goal", "next": "n2", "refs": [hit["path"]], "task_id": "explicit-ambig"},
            "k-ambig-explicit",
        )
        with app.ws.database() as db:
            tasks.flag_ambiguous(db)
            db.commit()
        u3 = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "ambig goal",
                "next": "n3",
                "refs": [hit["path"]],
                "task_id": e_res["task_id"],
                "expected_event": e_res["event_id"],
                "event": "update",
            },
            "k-ambig-update",
        )
        self.assertEqual(u3["review"], "ambiguous_task_identity")
        chk3 = app.check_task("p", e_res["task_id"], u3["event_id"])
        self.assertEqual(chk3["eligibility"], "requires_review")
        self.assertEqual(chk3["reasons"], ["ambiguous_task_identity"])
        self.assertTrue(d_res["task_id"].startswith("g-"))

        # Legacy unblocked_without_a_reason and blocked_without_a_blocker preserved across transitions
        with app.ws.database() as db:
            for tid, payloads in [
                (
                    "leg-unblock",
                    [
                        {"project": "p", "goal": "legacy unblock", "next": "wait", "refs": [hit["path"]], "task_id": "leg-unblock", "status": "blocked", "blocker": "b1"},
                        {"project": "p", "goal": "legacy unblock", "next": "go", "refs": [hit["path"]], "task_id": "leg-unblock", "status": "open"},
                    ],
                ),
                (
                    "leg-no-blocker",
                    [
                        {"project": "p", "goal": "legacy no blocker", "next": "wait", "refs": [hit["path"]], "task_id": "leg-no-blocker", "status": "blocked"},
                    ],
                ),
            ]:
                for payload in payloads:
                    hid = uid()
                    db.execute(
                        "INSERT INTO handoffs(id,g,payload,refs,sha256,author,created) VALUES(?,?,?,?,?,?,?)",
                        (hid, app.status()["generation"], packed(payload), ref_binding, digest(packed(payload).encode()), "legacy", utc()),
                    )
                    hrow = db.execute("SELECT * FROM handoffs WHERE id=?", (hid,)).fetchone()
                    tasks.import_legacy(db, hrow)
            db.commit()

        show_lu = app.task_show("p", "leg-unblock")
        lu_upd = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "legacy unblock",
                "next": "still flagged",
                "refs": [hit["path"]],
                "task_id": "leg-unblock",
                "expected_event": show_lu["head_event"],
                "event": "update",
            },
            "k-leg-unblock-upd",
        )
        self.assertEqual(lu_upd["review"], "unblocked_without_a_reason")
        self.assertEqual(app.check_task("p", "leg-unblock", lu_upd["event_id"])["reasons"], ["unblocked_without_a_reason"])

        show_lnb = app.task_show("p", "leg-no-blocker")
        lnb_unblock = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "legacy no blocker",
                "next": "now open",
                "refs": [hit["path"]],
                "task_id": "leg-no-blocker",
                "expected_event": show_lnb["head_event"],
                "event": "unblock",
                "reason": "clearing old blocker",
            },
            "k-leg-no-blocker-unblock",
        )
        self.assertEqual(lnb_unblock["review"], "blocked_without_a_blocker")
        self.assertEqual(app.check_task("p", "leg-no-blocker", lnb_unblock["event_id"])["reasons"], ["blocked_without_a_blocker"])

    def test_r02_r03_cli_exit_codes_and_abandoned_reopen(self):
        import contextlib
        import io
        from librarian import cli

        self.open_ws()

        def run_cli(payload, key):
            fpath = self.base / f"{key}.json"
            fpath.write_text(json.dumps(payload), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = cli.main(["handoff", "--file", str(fpath), "--key", key, "--workspace", "demo", "--json"])
            return code, json.loads(buf.getvalue())

        c1, r1 = run_cli(
            {"project": "p", "goal": "cli task", "next": "run", "refs": ["p/plan.md"], "status": "blocked", "blocker": "   "},
            "cli-bad-block",
        )
        self.assertEqual(c1, 2)
        self.assertEqual(r1["error"]["code"], "INVALID")

        c2, r2 = run_cli(
            {"project": "p", "goal": "cli task", "next": "run", "refs": ["p/plan.md"], "status": "blocked", "blocker": "needs approval"},
            "cli-good-block",
        )
        self.assertEqual(c2, 0)
        self.assertEqual(r2["data"]["status"], "blocked")
        self.assertEqual(r2["data"]["blocker"], "needs approval")
        self.assertTrue(r2["data"]["next_withheld"])

        tid, head = r2["data"]["task_id"], r2["data"]["event_id"]
        c3, r3 = run_cli(
            {"project": "p", "goal": "cli task", "next": "run", "refs": ["p/plan.md"], "task_id": tid, "expected_event": head, "event": "unblock", "reason": "  "},
            "cli-bad-unblock",
        )
        self.assertEqual(c3, 2)
        self.assertEqual(r3["error"]["code"], "INVALID")

        c4, r4 = run_cli(
            {"project": "p", "goal": "cli task", "next": "drop", "refs": ["p/plan.md"], "task_id": tid, "expected_event": head, "event": "abandon"},
            "cli-abandon",
        )
        self.assertEqual(c4, 0)
        self.assertEqual(r4["data"]["status"], "abandoned")

        c5, r5 = run_cli(
            {"project": "p", "goal": "cli task", "next": "revive", "refs": ["p/plan.md"], "task_id": tid, "expected_event": head, "event": "reopen", "reason": "stale head"},
            "cli-stale",
        )
        self.assertEqual(c5, 5)
        self.assertEqual(r5["error"]["code"], "CONFLICT")

        c6, r6 = run_cli(
            {"project": "p", "goal": "cli task", "next": "revive", "refs": ["p/plan.md"], "task_id": tid, "expected_event": r4["data"]["event_id"], "event": "reopen", "reason": "customer requested revival"},
            "cli-reopen",
        )
        self.assertEqual(c6, 0)
        self.assertEqual(r6["data"]["status"], "open")
        self.assertFalse(r6["data"]["next_withheld"])
