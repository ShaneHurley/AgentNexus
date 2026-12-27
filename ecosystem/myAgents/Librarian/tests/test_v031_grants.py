"""Wave 1 Task 1 tests (B03, B15): unified project_grants, policy_epoch, and onboarding semantics."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from librarian import context, onboard, privacy, scan, scope, store
from librarian.api import Librarian
from librarian.common import Error, utc
from librarian.config import policy_for


class V031GrantsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-grants-"))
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

    def put(self, rel: str, text: str = "sample content") -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def _open_multi_ws(self):
        self.put("alpha/a.md", "alpha architectural note")
        self.put("beta/b.md", "beta architectural note")
        self.put("unregistered_gamma/g.md", "gamma architectural note")
        store.init(self.root, "ws1", policy_for())
        app = Librarian("ws1")
        app.scan(True)
        return app

    def test_unregistered_project_fails_closed_when_grants_exist(self):
        app = self._open_multi_ws()
        scope.grant_project(app.ws, "alpha", "default", scope="read", reason="allow alpha")
        with app.ws.database() as db:
            latest = store.current(db)
            self.assertTrue(scope.has_active_grant(db, "alpha", grantee="default", scope="read"))
            self.assertTrue(privacy.has_active_grant(db, "alpha", grantee="default", scope="read"))
            self.assertFalse(scope.has_active_grant(db, "unregistered_gamma", grantee="default", scope="read"))
            self.assertFalse(privacy.has_active_grant(db, "unregistered_gamma", grantee="default", scope="read"))
            with self.assertRaises(Error) as ctx:
                scope.require_project_grant(db, "unregistered_gamma", grantee="default", scope="read")
            self.assertEqual(ctx.exception.code, "DENIED")
            with self.assertRaises(Error) as ctx2:
                context._check_project_access(db, "unregistered_gamma", latest)
            self.assertEqual(ctx2.exception.code, "DENIED")

    def test_policy_epoch_bump_invalidates_stale_grants_everywhere(self):
        app = self._open_multi_ws()
        scope.grant_project(app.ws, "alpha", "default", scope="read", reason="epoch 1 grant")
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            store.advance_policy_epoch(db, app.ws, "policy rotated")
            latest = store.current(db)
            chk = scope.check_project_grant(db, "alpha", grantee="default", scope="read")
            self.assertFalse(chk["allowed"])
            self.assertEqual(chk["reason"], "policy_epoch_mismatch")
            self.assertFalse(privacy.has_active_grant(db, "alpha", grantee="default", scope="read"))
            with self.assertRaises(Error) as ctx:
                context._check_project_access(db, "alpha", latest)
            self.assertEqual(ctx.exception.code, "DENIED")
            with self.assertRaises(Error) as ctx2:
                scope.require_project_grant(db, "alpha", grantee="default", scope="read")
            self.assertEqual(ctx2.exception.code, "DENIED")

    def test_all_scope_rejected_as_argument_and_db_row(self):
        app = self._open_multi_ws()
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            epoch = store.current_policy_epoch(db)
            scope.ensure_project(db, "alpha", canonical_name="alpha", generation=g)
            db.execute(
                "INSERT INTO project_grants VALUES('gr-all','alpha','default','all',?,?,NULL,'bad scope','op',?)",
                (epoch, g, utc()),
            )
            self.assertFalse(privacy.has_active_grant(db, "alpha", grantee="default", scope="read"))
            self.assertFalse(privacy.has_active_grant(db, "alpha", grantee="default", scope="export"))
            self.assertFalse(scope.has_active_grant(db, "alpha", grantee="default", scope="read"))
            with self.assertRaises(Error) as ctx:
                scope.require_project_grant(db, "alpha", grantee="default", scope="all")
            self.assertEqual(ctx.exception.code, "INVALID")
            with self.assertRaises(Error) as ctx2:
                privacy.has_active_grant(db, "alpha", grantee="default", scope="all")
            self.assertEqual(ctx2.exception.code, "INVALID")

    def test_canonical_name_and_project_id_resolve_identically(self):
        app = self._open_multi_ws()
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g = store.current(db)
            epoch = store.current_policy_epoch(db)
            scope.ensure_project(db, "proj-alpha-id", canonical_name="alpha_canon", generation=g)
            db.execute(
                "INSERT INTO project_grants VALUES('gr-cid','proj-alpha-id','default','read',?,?,NULL,'cid grant','op',?)",
                (epoch, g, utc()),
            )
        with app.ws.database() as db:
            latest = store.current(db)
            self.assertTrue(scope.has_active_grant(db, "proj-alpha-id", grantee="default", scope="read"))
            self.assertTrue(scope.has_active_grant(db, "alpha_canon", grantee="default", scope="read"))
            self.assertTrue(privacy.has_active_grant(db, "proj-alpha-id", grantee="default", scope="read"))
            self.assertTrue(privacy.has_active_grant(db, "alpha_canon", grantee="default", scope="read"))
            context._check_project_access(db, "proj-alpha-id", latest)
            context._check_project_access(db, "alpha_canon", latest)
        # Revoke via project_id and ensure canonical_name is also denied everywhere.
        scope.revoke_project_grant(app.ws, "gr-cid", reason="revoke")
        with app.ws.database() as db:
            latest = store.current(db)
            self.assertFalse(privacy.has_active_grant(db, "alpha_canon", grantee="default", scope="read"))
            self.assertFalse(privacy.has_active_grant(db, "proj-alpha-id", grantee="default", scope="read"))
            with self.assertRaises(Error) as ctx:
                context._check_project_access(db, "alpha_canon", latest)
            self.assertEqual(ctx.exception.code, "DENIED")

    def test_onboard_emits_owner_grants_and_reonboard_bumps_epoch_invalidates_packets(self):
        self.put("alpha/pyproject.toml", "[project]\nname = 'alpha'\n")
        self.put("alpha/a.py", "def alpha_fn():\n    return 1\n")
        self.put("beta/pyproject.toml", "[project]\nname = 'beta'\n")
        self.put("beta/b.py", "def beta_fn():\n    return 2\n")

        prev1 = onboard.preview_onboarding(self.root, "onb", mode="multi")
        conf1 = onboard.confirm_onboarding(self.root, "onb", preview=prev1, mode="multi")
        app = Librarian("onb")
        with app.ws.database() as db:
            epoch1 = store.current_policy_epoch(db)
            # D07: onboarding MUST NOT emit implicit shared 'default' grants.
            rows = db.execute(
                "SELECT project_id, scope, policy_epoch FROM project_grants WHERE revoked_g IS NULL"
            ).fetchall()
            self.assertEqual(len(rows), 0)
            for pid in conf1["projects"]:
                for sc in ("read", "history", "export"):
                    self.assertFalse(
                        scope.has_active_grant(db, pid, grantee="default", scope=sc),
                        f"Unexpected implicit default grant {sc} for {pid}",
                    )
        # Grant explicitly so re-onboarding epoch bump and packet invalidation are still verified.
        for pid in conf1["projects"]:
            for sc in ("read", "history", "export"):
                app.grant_project(pid, "default", scope_name=sc)

        # Populate a scan and a cached packet before re-onboarding.
        app.scan(True)
        with app.ws.writer(), app.ws.database() as db, store.transaction(db, write=True):
            g_pkt = store.current(db)
            db.execute(
                "INSERT INTO packets VALUES('pkt-1',?,NULL,'ph','task','{}','sha',?,9999999999)",
                (g_pkt, utc()),
            )

        # Re-onboard with changed mode ('single') to force non-idempotent confirm.
        prev2 = onboard.preview_onboarding(self.root, "onb", mode="single", project_name="combined")
        conf2 = onboard.confirm_onboarding(
            self.root, "onb", preview=prev2, mode="single", project_name="combined"
        )
        self.assertFalse(conf2["idempotent"])
        with app.ws.database() as db:
            epoch2 = store.current_policy_epoch(db)
            self.assertGreater(epoch2, epoch1)
            expiry = db.execute("SELECT expiry FROM packets WHERE id='pkt-1'").fetchone()[0]
            self.assertEqual(expiry, 0)
            # active_chunks should reflect new project_id ('combined') after re-onboard.
            chunk_pids = {
                r[0] for r in db.execute("SELECT DISTINCT project_id FROM active_chunks").fetchall()
            }
            self.assertEqual(chunk_pids, {"combined"})
            # component_roots uses project_id, project_roots uses canonical_name.
            cr_pids = {
                r[0] for r in db.execute("SELECT project_id FROM component_roots WHERE to_g IS NULL").fetchall()
            }
            self.assertIn("combined", cr_pids)
            # New owner grants are bound to epoch2; old grants from epoch1 are no longer active.
            self.assertFalse(scope.has_active_grant(db, "combined", grantee="default", scope="read"))
            self.assertFalse(scope.has_active_grant(db, "alpha", grantee="default", scope="read"))
            self.assertFalse(scope.has_active_grant(db, "beta", grantee="default", scope="read"))


if __name__ == "__main__":
    unittest.main()
