"""0.3.2 E: cleanup survives a kill, and rollback never undoes forgetting or other workspaces."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from librarian import privacy, store, upgrade
from librarian.api import Librarian
from librarian.common import Error
from librarian.config import policy_for

GONE = b"zqforgottenphrase4417"


class Killed(BaseException):
    pass


class V032Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nl-v032-recovery-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.tmp / "home")})
        env.start()
        self.addCleanup(env.stop)
        self.app = self.make("p")

    def make(self, name):
        root = self.tmp / name
        (root / "alpha").mkdir(parents=True)
        root.chmod(0o700)
        (root / "alpha/gone.md").write_bytes(b"# gone\n" + GONE + b"\n")
        store.init(root, name, policy_for(allow_forget=True, retain_history=True))
        app = Librarian(name)
        app.scan(True)
        preview = app.history_import("alpha")
        app.history_import("alpha", preview_id=preview["preview_id"])
        return app

    def holding(self):
        return sorted(p.name for p in self.app.ws.directory.glob("catalog.sqlite*")
                      if GONE in p.read_bytes())

    def forget(self):
        version = self.app.history_list("alpha")["versions"][0]["version_id"]
        return self.app.history_forget("alpha", version, "synthetic", purge=True)

    def backup(self):
        with self.app.ws.database() as db:
            return upgrade.backup_attempt(db, self.app.ws.catalog, store.SCHEMA)

    def test_kill_before_compaction_is_finished_on_next_open(self):
        with mock.patch.object(privacy, "compact", side_effect=Killed):
            with self.assertRaises(Killed):
                self.forget()
        self.assertTrue(self.holding(), "positive control")
        store.Workspace("p")
        self.assertEqual(self.holding(), [])

    def test_rollback_keeps_workspaces_registered_later(self):
        self.backup()
        self.make("later")
        upgrade.rollback_upgrade(self.app.ws)
        self.assertEqual(store.Workspace("later").name, "later")

    def test_rollback_refuses_to_bring_back_forgotten_text(self):
        self.backup()
        self.forget()
        with self.assertRaises(Error) as raised:
            upgrade.rollback_upgrade(self.app.ws)
        self.assertEqual(raised.exception.code, "DENIED")
        self.assertEqual(self.holding(), [])

    def test_rollback_applies_current_redaction_to_the_restored_copy(self):
        secret = "zqoldsecretvalue4417"
        (self.tmp / "p/alpha/env.md").write_text(f"DB_PASSWORD={secret}\nkeepme\n")
        with mock.patch.object(privacy, "_KV_SECRET", privacy.re.compile(r"(?!)")):
            self.app.scan(True)
        self.backup()
        upgrade.rollback_upgrade(self.app.ws)
        self.assertEqual([p.name for p in self.app.ws.directory.glob("catalog.sqlite*")
                          if secret.encode() in p.read_bytes()], [])


if __name__ == "__main__":
    unittest.main()
