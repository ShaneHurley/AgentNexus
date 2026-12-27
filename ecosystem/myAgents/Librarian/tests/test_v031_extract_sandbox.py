import io
from pathlib import Path
import tempfile
import unittest
import zipfile

from librarian.extract import _run_worker, extract
from librarian.extract import worker


def _pdf(mutator=None):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, TextStringObject, ArrayObject, FloatObject
    w = PdfWriter()
    page = w.add_blank_page(width=200, height=200)
    js = DictionaryObject({NameObject("/S"): NameObject("/JavaScript"),
                           NameObject("/JS"): TextStringObject("app.alert(1)")})
    if mutator:
        mutator(w, page, js, DictionaryObject, NameObject, ArrayObject)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def _chained_open(w, page, js, D, N, A):
    first = D({N("/S"): N("/Named"), N("/N"): N("/NextPage"), N("/Next"): w._add_object(js)})
    w._root_object[N("/OpenAction")] = w._add_object(first)


def _page_aa(w, page, js, D, N, A):
    page[N("/AA")] = D({N("/O"): w._add_object(js)})


def _annot(w, page, js, D, N, A):
    from pypdf.generic import FloatObject
    annot = D({N("/Type"): N("/Annot"), N("/Subtype"): N("/Link"),
               N("/Rect"): A([FloatObject(0), FloatObject(0), FloatObject(10), FloatObject(10)]), N("/A"): w._add_object(js)})
    page[N("/Annots")] = A([w._add_object(annot)])


class V031ExtractSandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/private/tmp", prefix="nl-v031-s11-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_benign_pdf_is_not_flagged(self):
        _, reason = extract(_pdf(), ".pdf", self.dir)
        self.assertNotEqual(reason, "macro-or-script-disallowed")

    def test_active_content_variants_rejected(self):
        for name, fn in (("chained_openaction", _chained_open), ("page_aa", _page_aa), ("annot_js", _annot)):
            with self.subTest(name):
                chunks, reason = extract(_pdf(fn), ".pdf", self.dir)
                self.assertEqual(chunks, [])
                self.assertEqual(reason, "macro-or-script-disallowed")

    def _zip(self, names):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n in names:
                z.writestr(n, b"<x/>")
        return buf.getvalue()

    def test_docx_backslash_traversal_rejected(self):
        raw = self._zip(["[Content_Types].xml", "word/foo\\..\\bar.xml"])
        _, reason = extract(raw, ".docx", self.dir)
        self.assertEqual(reason, "archive-limit")

    def test_docx_real_decompressed_cap(self):
        raw = self._zip(["word/document.xml"])
        with unittest.mock.patch.object(worker, "MAX_ARCHIVE", 2):
            with self.assertRaises(ValueError):
                list(worker.office(raw, ".docx"))

    def test_audit_hook_blocks_spawn_fork_dlopen_and_writes(self):
        for event, args in (("os.posix_spawn", ()), ("os.fork", ()), ("ctypes.dlopen", ("x",)),
                            ("open", ("/tmp/x", "w", 0)), ("open", ("/tmp/x", None, 0o1)),
                            ("subprocess.Popen", ())):
            with self.subTest(event=event):
                with self.assertRaises(PermissionError):
                    worker.deny_dispatch(event, args)
        worker.deny_dispatch("open", ("/tmp/x", "r", 0))  # reads stay allowed

    def test_watchdog_kills_over_rss_and_output_cap(self):
        raw = _pdf()
        rc, out = _run_worker(raw, ".pdf", self.dir, 30, rss_limit=1)
        self.assertEqual((rc, out), (1, None))
        rc, out = _run_worker(raw, ".pdf", self.dir, 30, output_limit=1)
        self.assertEqual((rc, out), (1, None))
        rc, out = _run_worker(raw, ".pdf", self.dir, 30)
        self.assertEqual(rc, 0)
        self.assertTrue(out)


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()
