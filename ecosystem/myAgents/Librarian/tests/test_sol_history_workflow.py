"""Public Markdown import and backup workflow on disposable files."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from librarian import backup, config, onboard
from librarian.api import Librarian
from librarian.common import Error


class PublicHistoryWorkflow(unittest.TestCase):
    def test_review_capture_search_and_restore(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as temp:
            base = Path(temp).resolve()
            root = base / "source"
            root.mkdir()
            old = b"# Decision\r\nOld unique marigold evidence.\r\n"
            (root / "first.md").write_bytes(old)
            (root / "duplicate.md").write_bytes(old)
            with patch.dict(os.environ, {"LIBRARIAN_HOME": str(base / "state")}):
                onboard.confirm_onboarding(root, "demo", mode="single",
                                           policy=config.policy_for(retain_mib=4))
                app = Librarian("demo")
                app.refresh()
                app.grant_project("demo", "default", scope_name="history")
                app.grant_project("demo", "default", scope_name="export")
                preview = app.history_import("demo")
                imported = app.history_import("demo", preview_id=preview["preview_id"])
                self.assertEqual(imported["versions_created"], 2)
                versions = app.history_list("demo")["versions"]
                self.assertEqual({row["rel_path"] for row in versions}, {"first.md", "duplicate.md"})
                self.assertEqual(len({row["content_key"] for row in versions}), 1)
                original_version = next(row["version_id"] for row in versions if row["rel_path"] == "first.md")
                with self.assertRaises(Error):
                    app.history_import("demo", preview_id=preview["preview_id"])

                (root / "first.md").write_bytes(b"# Decision\nNew guidance only.\n")
                app.refresh()
                preview = app.history_import("demo")
                app.history_import("demo", preview_id=preview["preview_id"])
                hits = app.history_search("demo", "marigold")["hits"]
                self.assertTrue(any(original_version in str(hit) for hit in hits))
                backup_dir = base / "backup"
                app.backup(backup_dir)

            restored_root = base / "restored"
            shutil.copytree(root, restored_root)
            with patch.dict(os.environ, {"LIBRARIAN_HOME": str(base / "restored-state")}):
                self.assertTrue(backup.restore(backup_dir, "demo", restored_root)["restored"])
                restored = Librarian("demo")
                self.assertTrue(restored.history_verify("demo", raise_on_error=True)["ok"])
                output = base / "export.md"
                with self.assertRaises(Error) as denied:
                    restored.history_export("demo", original_version, str(output))
                self.assertEqual(denied.exception.code, "DENIED")
                self.assertFalse(output.exists())
                restored.recovery_acknowledge("verified restored backup restrictions in test")
                restored.grant_project("demo","default",scope_name="read")
                restored.grant_project("demo","default",scope_name="export")
                restored.history_export("demo", original_version, str(output))
                self.assertEqual(output.read_bytes(), old)
                with self.assertRaises(Error):
                    restored.history_export("demo", original_version, str(output))
                self.assertEqual(output.read_bytes(), old)


if __name__ == "__main__":
    unittest.main()
