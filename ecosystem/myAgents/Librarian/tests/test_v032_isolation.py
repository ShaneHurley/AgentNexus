"""0.3.2 D3: text parsing runs in a kernel-confined worker with no in-process fallback."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from librarian import extract as ex
from librarian.extract import extract, text, textclient

PACKAGE = str(Path(__file__).resolve().parents[1])

# Runs the kernel rules alone: no audit hook is installed here.
PROBE = """
import os, socket, subprocess, sys
sys.path.insert(0, sys.argv[1])
from librarian.extract.confine import confine
sibling, target = sys.argv[2], sys.argv[3]
assert open(sibling).read() == "sibling", "positive control"
confine()
def denied(action):
    try:
        action()
    except OSError:
        return True
    return False
print(int(denied(lambda: open(sibling).read())),
      int(denied(lambda: open(target, "w"))),
      int(denied(lambda: socket.socket().connect(("127.0.0.1", 9)))),
      int(denied(os.fork)),
      int(denied(lambda: subprocess.run(["/bin/echo"]))))
"""


@unittest.skipUnless(sys.platform == "darwin", "macOS sandbox")
class V032Isolation(unittest.TestCase):
    def setUp(self):
        textclient._stop()
        self.addCleanup(textclient._stop)

    def test_kernel_denies_reads_writes_network_and_children(self):
        tmp = Path(tempfile.mkdtemp(prefix="nl-v032-iso-")).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "sibling").write_text("sibling")
        done = subprocess.run([sys.executable, "-I", "-B", "-c", PROBE, PACKAGE,
                               str(tmp / "sibling"), str(tmp / "out")],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout.split(), ["1"] * 5, done.stderr)
        self.assertFalse((tmp / "out").exists())

    def test_parsing_does_not_happen_in_the_caller(self):
        with mock.patch.object(text, "text_chunks", side_effect=AssertionError("in-process parse")):
            chunks, reason = extract(b"# title\nbody words\n", ".md", ".")
        self.assertIsNone(reason)
        self.assertIn("body words", chunks[0][1])

    def test_one_worker_serves_many_files_and_survives_being_killed(self):
        extract(b"a = 1\n", ".py", ".")
        first = textclient._worker.process.pid
        extract(b"b = 2\n", ".py", ".")
        self.assertEqual(textclient._worker.process.pid, first)
        textclient._worker.process.kill()
        textclient._worker.process.wait()
        self.assertTrue(extract(b"c = 3\n", ".py", ".")[0])

    def test_broken_worker_fails_closed(self):
        with mock.patch.object(ex, "_TEXT_COMMAND", [sys.executable, "-c", "pass"]):
            self.assertEqual(extract(b"words\n", ".txt", "."), ([], "parser-failure"))

    def test_stuck_worker_is_stopped_at_the_deadline(self):
        with mock.patch.object(ex, "_TEXT_COMMAND", [sys.executable, "-c", "import time; time.sleep(60)"]):
            self.assertEqual(extract(b"x" * 4_000_000, ".txt", ".", timeout=1), ([], "parser-timeout"))
        self.assertIsNone(textclient._worker)

    def test_no_project_source_is_parsed_in_the_caller(self):
        """Symbols and move previews also parse Python; neither may do it in this process."""
        import ast
        from librarian import plans, scan
        source = b"import importlib\nclass Thing:\n    pass\nimportlib.import_module(name)\nP = 'a/b.py'\n"
        with mock.patch.object(ast, "parse", side_effect=AssertionError("in-process parse")):
            rows = scan.extract_symbols_for_revision(
                "m.py", source, [("c", "r", "m.py", 0, '{"kind":"lines","start":1,"end":5}', "", "x")])
            refs = plans._analyze_python_references(source, {"a/b.py"}, {})
        self.assertIn("Thing", [row[1] for row in rows])
        self.assertEqual(refs["inbound"], {"a/b.py"})
        self.assertEqual([d["kind"] for d in refs["dynamic"]], ["dynamic_import"])

    def test_errors_keep_their_reasons(self):
        self.assertEqual(extract(b"a\x00b", ".txt", "."), ([], "binary-text"))
        self.assertEqual(extract(b"\xff\xfe\xfa", ".txt", "."), ([], "invalid-utf8"))


if __name__ == "__main__":
    unittest.main()
