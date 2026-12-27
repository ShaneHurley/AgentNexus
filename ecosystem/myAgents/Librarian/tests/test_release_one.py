"""Installed and source regression cases for the release-one branch."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from librarian import store, scope
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for


class ProjectCase(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(prefix="release one café ")
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name).resolve()
        self.root = self.tmp / "project"
        env = patch.dict(os.environ, LIBRARIAN_HOME=str(self.tmp / "catalog"))
        env.start()
        self.addCleanup(env.stop)
        self.put("alpha/readme.md", "# Public\nRecovery trial\n")
        self.put("beta/unrelated.md", "# Unrelated\n")
        store.init(self.root, "trial", policy_for())
        self.app = Librarian("trial")
        self.app.scan(True)
        for p in ("alpha", "beta"):
            self.app.project_root(p, p)
        self.app.scan(True)
        self.grant = self.app.grant_project("alpha", "default")

    def put(self, name, body):
        f = self.root / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
        return f

    def preview(self):
        res = self.app.layout("alpha", dry_run=True)
        files = list(Path(res["output_dir"]).iterdir())
        self.assertEqual(len(files), 7)
        for token in ("beta", "unrelated", "sibling-only"):
            self.assertNotIn(token, json.dumps(res))
            for f in files:
                self.assertNotIn(token, f.read_text(), f.name)
        self.assertIn("alpha/readme.md", Path(res["rows_path"]).read_text())
        return res

    def test_layout_scope(self):
        before = self.preview()
        self.put("beta/sibling-only.md", "updated")
        self.assertEqual(before["plan_digest"], self.preview()["plan_digest"])
        self.app.scan(True)
        self.assertEqual(before["plan_digest"], self.preview()["plan_digest"])
        scope.revoke_project_grant(self.app.ws, self.grant["grant_id"])
        with self.assertRaises(Error):
            self.preview()

    def add_record(self, **kw):
        from librarian.briefs import run
        fields = dict(source="alpha/readme.md", line=2, kind="fact", aliases=[],
                      target=None, destination=None, **{})
        fields.update(kw)
        p = run(self.app.ws, "remember", "alpha", approve=None, **fields)
        self.assertFalse(p["stored"])
        return run(self.app.ws, "remember", "alpha", approve=p["approval"], **fields)["id"]

    def test_limited_reuse(self):
        from librarian.briefs import run
        ws = self.app.ws
        self.app.grant_project("beta","default")
        fields = dict(kind="method", destination="beta", aliases=["offline", "retry"])
        with self.assertRaises(Error):
            self.add_record(**fields)
        grant = self.app.grant_project("alpha","beta",scope_name="reuse")
        self.add_record(**fields)
        hit = run(ws,"reuse","beta",query="RETRY")
        self.assertEqual(hit, {"methods":[{"status":"proposal","text":"Recovery trial"}]})
        self.assertEqual(run(ws,"reuse","alpha",query="retry")["methods"], [])
        self.app.revoke_project_grant(grant["grant_id"])
        self.assertEqual(run(ws,"reuse","beta",query="retry")["methods"], [])
        self.app.grant_project("alpha","beta",scope_name="reuse")
        self.assertEqual(run(ws,"reuse","beta",query="retry")["methods"], [])

    def test_documents_and_task_scope(self):
        from librarian.briefs import run
        ws = self.app.ws
        self.put("alpha/guide.md","See report")
        self.app.scan(True)
        item = self.add_record(target="alpha/guide.md")
        task = dict(role="myvoice", goal="Progress update", items=[item], reuse=None)
        packet = run(ws,"task-kit","alpha",**task)
        self.assertEqual(packet["evidence"][0]["text"],"Recovery trial")
        self.assertNotIn("readme.md",json.dumps(packet))
        with self.assertRaises(Error):
            run(ws,"task-kit","alpha",**dict(task,reuse="extra"))
        self.put("alpha/guide.md","Edited version")
        self.assertEqual(run(ws,"drift","alpha")["review_required"][0]["id"],item)
        with self.assertRaises(Error):
            run(ws,"task-kit","alpha",**task)
        run(ws,"withdraw","alpha",item=item)
        self.assertFalse(run(ws,"drift","alpha")["review_required"])

    def test_backup_disables_grants(self):
        from librarian import backup
        folder = self.tmp/"backup"
        self.app.backup(folder)
        self.app.revoke_project_grant(self.grant["grant_id"])
        with patch.dict(os.environ,LIBRARIAN_HOME=str(self.tmp/"restore")):
            backup.restore(folder,"trial",self.root)
            app = Librarian("trial")
            with self.assertRaises(Error):
                app.layout("alpha",dry_run=True)
            app.recovery_acknowledge("verified restored backup restrictions in test")
            app.grant_project("alpha","default")
            self.assertEqual(app.layout("alpha",dry_run=True)["counts_before"]["files"],1)

    def test_export_is_reviewed_and_scope_bound(self):
        import zipfile
        from librarian.briefs import run
        out = self.tmp/"sample.zip"
        def export(approve=None, files=None, audience="review"):
            return run(self.app.ws,"review-export","alpha",output=str(out),audience=audience,
                       files=files or ["alpha/readme.md"],approve=approve)
        with self.assertRaises(Error):
            export()
        self.app.grant_project("alpha","default",scope_name="export")
        with self.assertRaises(Error):
            export(files=["beta/unrelated.md"])
        review = export()
        self.assertFalse(out.exists())
        with self.assertRaises(Error):
            export(review["approval"],audience="public-preview")
        export(review["approval"])
        with zipfile.ZipFile(out) as z:
            self.assertEqual(z.namelist(),["alpha/readme.md"])
            self.assertEqual(z.read("alpha/readme.md"),(self.root/"alpha/readme.md").read_bytes())
        with self.assertRaises(Error):
            export(review["approval"])

    def test_private_pipe_rechecks_and_expires(self):
        from librarian.worker import session
        item = self.add_record()
        def launch():
            return session(self.app.ws,"alpha",ttl=10,role="writer",
                           goal="Draft",items=[item],reuse=None)
        answer = launch()
        self.assertEqual(answer({"op":"read","ref":"E1"})["text"], "Recovery trial")
        with self.assertRaises(Error):
            answer({"op":"read","ref":"beta"})
        with self.assertRaises(Error):
            answer({"op":"brief"})
        with patch("librarian.worker.time.monotonic", return_value=10) as timer:
            answer = launch()
            timer.return_value = 20
            with self.assertRaises(Error):
                answer({"op":"brief"})
        answer = launch()
        self.app.revoke_project_grant(self.grant["grant_id"])
        self.app.grant_project("alpha","default")
        with self.assertRaises(Error):
            answer({"op":"brief"})

    def test_link_review(self):
        from librarian.briefs import run
        self.put("alpha/start.md","[ok](readme.md) [no](absent.md) [skip](../beta/unrelated.md)")
        self.app.scan(True)
        result = run(self.app.ws,"check-links","alpha")
        self.assertEqual(len(result["unresolved"]),2)
        self.assertNotIn("beta",json.dumps(result))

    def test_project_root_grouping(self):
        for name in ("requirements.txt", "archived-progress.md", "agent-plan.md",
                     "board-new/main.py", "board-old/main.py", "audit-01.md"):
            self.put("alpha/"+name, "Test\n")
        self.app.scan(True)
        view = self.preview()
        rows = {r["old"]: r["new"] for r in json.loads(Path(view["rows_path"]).read_text())}
        self.assertEqual(rows["alpha/agent-plan.md"],"alpha/docs/plans/agent-plan.md")
        self.assertEqual(rows["alpha/requirements.txt"],"alpha/requirements.txt")
        self.assertEqual(rows["alpha/archived-progress.md"],"alpha/docs/history/archived-progress.md")
        self.assertEqual(rows["alpha/board-old/main.py"],"alpha/board/board-old/main.py")
