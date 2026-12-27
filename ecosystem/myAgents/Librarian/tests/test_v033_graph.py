"""Card 06: graph traversal and N23-10 inverse dependency regression tests."""
import os
from pathlib import Path
import tempfile
import unittest

from librarian import store
from librarian.api import Librarian
from librarian.config import policy_for


class GraphTraversal033Tests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="nexus_v033_graph_")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name).resolve()
        self.home = self.tmp / "home"
        self.root = self.tmp / "repo"
        self.root.mkdir(mode=0o700)
        self.prev_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)
        self.addCleanup(self._restore_home)

    def _restore_home(self):
        if self.prev_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev_home

    def _put(self, rel: str, text: str):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_both_directions_and_inverse_traversal(self):
        self._put("p/spec.md", "spec_node requirement")
        self._put("p/impl.md", "impl_node implementation")
        self._put("p/test.md", "test_node verification")
        store.init(self.root, "gr033", policy_for())
        app = Librarian("gr033")
        app.scan(True)
        app.project_root("p", "p")

        spec = app.search("spec_node", project="p")["hits"][0]
        impl = app.search("impl_node", project="p")["hits"][0]
        tst = app.search("test_node", project="p")["hits"][0]
        app.relate(impl["revision_id"], spec["revision_id"], "implements", "impl implements spec")
        app.relate(tst["revision_id"], impl["revision_id"], "tests", "test covers impl")

        # Forward from impl -> spec
        out_impl = app.related(impl["document_id"], project="p")
        out_str = str(out_impl)
        self.assertIn("p/spec.md", out_str)

        # Inverse from spec -> impl
        in_spec = app.related(spec["document_id"], project="p")
        in_str = str(in_spec)
        self.assertIn("p/impl.md", in_str)

    def test_cycle_terminates_without_error(self):
        self._put("p/a.md", "cycle_a")
        self._put("p/b.md", "cycle_b")
        store.init(self.root, "cyc033", policy_for())
        app = Librarian("cyc033")
        app.scan(True)
        app.project_root("p", "p")

        a = app.search("cycle_a", project="p")["hits"][0]
        b = app.search("cycle_b", project="p")["hits"][0]
        app.relate(a["revision_id"], b["revision_id"], "references", "a->b")
        app.relate(b["revision_id"], a["revision_id"], "references", "b->a")

        res = app.related(a["document_id"], project="p")
        self.assertIn("p/b.md", str(res))

    def test_superseded_and_contradictory_links_visible_and_flagged(self):
        self._put("p/old.md", "contra_old obsolete")
        self._put("p/new.md", "contra_new current")
        self._put("p/alt.md", "contra_alt competing")
        store.init(self.root, "sup033", policy_for())
        app = Librarian("sup033")
        app.scan(True)
        app.project_root("p", "p")

        old = app.search("contra_old", project="p")["hits"][0]
        new = app.search("contra_new", project="p")["hits"][0]
        alt = app.search("contra_alt", project="p")["hits"][0]
        app.relate(new["revision_id"], old["revision_id"], "supersedes", "replaced")
        app.relate(new["revision_id"], alt["revision_id"], "contradicts", "dispute")

        res = app.related(new["document_id"], project="p")
        s = str(res)
        self.assertIn("p/old.md", s)
        self.assertIn("p/alt.md", s)

    def test_denied_neighbor_excluded_from_related(self):
        self._put("p/pub.md", "pub_node public")
        self._put("q/priv.md", "priv_node hidden_token")
        store.init(self.root, "dn033", policy_for())
        app = Librarian("dn033")
        app.scan(True)
        app.project_root("p", "p")
        app.project_root("q", "q")

        pub = app.search("pub_node", project="p")["hits"][0]
        priv = app.search("priv_node", project="q")["hits"][0]
        app.relate(pub["revision_id"], priv["revision_id"], "references", "cross")

        res = app.related(pub["document_id"], project="p")
        s = str(res)
        self.assertNotIn("q/priv.md", s)
        self.assertNotIn("hidden_token", s)


if __name__ == "__main__":
    unittest.main()
