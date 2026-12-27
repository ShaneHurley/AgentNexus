"""M1 behavioral proof: real SQLite schema-15 permitted reuse, revoke, sibling denial, and origin change."""

import os
from pathlib import Path
import tempfile
import unittest

from librarian import api, briefs, scope, store
from librarian.common import Error
from librarian.config import policy_for


class PermittedReuseTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name).resolve()
        self.home = self.base / "home"
        self.root = self.base / "root"
        for sub in ("lib", "dest", "sibling"):
            (self.root / sub).mkdir(parents=True)
        self.method_file = self.root / "lib" / "retry.md"
        self.method_file.write_text(
            "Reset connection between retry attempts only for idempotent requests.\n",
            encoding="utf-8",
        )
        (self.root / "dest" / "app.md").write_text("Dest app.\n", encoding="utf-8")
        (self.root / "sibling" / "other.md").write_text("Sibling app.\n", encoding="utf-8")
        self._old_home = os.environ.get("LIBRARIAN_HOME")
        os.environ["LIBRARIAN_HOME"] = str(self.home)
        store.init(self.root, "ws", policy_for())
        self.app = api.Librarian("ws")
        self.app.scan(True)
        self.app.project_root("lib", "lib")
        self.app.project_root("dest", "dest")
        self.app.project_root("sibling", "sibling")
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            epoch = store.current_policy_epoch(db)
            for p in ("lib", "dest", "sibling"):
                pid = scope._resolve_project_id(db, p)
                db.execute(
                    "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
                    (f"g-read-{p}", pid, "default", "read", epoch, g, "read", "owner", "2026-12-22T00:00:00Z"),
                )

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("LIBRARIAN_HOME", None)
        else:
            os.environ["LIBRARIAN_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_reuse_requires_named_grant_denies_sibling_and_revokes_cleanly(self):
        # Without reuse grant, remembering for dest must fail (read grant is insufficient).
        with self.assertRaises(Error):
            briefs.run(
                self.app.ws, "remember", "lib",
                source="lib/retry.md", line=1, kind="method",
                target=None, destination="dest", aliases=["Retry Reset"], approve=None,
            )

        # Grant explicit reuse from lib to dest only.
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            epoch = store.current_policy_epoch(db)
            lib_id = scope._resolve_project_id(db, "lib")
            dest_id = scope._resolve_project_id(db, "dest")
            db.execute(
                "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
                ("g-reuse-dest", lib_id, dest_id, "reuse", epoch, g, "reuse", "owner", "2026-12-22T00:00:00Z"),
            )

        preview = briefs.run(
            self.app.ws, "remember", "lib",
            source="lib/retry.md", line=1, kind="method",
            target=None, destination="dest", aliases=["Retry   Reset"], approve=None,
        )
        briefs.run(
            self.app.ws, "remember", "lib",
            source="lib/retry.md", line=1, kind="method",
            target=None, destination="dest", aliases=["Retry   Reset"], approve=preview["approval"],
        )

        # Normalized query finds the proposal in dest, NOT in sibling.
        hit = briefs.run(self.app.ws, "reuse", "dest", query="retry reset")
        self.assertEqual(len(hit["methods"]), 1)
        self.assertEqual(hit["methods"][0]["status"], "proposal")
        miss = briefs.run(self.app.ws, "reuse", "sibling", query="retry reset")
        self.assertEqual(miss["methods"], [])

        # Editing the origin file suspends delivery immediately.
        self.method_file.write_text("Changed origin content.\n", encoding="utf-8")
        suspended = briefs.run(self.app.ws, "reuse", "dest", query="retry reset")
        self.assertEqual(suspended["methods"], [])

        # Restoring text and revoking grant keeps delivery closed.
        self.method_file.write_text(
            "Reset connection between retry attempts only for idempotent requests.\n",
            encoding="utf-8",
        )
        with self.app.ws.writer(), self.app.ws.database() as db, store.transaction(db, write=True):
            db.execute("UPDATE project_grants SET revoked_g=? WHERE grant_id='g-reuse-dest'", (store.current(db),))
        revoked = briefs.run(self.app.ws, "reuse", "dest", query="retry reset")
        self.assertEqual(revoked["methods"], [])


if __name__ == "__main__":
    unittest.main()
