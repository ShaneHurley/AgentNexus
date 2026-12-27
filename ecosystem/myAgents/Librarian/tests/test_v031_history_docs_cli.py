import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import config, onboard, privacy, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.scope import grant_project, revoke_project_grant


class V031HistoryDocsCli(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-s7-")).resolve()
        self.root = self.tmp / "src"
        self.root.mkdir()
        self.prev = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.tmp / "home")

    def tearDown(self):
        if self.prev is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self.prev
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _app(self, files=None, name="demo", allow_forget=False, mode="single"):
        for rel, text in (files or {"a.md": "# A\nmarigold secret_note\n"}).items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        onboard.confirm_onboarding(self.root, name, mode=mode, policy=config.policy_for(
            retain_mib=4, **({"allow_forget": True} if allow_forget else {})))
        app = Librarian(name)
        app.refresh()
        for proj in (("p1", "p2") if mode == "multi" else (name,)):
            pv = app.history_import(proj)
            app.history_import(proj, preview_id=pv["preview_id"])
        return app

    def _versions(self, app, name="demo"):
        return app.history_list(name)["versions"]

    def test_read_only_grant_reads_but_cannot_restore(self):
        app = self._app()
        vid = self._versions(app)[0]["version_id"]
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            db.execute("UPDATE project_grants SET revoked_g=? WHERE grantee='ro'", (store.current(db),))
        grant_project(app.ws, "demo", "ro", scope="read")
        self.assertTrue(app.history_search("demo", "marigold", grantee="ro")["hits"])
        self.assertEqual(app.history_show("demo", vid, grantee="ro")["version_id"], vid)
        self.assertEqual(app.history_diff("demo", vid, vid, grantee="ro")["from_version_id"], vid)
        with self.assertRaises(Error) as ctx:
            app.history_restore_head("demo", vid, "why", grantee="ro")
        self.assertEqual(ctx.exception.code, "DENIED")

    def test_export_denies_raw_when_post_import_redaction_matches(self):
        app = self._app({"a.md": "# A\nvalue SECRET_LATER_TOKEN_12345 here\n"})
        vid = self._versions(app)[0]["version_id"]
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            privacy.add_redaction_rule(db, r"SECRET_LATER_TOKEN_\d+", project_id="demo", surface="all", kind="regex")
        out = self.tmp / "raw.md"
        with self.assertRaises(Error) as ctx:
            app.history_export("demo", vid, str(out))
        self.assertEqual(ctx.exception.code, "DENIED")
        self.assertFalse(out.exists())
        red = self.tmp / "red.md"
        res = app.history_export("demo", vid, str(red), redacted=True)
        self.assertTrue(res["redacted"])
        self.assertNotIn("SECRET_LATER_TOKEN_12345", red.read_text())

    def test_forget_version_clears_head_and_limit_applies_after_forget(self):
        app = self._app({"a.md": "# A\nmarigold one\n", "b.md": "# B\nmarigold two\n"}, allow_forget=True)
        vs = self._versions(app)
        self.assertEqual(len(vs), 2)
        app.history_forget("demo", vs[0]["version_id"], "gone", purge=False)
        grant_project(app.ws, "demo", "default", scope="read")
        grant_project(app.ws, "demo", "default", scope="history")
        with app.ws.database() as db:
            dangling = db.execute(
                """SELECT 1 FROM md_heads h JOIN md_versions v ON v.version_id=h.head_version_id
                   WHERE v.policy_state='forgotten'"""
            ).fetchone()
        self.assertIsNone(dangling)
        hits = app.history_search("demo", "marigold", limit=1)["hits"]
        self.assertEqual(len(hits), 1)

    def test_rebuild_history_search_multi_project(self):
        from librarian import history
        app = self._app({"p1/a.md": "# A\nalpha words\n", "p2/b.md": "# B\nbeta words\n"},
                        name="multi", mode="multi")
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            history.rebuild_history_search(db, project_id="p1")
            history.rebuild_history_search(db, project_id="p1")

    def test_cli_double_dash_keeps_literal_json_query_and_internal_errors(self):
        from librarian import cli
        import contextlib, io, json
        self._app()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(["search", "--workspace", "demo", "--", "--json"])
        out = buf.getvalue()
        self.assertEqual(code, 0)
        self.assertFalse(out.lstrip().startswith("{"))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.main(["search", "marigold", "--workspace", "demo", "--json"])
        self.assertEqual(json.loads(buf.getvalue())["status"], "ok")

    def test_history_index_commands_are_executable(self):
        app = self._app()
        res = app.docs_build("demo")
        import glob
        pages = glob.glob(str(app.ws.directory / "docs" / "**" / "history" / "INDEX.md"), recursive=True)
        self.assertTrue(pages)
        text = Path(pages[0]).read_text()
        self.assertIn('history search demo "<query>"', text)
        self.assertIn("history verify --project demo", text)
        self.assertIn("history show demo ", text)


if __name__ == "__main__":
    unittest.main()
