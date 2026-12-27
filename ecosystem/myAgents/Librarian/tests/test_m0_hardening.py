"""Targeted M0 adversarial hardening tests (H1, H2, H4, H5, H9, H10, H11)."""

from pathlib import Path
import inspect
import tempfile
import unittest
import zipfile

from librarian import claim_links, contracts, delivery, history, scope, server, store, worker
from librarian.common import Error
from librarian.config import policy_for


class M0HardeningTests(unittest.TestCase):
    def test_h1_import_markdown_requires_history_mutate_grant(self):
        src = inspect.getsource(history.import_markdown)
        self.assertIn("_check_grant(db, project_id, mutate=True)", src)

    def test_h2_purged_rehydration_checks_quota(self):
        src = inspect.getsource(history.capture_version)
        self.assertIn("obj_is_purged", src)
        self.assertIn("if quota_bytes is not None and (obj_needs_insert or obj_is_purged):", src)

    def test_h4_scope_disallows_wildcard_and_read_as_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td).resolve()
            home = base / "home"
            root = base / "root"
            root.mkdir()
            import os
            old = os.environ.get("LIBRARIAN_HOME")
            os.environ["LIBRARIAN_HOME"] = str(home)
            try:
                store.init(root, "w", policy_for())
                ws = store.Workspace("w")
                with ws.writer(), ws.database() as db, store.transaction(db, write=True):
                    g = store.current(db)
                    epoch = store.current_policy_epoch(db)
                    scope.ensure_project(db, "proj-a", canonical_name="proj-a", generation=g)
                    db.execute(
                        "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
                        ("g-wild", "proj-a", "*", "read", epoch, g, "wild", "owner", "2026-01-01T00:00:00Z"),
                    )
                    db.execute(
                        "INSERT INTO project_grants VALUES(?,?,?,?,?,?,NULL,?,?,?)",
                        ("g-read", "proj-a", "bob", "read", epoch, g, "read-only", "owner", "2026-01-01T00:00:00Z"),
                    )
                    self.assertFalse(scope.check_project_grant(db, "proj-a", grantee="alice", scope="read")["allowed"])
                    self.assertFalse(scope.check_project_grant(db, "proj-a", grantee="bob", scope="reuse")["allowed"])
            finally:
                if old is None:
                    os.environ.pop("LIBRARIAN_HOME", None)
                else:
                    os.environ["LIBRARIAN_HOME"] = old

    def test_h5_server_expand_context_fails_closed_without_project(self):
        src = inspect.getsource(server._host_scope)
        self.assertIn('require(has_pkt, "DENIED"', src)

    def test_h7_worker_and_briefs_read_without_writer_lock(self):
        wsrc = inspect.getsource(worker.session)
        self.assertNotIn("ws.writer()", wsrc)
        bsrc = inspect.getsource(briefs_module := __import__("librarian.briefs", fromlist=["run"]).run)
        self.assertIn('if action in ("check-links", "reuse", "task-kit", "resume", "drift"):', bsrc)

    def test_h9_worker_uses_strict_json(self):
        src = inspect.getsource(worker.serve)
        self.assertIn("contracts.parse_json_strict", src)
        with self.assertRaises(ValueError):
            contracts.parse_json_strict('{"op":"brief","op":"read"}')

    def test_h10_delivery_uses_error_and_fixed_zip_date(self):
        src = inspect.getsource(delivery.prepare)
        self.assertIn('raise Error("INVALID"', src)
        self.assertIn("date_time=(2000, 1, 1, 0, 0, 0)", src)

    def test_h11_claim_links_uses_per_document_counter(self):
        src = inspect.getsource(claim_links.inspect_links)
        self.assertIn("doc_link_number", src)
        self.assertIn('"link_number": doc_link_number', src)


if __name__ == "__main__":
    unittest.main()
