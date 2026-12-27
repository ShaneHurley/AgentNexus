"""Wave 3 @lookup tests: A06 isolated BM25, A09 exact path & split symbols, Q01 lookup & oracle, Q04 graph."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import librarian
from librarian import backup as backups, graph, scope, search, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for
from librarian.records import handoff

CAND_ROOT = Path(__file__).resolve().parents[1]


class Wave3LookupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-w3-lookup-"))
        self.home = self.tmp / "home"
        self.root = self.tmp / "repo"
        self.root.mkdir(mode=0o700)
        self.prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)

    def tearDown(self):
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def make_app(self, files: dict[str, str], **policy) -> Librarian:
        for rel, body in files.items():
            self.put(rel, body)
        store.init(self.root, "demo", policy_for(**policy))
        app = Librarian("demo")
        app.scan(True)
        return app

    def hit(self, app: Librarian, q: str, path: str | None = None) -> dict:
        return next(h for h in app.search(q)["hits"] if path in (None, h["path"]))

    def test_module_origin_inside_candidate(self):
        for mod in (librarian, search, graph):
            resolved = Path(mod.__file__).resolve()
            self.assertTrue(resolved.is_relative_to((CAND_ROOT / "librarian").resolve()), resolved)
            self.assertNotIn("site-packages", str(resolved))

    # --- A06: Isolated Current-Project Ranking & Rebuild/Restore Invariance ----------------

    def test_A06_two_project_ranking_invariant_under_neighbor_churn_rebuild_and_restore(self):
        app = self.make_app({
            "p/a.md": "igneous",
            "p/b.md": "igneous igneous " + ("filler " * 24),
            "q/c.md": "noise",
        }, retain_mib=1)
        with app.ws.database() as db:
            g = store.current(db)
            self.assertTrue(search._use_active_chunks(db, g, g))

        expected = ["p/a.md", "p/b.md"]
        self.assertEqual([h["path"] for h in app.search("igneous", project="p")["hits"]], expected)

        # Massive neighbor churn in q (800 unrelated tokens + 5 historical revisions) must not drift p.
        self.put("q/c.md", "x " * 800)
        app.scan(True)
        self.assertEqual([h["path"] for h in app.search("igneous", project="p")["hits"]], expected)
        for i in range(5):
            self.put("q/c.md", f"churn {i} " + ("z " * 200))
            app.scan(True)
        self.assertEqual([h["path"] for h in app.search("igneous", project="p")["hits"]], expected)

        # Restore q/c.md and rebuild indexes -> p order stays invariant.
        self.put("q/c.md", "noise")
        app.scan(True)
        self.assertEqual([h["path"] for h in app.search("igneous", project="p")["hits"]], expected)
        app.reindex()
        self.assertEqual([h["path"] for h in app.search("igneous", project="p")["hits"]], expected)

        # Backup and restore to clean isolated root -> p order still invariant.
        archive = self.tmp / "backup_a06"
        app.backup(archive)
        restored_home = self.tmp / "restored_home"
        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(restored_home)}):
            backups.restore(archive, "demo", self.root)
            restored = Librarian("demo")
            self.assertEqual([h["path"] for h in restored.search("igneous", project="p")["hits"]], expected)

    # --- A09: Exact Path & Split Identifier Matching ----------------------------------------

    def test_A09_exact_path_and_split_identifier_matching(self):
        app = self.make_app({
            "p/code.py": (
                "def enableFeature():\n"
                "    pass\n"
                "def calculateUserScore():\n"
                "    pass\n"
                "class HTTPServer:\n"
                "    pass\n"
                "def caféHandler():\n"
                "    pass\n"
            ),
            "p/tests.py": "# check function\n",
            "other/code.py": "def otherFn():\n    pass\n",
            "p/src/user_v2.py": "def get_user_v2():\n    pass\n",
        })

        # Exact relative path resolves uniquely (never includes p/tests.py).
        self.assertEqual([h["path"] for h in app.search("p/code.py")["hits"]], ["p/code.py"])
        self.assertEqual([h["path"] for h in app.search("./p/code.py")["hits"]], ["p/code.py"])
        self.assertEqual([h["path"] for h in app.search(r"p\code.py")["hits"]], ["p/code.py"])

        with app.ws.database() as db:
            # Split and whole identifiers (camelCase, snake_case, acronyms, digits, Unicode NFC/NFD).
            for q in ("enableFeature", "enable feature", "calculateUserScore", "calculate user score",
                      "HTTPServer", "http server", "caféHandler", "cafe\u0301Handler"):
                res = search.lookup(db, app.ws, q, project="p")
                paths = [h["path"] for h in res["hits"]]
                self.assertIn("p/code.py", paths, f"Query {q!r} missed p/code.py: {paths}")

            res_v2 = search.lookup(db, app.ws, "user v2", project="p")
            self.assertIn("p/src/user_v2.py", [h["path"] for h in res_v2["hits"]])

            # Basename collision detected honestly without guessing.
            coll = search.lookup(db, app.ws, "code.py", mode="exact")
            self.assertEqual(sorted(h["path"] for h in coll["hits"]), ["other/code.py", "p/code.py"])
            self.assertIn("basename_collision", coll["gaps"])

            # Missing exact path returns empty hits and separates near suggestions.
            miss = search.lookup(db, app.ws, "p/missing_code.py", mode="exact", project="p")
            self.assertEqual(miss["hits"], [])
            self.assertIn("no_exact_match", miss["gaps"])

    # --- Q01: Modes, Shortlist + Late Hydration, Safety Lane, Cursors, Grants, Oracle -------

    def test_Q01_shortlist_late_hydration_cursors_grants_and_modes(self):
        files = {
            "p/gov_must_keep.md": "common_arch_token approved governing constraint",
            "p/rare_xyz987.md": "xyz987Token rare identifier detail",
            "q/shared_approved.md": "common_arch_token cross project template",
        }
        for i in range(120):
            files[f"p/dist_{i:03d}.md"] = f"common_arch_token distractor document {i}"
        app = self.make_app(files, retain_mib=1)

        gov_hit = self.hit(app, "governing constraint", "p/gov_must_keep.md")
        app.review(gov_hit["document_id"], gov_hit["revision_id"], "approved", "gov approved")
        q_hit = self.hit(app, "cross project template", "q/shared_approved.md")
        app.review(q_hit["document_id"], q_hit["revision_id"], "approved", "q internal")
        handoff(app.ws, {
            "project": "p", "goal": "common_arch_token", "next": "apply gov constraint",
            "task_id": "T-Q01", "refs": ["p/gov_must_keep.md"], "governed_by": ["p/gov_must_keep.md"],
        }, "k-q01")

        real_verify = search.verify
        verify_calls = []

        def spy_verify(*args, **kwargs):
            verify_calls.append(args[2]["path"])
            return real_verify(*args, **kwargs)

        with patch.object(search, "verify", side_effect=spy_verify):
            with app.ws.database() as db:
                page1 = search.lookup(db, app.ws, "common_arch_token", mode="reuse", project="p", limit=5)
                self.assertEqual(len(page1["hits"]), 5)
                self.assertIsNotNone(page1["next_cursor"])
                # Must NOT verify all 120 distractors for a limit=5 shortlist page.
                self.assertLessEqual(len(verify_calls), 10)
                page2 = search.lookup(
                    db, app.ws, "common_arch_token", mode="reuse", project="p", limit=5,
                    cursor=page1["next_cursor"],
                )
                self.assertEqual(len(page2["hits"]), 5)
                self.assertTrue(
                    {h["path"] for h in page1["hits"]}.isdisjoint({h["path"] for h in page2["hits"]})
                )

        # Manual mode override wins over auto; resume, compare, history, related all work.
        with app.ws.database() as db:
            res_resume = search.lookup(db, app.ws, "resume p T-Q01", mode="resume", project="p")
            self.assertEqual(res_resume["mode"], "resume")
            self.assertEqual(res_resume["task"]["eligibility"], "catalog_validated")
            self.assertEqual(res_resume["task"]["next"], "apply gov constraint")

            # Cross-project reuse is blocked without grant, allowed with grant as cross_project_candidate.
            blocked_q = search.lookup(db, app.ws, "cross project template", mode="reuse", project="p",
                                      allow_cross_project=True)
            self.assertEqual(blocked_q["hits"], [])

        grant = scope.grant_project(app.ws, "q", "p", scope="reuse", reason="reuse allowed")
        with app.ws.database() as db:
            g_granted = store.current(db)
            # Stale cursor from earlier generation must raise STALE.
            with self.assertRaises(Error) as stale_cur:
                search.lookup(db, app.ws, "common_arch_token", mode="reuse", project="p", limit=5,
                              cursor=page1["next_cursor"])
            self.assertEqual(stale_cur.exception.code, "STALE")

            allowed_q = search.lookup(db, app.ws, "cross project template", mode="reuse", project="p",
                                      allow_cross_project=True)
            self.assertEqual([h["path"] for h in allowed_q["hits"]], ["q/shared_approved.md"])
            self.assertEqual(allowed_q["hits"][0]["ownership"], "cross_project_candidate")
            self.assertNotEqual(allowed_q["hits"][0]["authority"], "approved")
            self.assertFalse(allowed_q["hits"][0]["inherited_approval"])

        # Revoke grant -> historical lookup MUST NOT restore access.
        scope.revoke_project_grant(app.ws, grant["grant_id"], reason="revoked")
        with app.ws.database() as db:
            hist_denied = search.lookup(
                db, app.ws, "cross project template", mode="history", project="p",
                generation=g_granted, allow_cross_project=True,
            )
            self.assertEqual(hist_denied["hits"], [])

    def test_Q01_exhaustive_oracle_parity(self):
        app = self.make_app({
            "p/spec.md": "falcon protocol specification",
            "p/impl.py": "def runFalconProtocol():\n    return 'falcon'\n",
            "p/test_falcon.py": "def test_falcon():\n    assert True\n",
            "p/alt.md": "falcon alternative approach",
        }, retain_mib=1)
        spec = self.hit(app, "specification", "p/spec.md")
        impl = self.hit(app, "runFalconProtocol", "p/impl.py")
        test = self.hit(app, "test_falcon", "p/test_falcon.py")
        app.relate(impl["revision_id"], spec["revision_id"], "implements", "impl follows spec")
        app.relate(test["revision_id"], impl["revision_id"], "tests", "tests impl")
        handoff(app.ws, {
            "project": "p", "goal": "falcon protocol", "next": "verify falcon tests",
            "task_id": "falcon-1", "refs": ["p/spec.md"],
        }, "k-oracle")

        oracle_cases = [
            ("p/impl.py", "exact", ["p/impl.py"]),
            ("run falcon protocol", "reuse", ["p/impl.py"]),
            ("falcon", "reuse", ["p/spec.md", "p/impl.py", "p/test_falcon.py", "p/alt.md"]),
            ("resume falcon-1", "resume", []),
            ("related to falcon", "related", []),
            ("compare falcon", "compare", ["p/spec.md", "p/alt.md", "p/impl.py", "p/test_falcon.py"]),
            ("nonexistent_zorblax_token", "reuse", []),
        ]
        with app.ws.database() as db:
            for query, mode, expected_any in oracle_cases:
                res = search.lookup(db, app.ws, query, mode=mode, project="p", limit=10)
                self.assertEqual(res["mode"], mode)
                self.assertEqual(res["authorization"], "not_evaluated")
                if mode == "resume":
                    self.assertEqual(res["task"]["task_id"], "falcon-1")
                elif mode == "related":
                    self.assertTrue(len(res["related"]) >= 1)
                elif expected_any:
                    got = [h["path"] for h in res["hits"][:3]]
                    self.assertTrue(any(p in expected_any for p in got), (query, mode, got))
                else:
                    self.assertEqual(res["hits"], [])
                    self.assertIn("no_matching_evidence", res["gaps"])

    # --- Q04: Direction, Cycles, Hidden Deps, Revoked Contradictions, Aliases, High Fan-Out --

    def test_Q04_direction_cycles_aliases_revoked_contradictions_and_high_fanout(self):
        files = {
            "alpha/anchor.md": "anchor specification",
            "alpha/mid.md": "intermediate component",
            "alpha/leaf.md": "hidden transitive leaf",
            "alpha/replacement.md": "modern replacement doc",
            "alpha/z_safe.md": "useful safe dependency",
            "alpha/contra.md": "temporary contradiction",
        }
        for i in range(20):
            files[f"alpha/a_obs_{i:02d}.md"] = f"obsolete target {i}"
        app = self.make_app(files)
        app.project_alias("bird", "alpha")

        anchor = self.hit(app, "anchor specification", "alpha/anchor.md")
        mid = self.hit(app, "intermediate component", "alpha/mid.md")
        leaf = self.hit(app, "hidden transitive leaf", "alpha/leaf.md")
        rep = self.hit(app, "modern replacement", "alpha/replacement.md")
        safe = self.hit(app, "useful safe dependency", "alpha/z_safe.md")
        contra = self.hit(app, "temporary contradiction", "alpha/contra.md")

        # Cycle: anchor -> mid -> leaf -> anchor
        app.relate(anchor["revision_id"], mid["revision_id"], "references", "hop1")
        app.relate(mid["revision_id"], leaf["revision_id"], "references", "hop2")
        app.relate(leaf["revision_id"], anchor["revision_id"], "references", "cycle")

        # Supersedes direction (strictly directional) + contradiction that gets revoked.
        app.relate(rep["revision_id"], mid["revision_id"], "supersedes", "rep replaces mid")
        c_link = app.relate(anchor["revision_id"], contra["revision_id"], "contradicts", "disputed")

        # High fan-out: 20 alphabetically-earlier superseded targets + 1 alphabetically-last safe target.
        for i in range(20):
            obs = self.hit(app, f"obsolete target {i}", f"alpha/a_obs_{i:02d}.md")
            app.relate(rep["revision_id"], obs["revision_id"], "supersedes", "superseded")
            app.relate(anchor["revision_id"], obs["revision_id"], "references", "old link")
        app.relate(anchor["revision_id"], safe["revision_id"], "references", "safe link")

        with app.ws.database() as db:
            g_before_revoke = store.current(db)
            # Direction separation + cycle safety + hidden 2-hop dependency via alias "bird".
            out_2hop = graph.edge_neighbors(
                db, anchor["revision_id"], g_before_revoke,
                relations=["references"], direction="outbound", max_hops=2, project_filter="bird",
            )
            self.assertIn(leaf["revision_id"], [n["revision_id"] for n in out_2hop])
            self.assertNotIn(anchor["revision_id"], [n["revision_id"] for n in out_2hop])

            # Strict supersedes direction: rep -> mid outbound, never reversed.
            self.assertEqual(
                [n["revision_id"] for n in graph.edge_neighbors(
                    db, rep["revision_id"], g_before_revoke, relations=["supersedes"], direction="inbound"
                )],
                [],
            )

        # Revoke contradiction -> disappears at current generation while remaining visible at g_before_revoke.
        app.revoke_link(c_link["relationship_id"], "resolved contradiction")
        with app.ws.database() as db:
            g_now = store.current(db)
            self.assertEqual(
                graph.edge_neighbors(db, anchor["revision_id"], g_now, relations=["contradicts"]), []
            )
            self.assertEqual(
                len(graph.edge_neighbors(db, anchor["revision_id"], g_before_revoke, relations=["contradicts"])),
                1,
            )

            # High fan-out safe filtering: limit=5 MUST still return z_safe.md while withholding 20 obsolete targets!
            safe_res = graph.safe_neighbors(
                db, anchor["revision_id"], g_now,
                relations=["references"], direction="outbound", max_hops=1, limit=5, project_filter="bird",
            )
            safe_paths = [n["path"] for n in safe_res["neighbors"]]
            self.assertIn("alpha/z_safe.md", safe_paths)
            self.assertFalse(any("a_obs_" in p for p in safe_paths))
            self.assertGreaterEqual(len(safe_res["withheld_obsolete"]), 20)


if __name__ == "__main__":
    unittest.main()
