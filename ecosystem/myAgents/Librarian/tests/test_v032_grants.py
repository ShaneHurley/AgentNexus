"""0.3.2 B / D7: an empty grant table grants nothing, and registration obeys grants."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import jobs, server, store
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for


class V032Grants(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nl-v032-grants-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        previous = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.tmp / "home")
        self.addCleanup(lambda: os.environ.__setitem__("LIBRARIAN_HOME", previous) if previous
                        else os.environ.pop("LIBRARIAN_HOME", None))
        root = self.tmp / "repo"
        for name in ("alpha/a.md", "beta/b.md"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(f"{name} falcon note")
        root.chmod(0o700)
        store.init(root, "g", policy_for())
        self.app = Librarian("g")
        self.app.scan(True)

    def call(self, tool, **args):
        return server._call_tool_sync("g", tool, {"workspace_id": "g", **args}, allow_register=True)

    def denied(self, tool, **args):
        with self.assertRaises(Error) as ctx:
            self.call(tool, **args)
        self.assertEqual(ctx.exception.code, "DENIED", str(ctx.exception))
        return ctx.exception

    def count(self, table):
        with self.app.ws.database() as db:
            return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def register(self, path, key, **metadata):
        return dict(relative_path=path, metadata=metadata, idempotency_key=key)

    def test_nexus_context_and_expansion_use_named_principal(self):
        grant = self.app.grant_project("alpha", "agent-nexus", reason="research")
        def call(tool, **kw):
            return server._call_tool_sync("g", tool, {"workspace_id":"g", **kw}, principal="agent-nexus")
        with self.assertRaises(Error):
            self.call("search", query="falcon", project="alpha")
        result = call("build_context", task="falcon", recipe="reuse", budget=16384, project="alpha")
        self.assertTrue(result["packet_id"])
        params = dict(packet_id=result["packet_id"], focus="falcon", additional_budget=8192)
        self.assertTrue(call("expand_context", **params))
        self.app.revoke_project_grant(grant["grant_id"], reason="end")
        with self.assertRaises(Error):
            call("expand_context", **params)

    def test_empty_grants_deny_and_name_the_recovery_command(self):
        error = self.denied("search", query="falcon", project="alpha")
        self.assertIn("grant-project", str(error))
        self.denied("workspace_status")
        self.denied("search", query="falcon")
        self.denied("register_artifact", **self.register("alpha/a.md", "k0", project="alpha"))
        self.assertEqual(self.count("jobs") - self.count("artifacts"), 1)  # only the setup scan
        self.app.grant_project("alpha", "default", reason="recover")
        self.assertTrue(self.call("search", query="falcon", project="alpha"))

    def test_registration_denials_create_nothing(self):
        self.app.grant_project("alpha", "default", reason="alpha only")
        before = self.count("jobs"), self.count("requests")
        self.denied("register_artifact", **self.register("alpha/a.md", "k1", project="ghost"))
        self.denied("register_artifact", **self.register("alpha/a.md", "k2", project="beta"))
        self.denied("register_artifact", **self.register("beta/b.md", "k3", project="alpha"))
        self.denied("register_artifact", **self.register("alpha/a.md", "k4", refs=["beta/b.md"]))
        self.assertEqual((self.count("jobs"), self.count("requests")), before)

    def test_allowed_registration_applies_and_revocation_blocks_a_queued_one(self):
        grant = self.app.grant_project("alpha", "default", reason="alpha")
        job = self.call("register_artifact", **self.register("alpha/a.md", "ok", project="alpha"))
        jobs.run_job(self.app.ws, job["job_id"])
        self.assertEqual(self.count("artifacts"), 1)
        queued = self.call("register_artifact", **self.register("alpha/a.md", "later", project="alpha"))
        self.app.revoke_project_grant(grant["grant_id"], reason="revoked before apply")
        with self.assertRaises(Error):
            jobs.run_job(self.app.ws, queued["job_id"])
        self.assertEqual(self.count("artifacts"), 1)

    def test_folder_without_subprojects_can_be_named_and_granted(self):
        flat = self.tmp / "flat"
        flat.mkdir(mode=0o700)
        (flat / "note.md").write_text("osprey note")
        store.init(flat, "f", policy_for())
        app = Librarian("f")
        app.scan(True)
        app.project_root(".", "everything")
        app.grant_project("everything", "default", reason="whole folder")
        found = server._call_tool_sync("f", "search", {"workspace_id": "f", "query": "osprey",
                                                      "project": "everything"})
        self.assertTrue(found["hits"])


if __name__ == "__main__":
    unittest.main()
