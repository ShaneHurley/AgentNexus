"""Scoped Wave 1 (A01/Q04) tests for librarian.graph and plans.py active-edge enforcement."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import librarian
from librarian import graph
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for
from librarian.plans import incoming_links
from librarian.records import handoff
from librarian.store import current, init

CAND = Path(__file__).resolve().parents[1]


class Wave1GraphTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="nexus-wave1-graph-", dir="/tmp")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "source"
        self.root.mkdir()
        self.home = self.base / "state"
        self.env = patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def file(self, relative: str, content: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def make_app(self, files: dict[str, str], **policy) -> Librarian:
        for rel, body in files.items():
            self.file(rel, body)
        init(self.root, "demo", policy_for(**policy))
        app = Librarian("demo")
        app.scan(True)
        return app

    def hit(self, app: Librarian, term: str, path: str | None = None) -> dict:
        return next(h for h in app.search(term)["hits"] if path in (None, h["path"]))

    def test_librarian_resolves_inside_candidate_repo(self):
        resolved = Path(librarian.__file__).resolve()
        self.assertTrue(resolved.is_relative_to((CAND / "librarian").resolve()), str(resolved))

    def test_active_edge_sql_and_injection_guards(self):
        self.assertEqual(
            graph.active_edge_sql(),
            "e.reviewed = 1 AND e.valid_from <= :g AND (e.revoked_g IS NULL OR e.revoked_g > :g)",
        )
        self.assertEqual(
            graph.active_edge_sql("later", "m.g"),
            "later.reviewed = 1 AND later.valid_from <= m.g "
            "AND (later.revoked_g IS NULL OR later.revoked_g > m.g)",
        )
        self.assertEqual(
            graph.active_edge_sql("e", 5),
            "e.reviewed = 1 AND e.valid_from <= 5 AND (e.revoked_g IS NULL OR e.revoked_g > 5)",
        )
        self.assertEqual(
            graph.active_edge_sql("e", "?"),
            "e.reviewed = 1 AND e.valid_from <= ? AND (e.revoked_g IS NULL OR e.revoked_g > ?)",
        )

        for bad_alias in ("", "1bad", "e.x", "e; DROP TABLE edges;--", "e OR 1=1", "e --"):
            with self.assertRaises((ValueError, Error), msg=bad_alias):
                graph.active_edge_sql(alias=bad_alias)

        for bad_g in ("", ":g; DELETE", "1 OR 1=1", "m.g--", "g)", True, -1, None):
            with self.assertRaises((ValueError, Error), msg=repr(bad_g)):
                graph.active_edge_sql(g=bad_g)

    def test_is_edge_active_python_helper(self):
        active = {"reviewed": 1, "valid_from": 2, "revoked_g": None}
        self.assertFalse(graph.is_edge_active(active, 1))
        self.assertTrue(graph.is_edge_active(active, 2))
        self.assertTrue(graph.is_edge_active(active, 10))

        revoked = {"reviewed": 1, "valid_from": 2, "revoked_g": 4}
        self.assertFalse(graph.is_edge_active(revoked, 1))
        self.assertTrue(graph.is_edge_active(revoked, 2))
        self.assertTrue(graph.is_edge_active(revoked, 3))
        self.assertFalse(graph.is_edge_active(revoked, 4))
        self.assertFalse(graph.is_edge_active(revoked, 5))

        self.assertFalse(graph.is_edge_active({"reviewed": 0, "valid_from": 1, "revoked_g": None}, 3))
        self.assertFalse(graph.is_edge_active({"reviewed": 1, "valid_from": None, "revoked_g": None}, 3))
        with self.assertRaises((ValueError, Error)):
            graph.is_edge_active(active, -1)
        with self.assertRaises((ValueError, Error)):
            graph.is_edge_active(active, True)

    def test_revoke_then_recreate_and_historical_as_of_generations(self):
        app = self.make_app({"p/src.md": "alpha source", "p/target.md": "beta target"})
        g_scan = app.status()["generation"]
        src_rev = self.hit(app, "alpha")["revision_id"]
        tgt_rev = self.hit(app, "beta")["revision_id"]

        first = app.relate(src_rev, tgt_rev, "references", "initial reference")
        g_orig = first["generation"]
        revoked = app.revoke_link(first["relationship_id"], "no longer needed")
        g_rev = revoked["generation"]
        second = app.relate(src_rev, tgt_rev, "references", "recreated reference")
        g_new = second["generation"]
        self.assertNotEqual(first["relationship_id"], second["relationship_id"])

        # Delete target later to confirm historical generation lookup still resolves snapshot at g_orig.
        (self.root / "p/target.md").unlink()
        app.scan(True)
        g_deleted = app.status()["generation"]

        with app.ws.database() as db:
            self.assertEqual(graph.edge_neighbors(db, src_rev, g_scan), [])
            at_orig = graph.edge_neighbors(db, src_rev, g_orig, direction="outbound")
            self.assertEqual([n["revision_id"] for n in at_orig], [tgt_rev])
            self.assertEqual(at_orig[0]["edge_id"], first["relationship_id"])

            self.assertEqual(graph.edge_neighbors(db, src_rev, g_rev, direction="outbound"), [])
            self.assertEqual(graph.edge_neighbors(db, tgt_rev, g_rev, direction="inbound"), [])

            at_new = graph.edge_neighbors(db, src_rev, g_new, direction="outbound")
            self.assertEqual([n["revision_id"] for n in at_new], [tgt_rev])
            self.assertEqual(at_new[0]["edge_id"], second["relationship_id"])

            inbound_new = graph.edge_neighbors(db, tgt_rev, g_new, direction="inbound")
            self.assertEqual([n["revision_id"] for n in inbound_new], [src_rev])

            between_orig = graph.active_edges_between(db, src_rev, tgt_rev, g_orig, directed=True)
            between_rev = graph.active_edges_between(db, src_rev, tgt_rev, g_rev, directed=True)
            between_new = graph.active_edges_between(db, src_rev, tgt_rev, g_new, directed=True)
            self.assertEqual([e["edge_id"] for e in between_orig], [first["relationship_id"]])
            self.assertEqual(between_rev, [])
            self.assertEqual([e["edge_id"] for e in between_new], [second["relationship_id"]])

            # At g_deleted target is no longer indexed, so indexed neighbor queries return [].
            self.assertEqual(graph.edge_neighbors(db, src_rev, g_deleted, direction="outbound"), [])

    def test_active_bounds_enforced_before_limit_and_order_by(self):
        files = {"p/source.md": "anchor node"}
        for idx in range(15):
            files[f"p/t_{idx:02d}.md"] = f"target node {idx}"
        app = self.make_app(files)
        src_rev = self.hit(app, "anchor")["revision_id"]
        target_revs = {idx: self.hit(app, f"target node {idx}", f"p/t_{idx:02d}.md")["revision_id"]
                       for idx in range(15)}

        # First 12 sort before t_12..t_14 alphabetically, then get revoked or left unreviewed.
        for idx in range(10):
            edge = app.relate(src_rev, target_revs[idx], "references", f"revoked {idx}")
            app.revoke_link(edge["relationship_id"], "stale")
        with app.ws.database() as db:
            g_cur = current(db)
            for idx in (10, 11):
                db.execute(
                    "INSERT INTO edges(id,subject,target,relation,basis,reviewed,valid_from) "
                    "VALUES(?,?,?,?,?,0,?)",
                    (f"unrev-{idx}", src_rev, target_revs[idx], "references", "unreviewed", g_cur),
                )
            db.commit()

        for idx in (12, 13, 14):
            app.relate(src_rev, target_revs[idx], "references", f"active {idx}")

        g_final = app.status()["generation"]
        with app.ws.database() as db:
            limited = graph.edge_neighbors(
                db, src_rev, g_final, relations=["references"], direction="outbound", max_hops=1, limit=2
            )
            self.assertEqual([n["path"] for n in limited], ["p/t_12.md", "p/t_13.md"])
            all_active = graph.edge_neighbors(
                db, src_rev, g_final, relations=["references"], direction="outbound", max_hops=1, limit=10
            )
            self.assertEqual([n["path"] for n in all_active], ["p/t_12.md", "p/t_13.md", "p/t_14.md"])

    def test_direction_separation_and_supersedes_semantics(self):
        app = self.make_app({
            "p/old.md": "oldspec v1",
            "p/new.md": "newspec v2",
            "p/consumer.md": "consumer doc",
            "p/dep.md": "dependency doc",
            "p/claim_a.md": "claim alpha",
            "p/claim_b.md": "claim beta",
        })
        revs = {name: self.hit(app, term)["revision_id"] for name, term in (
            ("old", "oldspec"), ("new", "newspec"), ("consumer", "consumer"),
            ("dep", "dependency"), ("a", "claim alpha"), ("b", "claim beta"),
        )}
        app.relate(revs["new"], revs["old"], "supersedes", "v2 replaces v1")
        app.relate(revs["consumer"], revs["dep"], "references", "uses dep")
        app.relate(revs["a"], revs["b"], "contradicts", "disagree")

        g = app.status()["generation"]
        with app.ws.database() as db:
            # supersedes: new -> old, NEVER reversed.
            out_new = graph.edge_neighbors(db, revs["new"], g, relations=["supersedes"], direction="outbound")
            self.assertEqual(len(out_new), 1)
            self.assertEqual(out_new[0]["revision_id"], revs["old"])
            self.assertEqual(out_new[0]["direction"], "outbound")
            self.assertEqual(out_new[0]["subject"], revs["new"])
            self.assertEqual(out_new[0]["target"], revs["old"])

            self.assertEqual(
                graph.edge_neighbors(db, revs["old"], g, relations=["supersedes"], direction="outbound"), []
            )
            in_old = graph.edge_neighbors(db, revs["old"], g, relations=["supersedes"], direction="inbound")
            self.assertEqual(len(in_old), 1)
            self.assertEqual(in_old[0]["revision_id"], revs["new"])
            self.assertEqual(in_old[0]["direction"], "inbound")
            self.assertEqual(in_old[0]["subject"], revs["new"])
            self.assertEqual(in_old[0]["target"], revs["old"])

            # Inverse dependency traversal on references.
            self.assertEqual(
                graph.edge_neighbors(db, revs["dep"], g, relations=["references"], direction="outbound"), []
            )
            in_dep = graph.edge_neighbors(db, revs["dep"], g, relations=["references"], direction="inbound")
            self.assertEqual([n["revision_id"] for n in in_dep], [revs["consumer"]])
            self.assertEqual(in_dep[0]["direction"], "inbound")

            # Symmetric contradicts visible from both ends via direction="both".
            both_b = graph.edge_neighbors(db, revs["b"], g, relations=["contradicts"], direction="both")
            self.assertEqual([(n["revision_id"], n["direction"]) for n in both_b], [(revs["a"], "inbound")])
            both_a = graph.edge_neighbors(db, revs["a"], g, relations=["contradicts"], direction="both")
            self.assertEqual([(n["revision_id"], n["direction"]) for n in both_a], [(revs["b"], "outbound")])

            # Invalid inputs raise GraphInputError (Error & ValueError).
            for bad_call in (
                lambda: graph.edge_neighbors(db, revs["a"], g, direction="sideways"),
                lambda: graph.edge_neighbors(db, revs["a"], g, relations="references"),
                lambda: graph.edge_neighbors(db, revs["a"], g, relations=["depends_on"]),
                lambda: graph.edge_neighbors(db, revs["a"], g, max_hops=0),
                lambda: graph.edge_neighbors(db, revs["a"], g, max_hops=99),
                lambda: graph.edge_neighbors(db, revs["a"], g, limit=0),
            ):
                with self.assertRaises((ValueError, Error)):
                    bad_call()

    def test_cycles_and_hop_bounds(self):
        app = self.make_app({"p/a.md": "nodeA", "p/b.md": "nodeB", "p/c.md": "nodeC"})
        rev_a, rev_b, rev_c = [self.hit(app, t)["revision_id"] for t in ("nodeA", "nodeB", "nodeC")]
        app.relate(rev_a, rev_b, "references", "a->b")
        app.relate(rev_b, rev_c, "references", "b->c")
        app.relate(rev_c, rev_a, "references", "c->a")
        app.relate(rev_b, rev_a, "references", "b->a")

        g = app.status()["generation"]
        with app.ws.database() as db:
            hop1 = graph.edge_neighbors(db, rev_a, g, direction="outbound", max_hops=1)
            self.assertEqual([(n["revision_id"], n["hop"]) for n in hop1], [(rev_b, 1)])

            hop2 = graph.edge_neighbors(db, rev_a, g, direction="outbound", max_hops=2)
            self.assertEqual([(n["revision_id"], n["hop"]) for n in hop2], [(rev_b, 1), (rev_c, 2)])

            hop5 = graph.edge_neighbors(db, rev_a, g, direction="outbound", max_hops=5)
            self.assertEqual([n["revision_id"] for n in hop5], [rev_b, rev_c])

            both = graph.edge_neighbors(db, rev_a, g, direction="both", max_hops=4)
            self.assertEqual({n["revision_id"] for n in both}, {rev_b, rev_c})
            self.assertNotIn(rev_a, {n["revision_id"] for n in both})

    def test_valid_alternate_link_and_project_filter_survive_revocation(self):
        app = self.make_app({
            "p/a.md": "anchor p",
            "p/b.md": "valid alternate",
            "p/c.md": "revoked target",
            "q/other.md": "cross project neighbor",
        })
        rev_a = self.hit(app, "anchor p")["revision_id"]
        rev_b = self.hit(app, "valid alternate")["revision_id"]
        rev_c = self.hit(app, "revoked target")["revision_id"]
        rev_q = self.hit(app, "cross project neighbor")["revision_id"]

        e_c = app.relate(rev_a, rev_c, "references", "to revoke")
        app.relate(rev_a, rev_b, "references", "still valid")
        app.relate(rev_a, rev_q, "references", "cross project")
        app.revoke_link(e_c["relationship_id"], "wrong link")

        g = app.status()["generation"]
        with app.ws.database() as db:
            scoped = graph.edge_neighbors(db, rev_a, g, direction="outbound", project_filter="p", limit=1)
            self.assertEqual([n["path"] for n in scoped], ["p/b.md"])
            self.assertEqual(graph.edge_neighbors(db, rev_a, g, project_filter="nonexistent"), [])
            unscoped = graph.edge_neighbors(db, rev_a, g, direction="outbound")
            self.assertEqual([n["path"] for n in unscoped], ["p/b.md", "q/other.md"])

    def test_plans_preview_agrees_on_revoked_alternate_and_recreated_links(self):
        app = self.make_app({
            "docs/inbox/untitled.md": "# Alpha Topic\nbody text",
            "p/guide.md": "guide references inbox note",
            "p/alt.md": "alternate references inbox note",
        })
        inbox_rev = self.hit(app, "Alpha Topic")["revision_id"]
        guide_rev = self.hit(app, "guide references")["revision_id"]
        alt_rev = self.hit(app, "alternate references")["revision_id"]

        e1 = app.relate(guide_rev, inbox_rev, "references", "guide link")
        e2 = app.relate(alt_rev, inbox_rev, "references", "alternate link")

        # Both active -> blocked in organize preview & present in incoming_links + edge_neighbors.
        plan1 = app.organize("docs/inbox")
        self.assertEqual(plan1["moves"], [])
        self.assertEqual(
            plan1["blocked"],
            [{"path": "docs/inbox/untitled.md", "reason": "known-reference-or-ambiguous-name"}],
        )
        with app.ws.database() as db, app.ws.source() as source:
            g = current(db)
            self.assertIn("docs/inbox/untitled.md", incoming_links(db, g, source))
            self.assertEqual(
                {n["path"] for n in graph.edge_neighbors(db, inbox_rev, g, relations=["references"], direction="inbound")},
                {"p/alt.md", "p/guide.md"},
            )

        # Revoke e1 ONLY -> alternate link e2 survives and keeps inbox file blocked.
        app.revoke_link(e1["relationship_id"], "guide link obsolete")
        plan2 = app.organize("docs/inbox")
        self.assertEqual(plan2["moves"], [])
        self.assertEqual(len(plan2["blocked"]), 1)
        with app.ws.database() as db, app.ws.source() as source:
            g = current(db)
            self.assertIn("docs/inbox/untitled.md", incoming_links(db, g, source))
            self.assertEqual(
                [n["path"] for n in graph.edge_neighbors(db, inbox_rev, g, relations=["references"], direction="inbound")],
                ["p/alt.md"],
            )

        # Revoke e2 too -> revoked links do NOT leak into incoming_links or filing preview!
        app.revoke_link(e2["relationship_id"], "alternate link obsolete")
        plan3 = app.organize("docs/inbox")
        self.assertEqual(plan3["blocked"], [])
        self.assertEqual(
            [(m["src"], m["dst"]) for m in plan3["moves"]],
            [("docs/inbox/untitled.md", "docs/inbox/alpha-topic.md")],
        )
        with app.ws.database() as db, app.ws.source() as source:
            g = current(db)
            self.assertNotIn("docs/inbox/untitled.md", incoming_links(db, g, source))
            self.assertEqual(
                graph.edge_neighbors(db, inbox_rev, g, relations=["references"], direction="inbound"),
                [],
            )

        # Recreate link -> blocked again, visible once!
        app.relate(guide_rev, inbox_rev, "references", "restored link")
        plan4 = app.organize("docs/inbox")
        self.assertEqual(plan4["moves"], [])
        self.assertEqual(len(plan4["blocked"]), 1)
        with app.ws.database() as db, app.ws.source() as source:
            g = current(db)
            self.assertIn("docs/inbox/untitled.md", incoming_links(db, g, source))
            self.assertEqual(
                [n["path"] for n in graph.edge_neighbors(db, inbox_rev, g, relations=["references"], direction="inbound")],
                ["p/guide.md"],
            )

    def test_eligibility_agrees_with_revoked_contradiction(self):
        app = self.make_app({
            "p/spec.md": "kestrel specification",
            "p/other.md": "osprey specification",
        })
        spec_hit = self.hit(app, "kestrel")
        other_hit = self.hit(app, "osprey")
        app.review(spec_hit["document_id"], spec_hit["revision_id"], "approved", "reviewed")
        link = app.relate(spec_hit["revision_id"], other_hit["revision_id"], "contradicts", "conflict")
        saved = handoff(
            app.ws,
            {
                "project": "p",
                "goal": "kestrel",
                "next": "implement kestrel",
                "task_id": "t1",
                "status": "open",
                "refs": ["p/spec.md"],
                "governed_by": ["p/spec.md"],
            },
            "h-graph-elig",
        )
        self.assertEqual(app.check_task("p", "t1", saved["event_id"])["eligibility"], "conflicted")

        app.revoke_link(link["relationship_id"], "resolved")
        self.assertEqual(app.check_task("p", "t1", saved["event_id"])["eligibility"], "catalog_validated")
        with app.ws.database() as db:
            g = current(db)
            self.assertEqual(graph.edge_neighbors(db, spec_hit["revision_id"], g, relations=["contradicts"]), [])


if __name__ == "__main__":
    unittest.main()
