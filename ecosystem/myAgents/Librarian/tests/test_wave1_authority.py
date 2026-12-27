"""Wave 1 scoped verification tests for R01, R04, and R05 (authority & eligibility)."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import librarian
from librarian import authority, eligibility
from librarian.adapter import connect
from librarian.api import Librarian
from librarian.config import policy_for
from librarian.records import handoff
from librarian.store import init

CAND_ROOT = Path(__file__).resolve().parents[1]


class Wave1AuthorityTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(dir="/tmp", prefix="nexus-w1-auth-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "root"
        self.root.mkdir()
        self.home = self.base / "state"
        self.env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def put(self, rel_path: str, text: str) -> Path:
        file = self.root / rel_path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return file

    def open_app(self, files: dict[str, str], **policy) -> Librarian:
        for path, text in files.items():
            self.put(path, text)
        init(self.root, "demo", policy_for(**policy))
        app = Librarian("demo")
        app.scan(True)
        return app

    def hit(self, app: Librarian, query: str, path: str | None = None) -> dict:
        return next(h for h in app.search(query)["hits"] if path in (None, h["path"]))

    def hand(self, app: Librarian, *, project="p", goal="harrier", step="execute step",
             refs=("p/plan.md",), key="k1", **extra) -> dict:
        payload = {"project": project, "goal": goal, "next": step, "refs": list(refs), **extra}
        return handoff(app.ws, payload, key)

    def cli_json(self, *args: str) -> dict:
        proc = subprocess.run(
            [sys.executable, "-m", "librarian", *args, "--workspace", "demo", "--json"],
            cwd=CAND_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "LIBRARIAN_HOME": str(self.home), "PYTHONPATH": str(CAND_ROOT)},
            timeout=30,
        )
        self.assertIn(proc.returncode, (0, 7), f"CLI failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}")
        return json.loads(proc.stdout)["data"]

    def test_module_origin_is_candidate_not_site_packages(self):
        resolved = Path(librarian.__file__).resolve()
        self.assertTrue(resolved.is_relative_to((CAND_ROOT / "librarian").resolve()), resolved)
        self.assertNotIn("site-packages", str(resolved))

    # --- R01: Candidate vs Validated ---------------------------------------------------------

    def test_R01_candidate_visible_with_uncertainty_never_validated_or_authorized(self):
        app = self.open_app({"p/plan.md": "harrier candidate plan", "p/gov.md": "harrier governed plan"})
        cand = self.hand(app, step="run candidate step", refs=("p/plan.md",), key="k-cand")
        app.grant_project("p", "default", reason="test")

        with app.ws.database() as db:
            from librarian.store import current
            from librarian.tasks import heads
            g = current(db)
            row, data = heads(db, g)[("p", cand["task_id"])]
            summary = eligibility.decision_summary(db, app.ws, row, data, g, g)
            self.assertEqual(summary["eligibility"], "candidate")
            self.assertFalse(summary["validated"])
            self.assertEqual(summary["next_slot_state"], "candidate")
            self.assertEqual(summary["authorization"], "not_evaluated")
            self.assertEqual(eligibility.next_slot_state("candidate", summary["freshness"]), "candidate")
            self.assertFalse(eligibility.is_validated("candidate"))

        chk = app.check_task("p", cand["task_id"], cand["event_id"])
        self.assertEqual(chk["eligibility"], "candidate")
        self.assertFalse(chk["validated"])
        self.assertEqual(chk["authorization"], "not_evaluated")
        self.assertEqual(chk["reasons"], ["no_approved_governing_reference"])

        shown = app.task_show("p", cand["task_id"])
        self.assertEqual(shown["eligibility"], "candidate")
        self.assertFalse(shown["validated"])
        self.assertEqual(shown["authorization"], "not_evaluated")

        cli_chk = self.cli_json("check-task", "p", cand["task_id"], cand["event_id"])
        self.assertEqual(cli_chk["eligibility"], "candidate")
        self.assertFalse(cli_chk["validated"])
        self.assertEqual(cli_chk["authorization"], "not_evaluated")

        async def check_mcp():
            async with connect("demo") as client:
                return await client.call("check_task", project="p", task_id=cand["task_id"], event_id=cand["event_id"])

        mcp_chk = asyncio.run(check_mcp())
        self.assertEqual(mcp_chk["eligibility"], "candidate")
        self.assertFalse(mcp_chk["validated"])
        self.assertEqual(mcp_chk["authorization"], "not_evaluated")

        pkt = app.context(f"resume {cand['task_id']}", "continuation", 8192, project="p")
        self.assertEqual(pkt["task"]["eligibility"], "candidate")

        # Positive control: legitimately governed and approved step.
        gov_hit = self.hit(app, "governed", "p/gov.md")
        app.review(gov_hit["document_id"], gov_hit["revision_id"], "approved", "reviewed gov")
        val = self.hand(app, goal="validated task", step="run validated step",
                        refs=("p/gov.md",), governed_by=["p/gov.md"], key="k-val")

        with app.ws.database() as db:
            from librarian.store import current
            from librarian.tasks import heads
            g = current(db)
            row, data = heads(db, g)[("p", val["task_id"])]
            summary = eligibility.decision_summary(db, app.ws, row, data, g, g)
            self.assertEqual(summary["eligibility"], "catalog_validated")
            self.assertTrue(summary["validated"])
            self.assertEqual(summary["next_slot_state"], "satisfied")
            self.assertEqual(summary["authorization"], "not_evaluated")
            self.assertTrue(eligibility.is_validated("catalog_validated"))

        val_chk = app.check_task("p", val["task_id"], val["event_id"])
        self.assertEqual(val_chk["eligibility"], "catalog_validated")
        self.assertTrue(val_chk["validated"])
        self.assertEqual(val_chk["authorization"], "not_evaluated")
        self.assertEqual(val_chk["reasons"], [])

        val_show = app.task_show("p", val["task_id"])
        self.assertEqual(val_show["eligibility"], "catalog_validated")
        self.assertTrue(val_show["validated"])
        self.assertEqual(val_show["authorization"], "not_evaluated")

        val_pkt = app.context(f"resume {val['task_id']}", "continuation", 8192, project="p")
        self.assertEqual(val_pkt["task"]["eligibility"], "catalog_validated")
        self.assertEqual([e["quote"] for e in val_pkt["evidence"] if e.get("field") == "next"], ["run validated step"])

    # --- R04: Obsolete Twin Parity -----------------------------------------------------------

    def test_R04_unreviewed_obsolete_twin_never_promoted_and_stays_discoverable(self):
        app = self.open_app({
            "p/plan.md": "harrier obsolete plan",
            "p/other.md": "harrier replacement plan",
            "q/other_proj.md": "harrier q anchor",
        })
        old_hit = self.hit(app, "obsolete", "p/plan.md")
        new_hit = self.hit(app, "replacement", "p/other.md")
        app.relate(new_hit["revision_id"], old_hit["revision_id"], "supersedes", "v2 replaces v1")
        app.review(new_hit["document_id"], new_hit["revision_id"], "approved", "approved replacement")

        # Copy obsolete bytes under two unreviewed paths in same project (root + specs/) and one in q/.
        self.put("p/copy.md", "harrier obsolete plan")
        self.put("p/specs/copy_spec.md", "harrier obsolete plan")
        self.put("q/copy_q.md", "harrier obsolete plan")
        app.scan(True)

        # Search keeps the copy discoverable with content_matches_superseded_revision.
        search_hits = {h["path"]: h for h in app.search("obsolete")["hits"]}
        self.assertIn("p/copy.md", search_hits)
        self.assertTrue(search_hits["p/copy.md"]["content_matches_superseded_revision"]["same_project"])
        self.assertEqual(search_hits["p/copy.md"]["content_matches_superseded_revision"]["path"], "p/plan.md")

        # Shared helpers in authority.py flag both p/copy.md and p/specs/copy_spec.md, but not q/copy_q.md.
        with app.ws.database() as db:
            from librarian.store import current
            g = current(db)
            for twin_path in ("p/copy.md", "p/specs/copy_spec.md"):
                h = search_hits[twin_path]
                self.assertIsNotNone(authority.is_unreviewed_obsolete_twin(db, h["revision_id"], twin_path, g))
                assessed = authority.authority_assessment(db, h["revision_id"], twin_path, g)
                self.assertTrue(assessed["requires_review"])
                self.assertTrue(assessed["unreviewed_obsolete_twin"])
                self.assertTrue(assessed["content_matches_superseded_revision"]["same_project"])
            qh = search_hits["q/copy_q.md"]
            self.assertIsNone(authority.is_unreviewed_obsolete_twin(db, qh["revision_id"], "q/copy_q.md", g))

        # Reference unreviewed twin in handoff -> requires_review across continuation, check_task, task_show, map.
        twin_task = self.hand(app, goal="use twin", step="use old copy", refs=("p/copy.md",), key="k-twin")
        spec_twin_task = self.hand(app, goal="use spec twin", step="use old spec copy",
                                   refs=("p/specs/copy_spec.md",), governed_by=["p/specs/copy_spec.md"],
                                   key="k-spec-twin")

        for task_info in (twin_task, spec_twin_task):
            chk = app.check_task("p", task_info["task_id"], task_info["event_id"])
            self.assertEqual(chk["eligibility"], "requires_review")
            self.assertFalse(chk["validated"])
            self.assertEqual(chk["reasons"], ["content_matches_superseded_revision"])
            self.assertEqual(chk["authorization"], "not_evaluated")

            shown = app.task_show("p", task_info["task_id"])
            self.assertEqual(shown["eligibility"], "requires_review")
            self.assertIn("content_matches_superseded_revision", shown["reasons"])

            pkt = app.context(f"resume {task_info['task_id']}", "continuation", 8192, project="p")
            self.assertEqual(pkt["task"]["eligibility"], "requires_review")
            self.assertEqual([e["quote"] for e in pkt["evidence"] if e.get("field") == "next"], [])
            self.assertIn("next_requires_review", pkt["gaps"])

            exp = app.expand(pkt["packet_id"], "obsolete", 8192)
            self.assertNotIn("p/copy.md", [e.get("path") for e in exp["evidence"]])
            self.assertIn("content_matches_superseded_revision", exp["gaps"])

        map_dir = Path(app.map()["index"]).parent
        index_text = (map_dir / "INDEX.md").read_text(encoding="utf-8")
        review_text = (map_dir / "review" / "INDEX.md").read_text(encoding="utf-8")
        self.assertNotIn("use old copy", index_text)
        self.assertIn("p/copy.md", review_text)
        self.assertIn("p/plan.md", review_text)

        # Historical discovery of retained superseded original remains intact.
        hist = app.context("obsolete", "historical", 8192, project="p")
        self.assertIn("p/plan.md", [e.get("path") for e in hist["evidence"] if e["source_type"] == "file"])

        # Positive control 1: reviewed replacement p/other.md still validates and delivers.
        rep_task = self.hand(app, goal="use replacement", step="run replacement",
                             refs=("p/other.md",), governed_by=["p/other.md"], key="k-rep")
        self.assertEqual(app.check_task("p", rep_task["task_id"], rep_task["event_id"])["eligibility"],
                         "catalog_validated")
        rep_pkt = app.context(f"resume {rep_task['task_id']}", "continuation", 8192, project="p")
        self.assertEqual([e["quote"] for e in rep_pkt["evidence"] if e.get("field") == "next"], ["run replacement"])

        # Positive control 2: cross-project copy q/copy_q.md works in q as candidate.
        q_task = self.hand(app, project="q", goal="q copy", step="use q copy", refs=("q/copy_q.md",), key="k-q")
        self.assertEqual(app.check_task("q", q_task["task_id"], q_task["event_id"])["eligibility"], "candidate")

        # Positive control 3: explicit approval of p/copy.md lifts unreviewed twin block.
        copy_hit = search_hits["p/copy.md"]
        app.review(copy_hit["document_id"], copy_hit["revision_id"], "approved", "explicitly reinstated")
        reinstated = self.hand(app, goal="reinstated copy", step="use reviewed copy",
                               refs=("p/copy.md",), governed_by=["p/copy.md"], key="k-reinstate")
        self.assertEqual(app.check_task("p", reinstated["task_id"], reinstated["event_id"])["eligibility"],
                         "catalog_validated")

    def test_R04_reactivated_revision_is_not_flagged_as_obsolete_twin(self):
        app = self.open_app({"p/old.md": "harrier text", "p/new.md": "harrier replacement"})
        old_hit = self.hit(app, "text", "p/old.md")
        new_hit = self.hit(app, "replacement", "p/new.md")
        app.relate(new_hit["revision_id"], old_hit["revision_id"], "supersedes", "v2")
        (self.root / "p/new.md").unlink()
        app.scan(True)
        app.reactivate(old_hit["document_id"], old_hit["revision_id"], "replacement dropped")
        self.put("p/copy.md", "harrier text")
        app.scan(True)
        copy_hit = self.hit(app, "text", "p/copy.md")
        with app.ws.database() as db:
            from librarian.store import current
            self.assertIsNone(authority.obsolete_twin(db, copy_hit["revision_id"], "p/copy.md", current(db)))

    # --- R05: Full Mandatory Governing Set ---------------------------------------------------

    def test_R05_both_approval_orders_and_full_success(self):
        # Order 1: approve a then b
        app = self.open_app({"p/a.md": "harrier doc a", "p/b.md": "harrier doc b"})
        task = self.hand(app, step="ship feature", refs=("p/a.md", "p/b.md"),
                         governed_by=["p/a.md", "p/b.md"], key="k1")
        self.assertEqual(app.check_task("p", task["task_id"], task["event_id"])["eligibility"], "candidate")

        a_hit = self.hit(app, "doc a", "p/a.md")
        b_hit = self.hit(app, "doc b", "p/b.md")
        app.review(a_hit["document_id"], a_hit["revision_id"], "approved", "approve a first")
        after_a = app.check_task("p", task["task_id"], task["event_id"])
        self.assertEqual(after_a["eligibility"], "candidate")
        self.assertFalse(after_a["validated"])
        self.assertIn("governing_reference_not_approved", after_a["reasons"])

        app.review(b_hit["document_id"], b_hit["revision_id"], "approved", "approve b second")
        after_both = app.check_task("p", task["task_id"], task["event_id"])
        self.assertEqual(after_both["eligibility"], "catalog_validated")
        self.assertTrue(after_both["validated"])
        self.assertEqual(after_both["reasons"], [])

        # Order 2: approve b then a (fresh task / workspace)
        with TemporaryDirectory(dir="/tmp", prefix="nexus-w1-ord2-") as d2:
            b2 = Path(d2).resolve()
            r2 = b2 / "root"
            r2.mkdir()
            (r2 / "p").mkdir()
            (r2 / "p/a.md").write_text("harrier doc a", encoding="utf-8")
            (r2 / "p/b.md").write_text("harrier doc b", encoding="utf-8")
            with patch.dict(os.environ, {"LIBRARIAN_HOME": str(b2 / "state")}):
                init(r2, "ord2", policy_for())
                app2 = Librarian("ord2")
                app2.scan(True)
                t2 = handoff(app2.ws, {"project": "p", "goal": "g", "next": "ship",
                                       "refs": ["p/a.md", "p/b.md"], "governed_by": ["p/a.md", "p/b.md"]}, "k2")
                ha = next(h for h in app2.search("doc a")["hits"] if h["path"] == "p/a.md")
                hb = next(h for h in app2.search("doc b")["hits"] if h["path"] == "p/b.md")
                app2.review(hb["document_id"], hb["revision_id"], "approved", "approve b first")
                only_b = app2.check_task("p", t2["task_id"], t2["event_id"])
                self.assertEqual(only_b["eligibility"], "candidate")
                self.assertFalse(only_b["validated"])
                app2.review(ha["document_id"], ha["revision_id"], "approved", "approve a second")
                both2 = app2.check_task("p", t2["task_id"], t2["event_id"])
                self.assertEqual(both2["eligibility"], "catalog_validated")
                self.assertTrue(both2["validated"])

    def test_R05_withdrawal_edited_rename_missing_outside_refs_and_background(self):
        app = self.open_app({
            "p/a.md": "harrier gov a",
            "p/b.md": "harrier gov b",
            "p/bg.md": "harrier optional background",
            "p/bg_alt.md": "harrier contradicting background",
            "q/foreign.md": "harrier foreign doc",
            "shared.md": "harrier shared root doc",
        })
        a_hit = self.hit(app, "gov a", "p/a.md")
        b_hit = self.hit(app, "gov b", "p/b.md")
        f_hit = self.hit(app, "foreign", "q/foreign.md")
        s_hit = self.hit(app, "shared", "shared.md")
        bg_hit = self.hit(app, "optional background", "p/bg.md")
        bg_alt = self.hit(app, "contradicting background", "p/bg_alt.md")
        app.review(a_hit["document_id"], a_hit["revision_id"], "approved", "approve a")
        app.review(b_hit["document_id"], b_hit["revision_id"], "approved", "approve b")
        app.review(f_hit["document_id"], f_hit["revision_id"], "approved", "approve foreign")
        app.review(s_hit["document_id"], s_hit["revision_id"], "approved", "approve shared")

        # 1. Optional unapproved background reference + non-governing contradiction MUST NOT block catalog_validated.
        t_bg = self.hand(app, goal="with bg", step="ship with bg",
                         refs=("p/a.md", "p/b.md", "p/bg.md"), governed_by=["p/a.md", "p/b.md"], key="k-bg")
        chk_bg = app.check_task("p", t_bg["task_id"], t_bg["event_id"])
        self.assertEqual(chk_bg["eligibility"], "catalog_validated")
        self.assertTrue(chk_bg["validated"])

        app.relate(bg_hit["revision_id"], bg_alt["revision_id"], "contradicts", "non-governing note")
        chk_bg_contra = app.check_task("p", t_bg["task_id"], t_bg["event_id"])
        self.assertEqual(chk_bg_contra["eligibility"], "catalog_validated")
        self.assertIn("referenced_file_contradicted", chk_bg_contra["reasons"])

        # 2. Outside-refs governing doc:
        #    (a) unapproved outside-refs governing doc -> candidate (NOT validated)
        self.put("p/unapproved_gov.md", "harrier unapproved")
        app.scan(True)
        t_out_unapp = self.hand(app, goal="outside unapp", step="wait", refs=("p/a.md",),
                                governed_by=["p/unapproved_gov.md"], key="k-out-unapp")
        self.assertEqual(app.check_task("p", t_out_unapp["task_id"], t_out_unapp["event_id"])["eligibility"],
                         "candidate")
        #    (b) foreign-project governing doc (even if approved) -> requires_review
        t_out_foreign = self.hand(app, goal="outside foreign", step="wait", refs=("p/a.md",),
                                  governed_by=["q/foreign.md"], key="k-out-for")
        chk_for = app.check_task("p", t_out_foreign["task_id"], t_out_foreign["event_id"])
        self.assertEqual(chk_for["eligibility"], "requires_review")
        self.assertIn("reference_in_another_project", chk_for["reasons"])
        #    (c) unowned root governing doc (even if approved) -> candidate (not validated)
        t_out_unowned = self.hand(app, goal="outside unowned", step="wait", refs=("p/a.md",),
                                  governed_by=["shared.md"], key="k-out-unowned")
        chk_unowned = app.check_task("p", t_out_unowned["task_id"], t_out_unowned["event_id"])
        self.assertEqual(chk_unowned["eligibility"], "candidate")
        self.assertIn("reference_owned_by_no_project", chk_unowned["reasons"])
        #    (d) approved owned outside-refs governing doc -> catalog_validated
        t_out_ok = self.hand(app, goal="outside ok", step="ship", refs=("p/a.md",),
                             governed_by=["p/b.md"], key="k-out-ok")
        self.assertEqual(app.check_task("p", t_out_ok["task_id"], t_out_ok["event_id"])["eligibility"],
                         "catalog_validated")

        # 3. Withdrawal of one approval -> requires_review (approval_withdrawn).
        app.review(b_hit["document_id"], b_hit["revision_id"], "draft", "withdrawn")
        chk_wd = app.check_task("p", t_bg["task_id"], t_bg["event_id"])
        self.assertEqual(chk_wd["eligibility"], "requires_review")
        self.assertIn("approval_withdrawn", chk_wd["reasons"])
        app.review(b_hit["document_id"], b_hit["revision_id"], "approved", "re-approved")
        self.assertEqual(app.check_task("p", t_bg["task_id"], t_bg["event_id"])["eligibility"], "catalog_validated")

        # 4. Edited copy of governing doc (in-place edit before and after scan) -> stale.
        t_mut = self.hand(app, goal="mutated gov", step="ship mut",
                          refs=("p/a.md", "p/b.md"), governed_by=["p/a.md", "p/b.md"], key="k-mut")
        self.put("p/b.md", "harrier gov b edited")
        self.assertEqual(app.check_task("p", t_mut["task_id"], t_mut["event_id"])["eligibility"], "stale")
        app.scan(True)
        self.assertEqual(app.check_task("p", t_mut["task_id"], t_mut["event_id"])["eligibility"], "stale")

        # 5. Rename of governing doc -> stale.
        t_ren = self.hand(app, goal="renamed gov", step="ship ren", refs=("p/a.md",),
                          governed_by=["p/a.md"], key="k-ren")
        (self.root / "p/a.md").rename(self.root / "p/a_renamed.md")
        app.scan(True)
        self.assertEqual(app.check_task("p", t_ren["task_id"], t_ren["event_id"])["eligibility"], "stale")

        # 6. Missing evidence (deleted governing doc) -> stale.
        ren_hit = self.hit(app, "gov a", "p/a_renamed.md")
        app.review(ren_hit["document_id"], ren_hit["revision_id"], "approved", "approve renamed")
        t_del = self.hand(app, goal="deleted gov", step="ship del", refs=("p/a_renamed.md",),
                          governed_by=["p/a_renamed.md"], key="k-del")
        (self.root / "p/a_renamed.md").unlink()
        self.assertEqual(app.check_task("p", t_del["task_id"], t_del["event_id"])["eligibility"], "stale")
        app.scan(True)
        self.assertEqual(app.check_task("p", t_del["task_id"], t_del["event_id"])["eligibility"], "stale")

        # 7. Contradicted governing doc -> conflicted; empty refs / missing governing binding -> withheld.
        self.put("p/c1.md", "harrier c1")
        self.put("p/c2.md", "harrier c2")
        app.scan(True)
        c1 = self.hit(app, "c1", "p/c1.md")
        c2 = self.hit(app, "c2", "p/c2.md")
        app.review(c1["document_id"], c1["revision_id"], "approved", "approve c1")
        app.relate(c1["revision_id"], c2["revision_id"], "contradicts", "conflict")
        t_conf = self.hand(app, goal="conflicted gov", step="wait", refs=("p/c1.md",),
                           governed_by=["p/c1.md"], key="k-conf")
        self.assertEqual(app.check_task("p", t_conf["task_id"], t_conf["event_id"])["eligibility"], "conflicted")

        t_empty = self.hand(app, goal="empty refs", step="wait", refs=(),
                            governed_by=["p/c1.md"], key="k-empty")
        self.assertEqual(app.check_task("p", t_empty["task_id"], t_empty["event_id"])["eligibility"], "unverified")

        with app.ws.database() as db:
            from librarian.store import current
            from librarian.tasks import heads
            g = current(db)
            row, data = heads(db, g)[("p", t_out_ok["task_id"])]
            val, reasons, _ = eligibility.evaluate(
                db, app.ws, row, {**data, "governed_by": ["p/b.md", "p/missing_gov.md"]}, g, g
            )
            self.assertEqual(val, "requires_review")
            self.assertEqual(reasons, ["missing_governing_reference"])


if __name__ == "__main__":
    unittest.main()
