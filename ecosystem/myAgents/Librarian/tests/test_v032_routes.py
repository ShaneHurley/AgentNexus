"""0.3.2 B: every MCP tool obeys empty, partial and revoked grants, and forgetting. Synthetic data."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import records, scope, server, store
from librarian.api import Librarian
from librarian.common import Error, packed
from librarian.config import policy_for

ALPHA, BETA, GONE = "zqalphaphrase1183", "zqbetaphrase7742", "zqforgottenphrase5059"
BETA_MARKS = (BETA, "beta/")
# Unscoped reads that filter by grant may answer a revoked caller with nothing instead of DENIED.
EMPTY_OK = {"search": '"hits":[]', "lookup": '"hits":[]', "get_project_map": '"entries":[]'}


class RouteMatrix(unittest.TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="nl-v032-routes-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        previous = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(tmp / "home")
        self.addCleanup(lambda: os.environ.__setitem__("LIBRARIAN_HOME", previous) if previous
                        else os.environ.pop("LIBRARIAN_HOME", None))
        self.root = root = tmp / "repo"
        self.files = {
            "alpha/a.md": f"# alpha\nfalcon {ALPHA} version one\n",
            "alpha/gone.md": f"# gone\nfalcon {GONE} one\n",
            "beta/b.md": f"# beta\nfalcon {BETA} version one\n",
        }
        for name, text in self.files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text)
        (root / "docs/inbox").mkdir(parents=True)
        root.chmod(0o700)
        store.init(root, "m", policy_for(allow_forget=True, retain_history=True))
        self.app = Librarian("m")
        self.app.scan(True)
        self.versions = {}
        self.import_history()
        for name, text in self.files.items():
            (root / name).write_text(text.replace("one", "two"))
        self.job_id = self.app.scan(True)["job_id"]
        self.import_history()
        with self.app.ws.database() as db:
            g = store.current(db)
            self.projects = sorted(scope.canonical_projects(db, g))
            self.docs = {r["path"]: (r["doc"], r["rev"]) for r in db.execute(
                "SELECT path,doc,rev FROM visible_members WHERE g=? AND status='indexed'", (g,))}
        self.tasks, self.packets = {}, {}
        for key, project, path in (("alpha", "alpha", "alpha/a.md"), ("beta", "beta", "beta/b.md"),
                                   ("gone", "alpha", "alpha/gone.md")):
            phrase = {"alpha": ALPHA, "beta": BETA, "gone": GONE}[key]
            self.tasks[key] = records.handoff(self.app.ws, {
                "project": project, "goal": f"{key} falcon work", "next": f"check {phrase}",
                "refs": [path]}, f"h-{key}")
        for key in ("alpha", "beta"):
            self.packets[key] = self.app.context("falcon", "reuse", 8192, project=key)["packet_id"]

    def import_history(self):
        for project in ("alpha", "beta"):
            preview = self.app.history_import(project)
            self.app.history_import(project, preview_id=preview["preview_id"])
            for row in self.app.history_list(project)["versions"]:
                ids = self.versions.setdefault(row["rel_path"], [])
                if row["version_id"] not in ids:
                    ids.append(row["version_id"])

    def grant(self, *projects):
        return [self.app.grant_project(p, "default", scope_name=s, reason="test")["grant_id"]
                for p in projects for s in ("read", "history")]

    def cases(self, key):
        """tool -> argument sets aimed at one of alpha, beta or gone (the forgotten alpha file)."""
        project = "beta" if key == "beta" else "alpha"
        path = {"alpha": "alpha/a.md", "beta": "beta/b.md", "gone": "alpha/gone.md"}[key]
        doc, rev = self.docs[path]
        old, new = self.versions[path][0], self.versions[path][-1]
        task = self.tasks[key]
        packet = self.packets[project]
        handle = {"document_id": doc, "revision_id": rev}
        return {
            "workspace_status": [{}],
            "job_status": [{"job_id": self.job_id}],
            "search": [{"query": "falcon", "project": project}],
            "lookup": [{"query": "falcon", "project": project},
                       {"query": path, "mode": "exact", "project": project},
                       {"query": "falcon", "mode": "history", "project": project}],
            "get_document": [handle, {**handle, "project": project}],
            "get_project_map": [{"project": project}],
            "get_related": [{"document_id": doc}, {"document_id": doc, "project": project}],
            "build_context": [{"task": "falcon work", "recipe": recipe, "budget": 16384, "project": project}
                              for recipe in ("reuse", "continuation", "current_state")],
            "expand_context": [{"packet_id": packet, "focus": "falcon", "additional_budget": 8192}],
            "check_task": [{"project": project, "task_id": task["task_id"], "event_id": task["event_id"]}],
            "history_search": [{"project": project, "query": "falcon"}],
            "history_show": [{"project": project, "version_id": v} for v in (old, new)],
            "history_diff": [{"project": project, "from_version_id": old, "to_version_id": new}],
            "docs_status": [{"project": project}],
            "propose_reorganization": [{"scope": "docs/inbox"}],
            "register_artifact": [{"relative_path": path, "metadata": {"project": project},
                                   "idempotency_key": f"reg-{key}"}],
        }

    UNSCOPED = [
        ("search", {"query": "falcon"}), ("lookup", {"query": "falcon"}),
        ("lookup", {"query": "falcon", "mode": "history"}), ("get_project_map", {}),
        ("build_context", {"task": "falcon work", "recipe": "reuse", "budget": 16384}),
        ("docs_status", {}),
    ]

    def call(self, tool, args):
        """Return (error code or None, everything the caller would see)."""
        try:
            value = server._call_tool_sync("m", tool, {"workspace_id": "m", **args}, allow_register=True)
        except Error as error:
            return error.code, packed({"message": str(error), "details": error.details})
        if hasattr(value, "model_dump"):
            value = value.model_dump(mode="json")
        return None, packed(value)

    def clean(self, output, marks):
        for mark in marks:
            self.assertNotIn(mark, output)

    def test_every_tool_has_a_case(self):
        for allow in (False, True):
            self.assertEqual(set(server.tools_for(allow)) - set(self.cases("alpha")), set())

    def test_no_grants_denies_every_tool(self):
        calls = [(t, a) for t, sets in self.cases("alpha").items() for a in sets] + self.UNSCOPED
        for tool, args in calls:
            with self.subTest(tool=tool, args=args):
                code, output = self.call(tool, args)
                self.assertEqual(code, "DENIED", output[:300])
                self.clean(output, (ALPHA, GONE, *BETA_MARKS))

    def test_alpha_grant_never_shows_beta(self):
        self.grant("alpha")
        # Granting changes the policy epoch, so the earlier alpha packet is stale by design.
        self.packets["alpha"] = self.app.context("falcon", "reuse", 8192, project="alpha")["packet_id"]
        reached = set()
        calls = [(t, a) for t, sets in self.cases("alpha").items() for a in sets] + self.UNSCOPED
        for tool, args in calls:
            with self.subTest(target="alpha", tool=tool, args=args):
                code, output = self.call(tool, args)
                self.clean(output, BETA_MARKS)
                if code is None:
                    reached.add(tool)
        with self.subTest("positive control"):
            workspace_wide = {"workspace_status", "job_status", "propose_reorganization"}
            self.assertEqual(set(self.cases("alpha")) - workspace_wide - reached, set())
        for tool, sets in self.cases("beta").items():
            for args in sets:
                with self.subTest(target="beta", tool=tool, args=args):
                    code, output = self.call(tool, args)
                    self.clean(output, BETA_MARKS)
                    self.assertEqual(code, "DENIED", output[:300])
        # Beta handles presented under the granted project name.
        cross = [(t, {**a, "project": "alpha"}) for t, sets in self.cases("beta").items() for a in sets
                 if t in ("get_document", "get_related", "check_task", "history_show", "history_diff")]
        for tool, args in cross:
            with self.subTest(target="beta as alpha", tool=tool, args=args):
                code, output = self.call(tool, args)
                self.clean(output, BETA_MARKS)
                self.assertIsNotNone(code, output[:300])

    def test_revoked_grant_denies_every_tool(self):
        grants = self.grant("alpha")
        self.packets["alpha"] = self.app.context("falcon", "reuse", 8192, project="alpha")["packet_id"]
        for grant_id in grants:
            self.app.revoke_project_grant(grant_id, reason="test revoke")
        for tool, sets in self.cases("alpha").items():
            for args in sets:
                with self.subTest(tool=tool, args=args):
                    code, output = self.call(tool, args)
                    self.clean(output, (ALPHA, GONE, *BETA_MARKS))
                    self.assertEqual(code, "DENIED", output[:300])
        for tool, args in self.UNSCOPED:
            with self.subTest(tool=tool, args=args):
                code, output = self.call(tool, args)
                self.clean(output, (ALPHA, GONE, *BETA_MARKS))
                if code is None and tool in EMPTY_OK:
                    self.assertIn(EMPTY_OK[tool], output)
                else:
                    self.assertEqual(code, "DENIED", output[:300])

    def test_forgotten_file_phrase_never_returns(self):
        self.grant(*self.projects)
        cases = self.cases("gone")
        self.assertIn(GONE, self.call("get_document", cases["get_document"][0])[1], "positive control")
        preview = self.app.forget_preview("alpha", "path", "alpha/gone.md")
        self.app.forget("alpha", "path", "alpha/gone.md", "synthetic", preview_id=preview["preview_id"])
        self.grant(*self.projects)
        unscoped = self.UNSCOPED + [("expand_context", self.cases("alpha")["expand_context"][0])]
        for phase in ("after forget", "after rescan"):
            if phase == "after rescan":
                self.job_id = self.app.scan(True)["job_id"]
            calls = [(t, a) for t, sets in cases.items() for a in sets] + unscoped
            calls += [(t, a) for t, sets in self.cases("alpha").items() for a in sets]
            for tool, args in calls:
                with self.subTest(phase=phase, tool=tool, args=args):
                    self.clean(self.call(tool, args)[1], (GONE,))
        with self.subTest("granted alpha still readable"):
            self.assertIn(ALPHA, self.call("search", {"query": "falcon", "project": "alpha"})[1])


if __name__ == "__main__":
    unittest.main()
