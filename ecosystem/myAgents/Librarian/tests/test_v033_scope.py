"""Card 06: grant isolation, ranking independence, and freshness boundary tests."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import freshness, scan, scope, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for


class ScopeIsolationAndFreshnessTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="nexus_v033_scope_")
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

    def test_inaccessible_project_does_not_alter_visible_hits_or_ranks(self):
        # Project alpha baseline
        self._put("alpha/a.md", "beacon protocol alpha guide")
        self._put("alpha/b.md", "beacon protocol alpha notes")
        store.init(self.root, "iso033", policy_for())
        app = Librarian("iso033")
        app.scan(True)
        app.project_root("alpha", "alpha")

        before = app.search("beacon protocol", project="alpha")
        before_paths = [h["path"] for h in before["hits"]]
        self.assertEqual(sorted(before_paths), ["alpha/a.md", "alpha/b.md"])

        # Add heavily duplicated content in inaccessible project beta
        for i in range(60):
            self._put(f"beta/dup_{i:02d}.md", ("beacon protocol secret_beta " * 10) + f"#{i}")
        app.project_root("beta", "beta")
        app.scan(True)

        after = app.search("beacon protocol", project="alpha")
        after_paths = [h["path"] for h in after["hits"]]
        self.assertEqual(after_paths, before_paths)
        for h in after["hits"]:
            self.assertTrue(h["path"].startswith("alpha/"))
            self.assertNotIn("secret_beta", h["quote"])

    def test_revoked_grant_denies_current_and_historical_access(self):
        self._put("alpha/doc.md", "orchid token alpha")
        store.init(self.root, "rev033", policy_for())
        app = Librarian("rev033")
        app.scan(True)
        app.project_root("alpha", "alpha")
        hit = app.search("orchid", project="alpha")["hits"][0]

        g_info = scope.grant_project(app.ws, "alpha", "agent-x", scope="read", reason="temp")
        with app.ws.database() as db:
            g = store.current(db)
            self.assertTrue(scope.permitted(db, g, "alpha", hit["revision_id"], grantee="agent-x"))

        scope.revoke_project_grant(app.ws, g_info["grant_id"], reason="done")
        with app.ws.database() as db:
            self.assertFalse(scope.permitted(db, g, "alpha", hit["revision_id"], grantee="agent-x"))
            chk = scope.check_project_grant(db, "alpha", grantee="agent-x", generation=g)
            self.assertFalse(chk["allowed"])

    def test_out_of_scope_link_never_leaks_target(self):
        self._put("alpha/a.md", "sparrow alpha")
        self._put("beta/private_note.md", "sparrow beta_private_payload")
        store.init(self.root, "lnk033", policy_for())
        app = Librarian("lnk033")
        app.scan(True)
        app.project_root("alpha", "alpha")
        app.project_root("beta", "beta")

        a_hit = app.search("sparrow", project="alpha")["hits"][0]
        b_hit = app.search("sparrow", project="beta")["hits"][0]
        app.relate(a_hit["revision_id"], b_hit["revision_id"], "references", "cross link")

        with app.ws.database() as db:
            g = store.current(db)
            self.assertFalse(scope.permitted(db, g, "alpha", b_hit["revision_id"]))

        rel = app.related(a_hit["document_id"], project="alpha")
        blob = str(rel)
        self.assertNotIn("beta/private_note.md", blob)
        self.assertNotIn("beta_private_payload", blob)

    def test_freshness_detects_added_and_modified_files(self):
        self._put("alpha/one.md", "initial content")
        store.init(self.root, "fr033", policy_for())
        app = Librarian("fr033")
        app.scan(True)

        with app.ws.database() as db:
            self.assertFalse(scan.check_staleness(db, app.ws)["stale"])

        self._put("alpha/two.md", "new file after scan")
        with app.ws.database() as db:
            self.assertTrue(scan.check_staleness(db, app.ws)["stale"])

        scan.refresh(app.ws)
        with app.ws.database() as db:
            self.assertFalse(scan.check_staleness(db, app.ws)["stale"])

        self._put("alpha/one.md", "modified content")
        with app.ws.database() as db:
            self.assertTrue(scan.check_staleness(db, app.ws)["stale"])


if __name__ == "__main__":
    unittest.main()
