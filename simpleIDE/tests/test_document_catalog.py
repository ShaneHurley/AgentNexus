import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools/document_catalog.py"


class DocumentCatalog(unittest.TestCase):
    def test_versions_tagging_lookup_and_restore(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            db = root / "papers.sqlite"
            doc = root / "paper.md"
            original = b"# Decision\r\n\r\n  exact whitespace  \r\n"

            def run(*args, ok=True):
                result = subprocess.run([sys.executable, str(TOOL), "--db", str(db), *args],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, ok, result.stderr)
                return result.stdout

            doc.write_bytes(original)
            first = run("import", doc, "--tag", "primary").split()[0]
            run("tag", "P1", "pin", "PIN")
            run("import", doc)
            doc.write_text("# Changed\nNew version")
            second = run("import", doc).split()[0]
            self.assertNotEqual(first, second)
            self.assertIn("P1 note", run("catalog", "--tag", "PIN"))
            self.assertIn("P1 note", run("search", "whitespace"))
            self.assertIn("exact whitespace", run("show", "P1"))
            run("restore", first, doc, ok=False)
            restored = root / "old.md"
            run("restore", first, restored)
            self.assertEqual(restored.read_bytes(), original)
            with sqlite3.connect(db) as con:
                self.assertEqual(con.execute("select count(*) from rec").fetchone()[0], 2)
                self.assertEqual(con.execute("select tags from rec where id=1").fetchone()[0], "md primary pin")
