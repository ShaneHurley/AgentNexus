"""v0.3.2 parsers: malformed and hostile synthetic inputs end in a bounded failure."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile
import zlib

from librarian import store
from librarian.api import Librarian
from librarian.config import policy_for
from librarian.extract import extract

ROOT = Path(__file__).resolve().parents[1]
FAILURES = {"parser-failure", "parser-timeout", "malformed-document", "archive-limit", "input-limit",
            "output-limit", "encrypted", "no-extractable-text", "macro-or-script-disallowed"}


def zipped(entries, compression=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return buf.getvalue()


def docx(extra=(), body="synthetic body"):
    from docx import Document
    doc = Document()
    doc.add_paragraph(body)
    buf = io.BytesIO()
    doc.save(buf)
    with zipfile.ZipFile(buf, "a", zipfile.ZIP_DEFLATED) as archive:
        for name, data in extra:
            archive.writestr(name, data)
    return buf.getvalue()


def pdf_with_stream(payload: bytes) -> bytes:
    """A one-page PDF whose content stream is the given FlateDecode payload."""
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 10 10]/Contents 4 0 R>>",
        b"<</Length %d/Filter/FlateDecode>>stream\n" % len(payload) + payload + b"\nendstream",
    ]
    out, offsets = bytearray(b"%PDF-1.7\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<</Size 5/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % start
    return bytes(out)


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="/private/tmp", prefix="nl-v032-parse-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.work = self.base / "work"
        self.work.mkdir()

    def bounded(self, raw, suffix, limit=20):
        start = time.monotonic()
        chunks, reason = extract(raw, suffix, self.work, timeout=limit)
        self.assertLess(time.monotonic() - start, limit + 10)
        self.assertEqual(list(self.work.iterdir()), [], "parser left files behind")
        return chunks, reason

    def rejected(self, cases, suffix):
        for name, raw in cases.items():
            with self.subTest(name):
                chunks, reason = self.bounded(raw, suffix)
                self.assertEqual(chunks, [], reason)
                self.assertIn(reason, FAILURES)


class OfficeTests(Base):
    def test_malformed_pdf(self):
        good = pdf_with_stream(zlib.compress(b"BT ET"))
        self.rejected({
            "empty": b"", "header-only": b"%PDF-1.7\n", "garbage": os.urandom(4096),
            "truncated": good[:len(good) // 2], "bad-flate": pdf_with_stream(b"not zlib at all"),
            "cyclic-pages": good.replace(b"/Kids[3 0 R]", b"/Kids[2 0 R]"),
        }, ".pdf")

    def test_pdf_expansion_bomb_is_bounded(self):
        packer = zlib.compressobj(9)
        block = b" " * (1024 * 1024)
        payload = b"".join(packer.compress(block) for _ in range(400)) + packer.flush()
        self.assertLess(len(payload), 1024**2)
        chunks, reason = self.bounded(pdf_with_stream(payload), ".pdf")
        self.assertEqual(chunks, [])
        self.assertIn(reason, FAILURES)

    def test_malformed_docx_and_zip(self):
        good = docx()
        self.rejected({
            "empty": b"", "garbage": os.urandom(4096), "truncated": good[:len(good) // 2],
            "empty-zip": zipped([]), "not-word": zipped([("a.txt", b"hi")]),
            "bad-xml": zipped([("[Content_Types].xml", b"<<<"), ("word/document.xml", b"<<<")]),
            "nested-zip": zipped([("inner.zip", zipped([("x", b"y")]))]),
        }, ".docx")

    def test_docx_path_like_entries_and_expansion_ratio(self):
        self.rejected({
            "parent": docx([("../escape.txt", b"x")]),
            "deep-parent": docx([("word/../../escape.txt", b"x")]),
            "absolute": docx([("/private/tmp/nl-v032-escape.txt", b"x")]),
            "backslash": docx([("word\\..\\escape.txt", b"x")]),
            "ratio": docx([("word/bomb.xml", b"\0" * (19 * 1024**2))]),
            "total": docx([(f"word/pad{i}.xml", b"\0" * (19 * 1024**2)) for i in range(6)]),
            "entry-count": docx([(f"word/e{i}.xml", b"x") for i in range(1100)]),
        }, ".docx")
        self.assertFalse(Path("/private/tmp/nl-v032-escape.txt").exists())
        self.assertFalse((self.base / "escape.txt").exists())

    def test_docx_link_entries_and_external_targets_are_not_followed(self):
        secret = self.base / "outside.txt"
        secret.write_text("OUTSIDE_CANARY_V032")
        buf = io.BytesIO(docx())
        with zipfile.ZipFile(buf, "a") as archive:
            link = zipfile.ZipInfo("word/link")
            link.create_system = 3
            link.external_attr = 0o120777 << 16
            archive.writestr(link, str(secret))
        xxe = (f'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file://{secret}">]>'
               '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>')
        source = zipfile.ZipFile(io.BytesIO(docx()))
        entity = zipped([(n, xxe if n == "word/document.xml" else source.read(n)) for n in source.namelist()])
        for name, raw in (("symlink-entry", buf.getvalue()), ("external-entity", entity)):
            with self.subTest(name):
                chunks, _ = self.bounded(raw, ".docx")
                self.assertNotIn("OUTSIDE_CANARY_V032", repr(chunks))


class TextTests(Base):
    def child(self, code, limit):
        """Run in a child so a hang or crash cannot take down the test runner."""
        try:
            done = subprocess.run(
                [sys.executable, "-c", "from librarian.extract import extract\n" + code],
                cwd=ROOT, capture_output=True, text=True, timeout=limit,
                env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
            )
        except subprocess.TimeoutExpired:
            self.fail(f"parser did not finish within {limit}s")
        self.assertEqual(done.returncode, 0, done.stderr[-600:])

    def test_malformed_text_is_bounded(self):
        for name, raw, suffix in (("bad-utf8", b"\xff\xfe\x00", ".md"), ("nul", b"a\0b", ".txt"),
                                  ("syntax", b"def (:\n", ".py")):
            with self.subTest(name):
                self.bounded(raw, suffix)

    def test_deeply_nested_python_does_not_crash(self):
        for name, expr in (("unary", "'-' * 500000 + '1'"), ("not", "'not ' * 200000 + 'x'"),
                           ("binop", "'1+' * 400000 + '1'"), ("parens", "'(' * 500000")):
            with self.subTest(name):
                self.child(f"extract(('x = ' + {expr}).encode(), '.py', '.')", 30)

    def test_markdown_long_whitespace_heading_does_not_hang(self):
        # 400 KB, well under the input limit
        self.child("extract(b'# a' + b' ' * 400000 + b'b\\n', '.md', '.')", 20)


class SourceLinkTests(Base):
    def test_source_symlinks_and_hardlinks_are_not_followed(self):
        outside = self.base / "outside"
        outside.mkdir()
        (outside / "secret.md").write_text("# s\nOUTSIDE_CANARY_V032\n")
        (outside / "hard.md").write_text("# h\nHARDLINK_CANARY_V032\n")
        root = self.base / "root"
        (root / "p").mkdir(parents=True)
        (root / "p/ok.md").write_text("# ok\nINSIDE_MARK\n")
        (root / "p/bundle.zip").write_bytes(zipped([("../x.md", b"ZIP_CANARY_V032")]))
        os.symlink(outside / "secret.md", root / "p/file-link.md")
        os.symlink(outside, root / "p/dir-link")
        os.symlink(root / "p", root / "p/loop")
        os.link(outside / "hard.md", root / "p/hard.md")
        with patch.dict(os.environ, {"LIBRARIAN_HOME": str(self.base / "state")}):
            store.init(root, "links", policy_for())
            app = Librarian("links")
            app.scan(True)
            with app.ws.database() as db:
                dump = "\n".join(db.iterdump())
                status = dict(db.execute("SELECT path, status FROM member_intervals WHERE to_g IS NULL"))
        self.assertIn("INSIDE_MARK", dump)
        for canary in ("OUTSIDE_CANARY_V032", "HARDLINK_CANARY_V032", "ZIP_CANARY_V032"):
            self.assertNotIn(canary, dump)
        for path in ("p/file-link.md", "p/dir-link", "p/loop", "p/hard.md"):
            self.assertNotEqual(status.get(path), "indexed", path)
        self.assertFalse([p for p in status if p.startswith(("p/dir-link/", "p/loop/"))])


if __name__ == "__main__":
    unittest.main()
