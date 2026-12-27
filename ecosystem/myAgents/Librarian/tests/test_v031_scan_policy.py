"""Wave 1 Task 4 tests (B04): scan policy propagation, non-regex canary redaction, and office limits."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from librarian import config, scan, store
from librarian.api import Librarian
from librarian.config import policy_for


class V031ScanPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir="/private/tmp", prefix="nl-v031-scan-"))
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

    def put(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_non_regex_canary_redacted_everywhere_and_secret_path_excluded(self):
        canary = "PROJECT_PHOENIX_ZEBRA_999"
        pol = policy_for()
        pol.setdefault("privacy", {})["canaries"] = [canary]
        self.put("proja/notes.md", f"# Notes\n\nInternal marker {canary} stays hidden.\n")
        self.put("proja/cfg.py", f"TAG = '{canary}'\n{canary} = 1\n")
        self.put("proja/specs/api_key.md", "top secret api key material alpha_key_val_888")
        store.init(self.root, "scanpol", pol)
        app = Librarian("scanpol")
        app.scan(True)

        with app.ws.database() as db:
            # Canary must be stored as [redacted:canary] (never plaintext) across all index tables.
            chunk_bodies = [r[0] for r in db.execute("SELECT body FROM chunks").fetchall()]
            self.assertTrue(any("[redacted:canary]" in b for b in chunk_bodies), chunk_bodies)
            self.assertFalse(any(canary in b for b in chunk_bodies), chunk_bodies)

            active_bodies = [r[0] for r in db.execute("SELECT body FROM active_chunks").fetchall()]
            self.assertFalse(any(canary in b for b in active_bodies), active_bodies)

            self.assertEqual(
                db.execute("SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH ?", (canary,)).fetchone()[0],
                0,
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM active_chunks_fts WHERE active_chunks_fts MATCH ?", (canary,)).fetchone()[0],
                0,
            )
            syms = [r[0] for r in db.execute("SELECT raw_symbol FROM symbols").fetchall()]
            self.assertFalse(any(canary in s for s in syms), syms)

            # proja/specs/api_key.md must never be indexed plaintext.
            secret_rows = db.execute(
                "SELECT status, reason FROM visible_members WHERE g=? AND path='proja/specs/api_key.md'",
                (store.current(db),),
            ).fetchall()
            self.assertTrue(
                all(r["status"] != "indexed" for r in secret_rows),
                f"proja/specs/api_key.md was indexed plaintext: {[dict(r) for r in secret_rows]}",
            )
            self.assertEqual(
                db.execute("SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH 'alpha_key_val_888'").fetchone()[0],
                0,
            )

    def test_office_enforces_policy_max_bytes_and_passes_timeout_and_policy(self):
        pol = policy_for()
        pol["trusted_office"] = True
        pol.setdefault("privacy", {})["office_max_bytes"] = 64
        pol["privacy"]["office_timeout_s"] = 7
        big_pdf = self.root / "proja/oversized.pdf"
        big_pdf.parent.mkdir(parents=True, exist_ok=True)
        big_pdf.write_bytes(b"%PDF-1.4\n" + (b"x" * 200))
        small_pdf = self.root / "proja/small.pdf"
        small_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")

        store.init(self.root, "offpol", pol)
        app = Librarian("offpol")

        seen_calls = []
        orig_extract = scan.extract

        def spy_extract(*args, **kwargs):
            seen_calls.append((args, kwargs))
            return orig_extract(*args, **kwargs)

        with mock.patch.object(scan, "extract", spy_extract):
            app.scan(True)

        # Oversized PDF must fail with size-limit instead of reading past office_max_bytes.
        with app.ws.database() as db:
            row = db.execute(
                "SELECT status, reason FROM visible_members WHERE g=? AND path='proja/oversized.pdf'",
                (store.current(db),),
            ).fetchone()
            self.assertEqual(row["status"], "failed")
            self.assertEqual(row["reason"], "size-limit")

        # Small PDF extract call must receive policy, rel_path, trusted_office, and timeout.
        pdf_calls = [(a, kw) for a, kw in seen_calls if len(a) >= 2 and a[1] == ".pdf"]
        self.assertTrue(pdf_calls, f"Expected .pdf extract call, saw {seen_calls}")
        _, kw = pdf_calls[0]
        self.assertEqual(kw.get("rel_path"), "proja/small.pdf")
        self.assertEqual(kw.get("timeout"), 7)
        self.assertEqual(kw.get("trusted_office"), True)
        self.assertIsNotNone(kw.get("policy"))


if __name__ == "__main__":
    unittest.main()
