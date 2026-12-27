# Librarian 1.1.0, job safety: folder names, byte-for-byte copies, chat exports, fast filing.
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from librarian import tidy

REPO = Path(__file__).resolve().parents[1]
SCRIPT = '''
import json, tempfile
from pathlib import Path
from librarian import tidy
with tempfile.TemporaryDirectory() as t:
    kept = {f'Capstone Final Paper Section {i}.docx': 1 for i in range(20000)}
    moves = tidy.propose_moves(Path(t), kept)
    print(json.dumps([len(moves), sorted({m.rsplit('/', 1)[0] for m in moves.values()})]))
'''


def make(root, files):
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(body, bytes):
            path.write_bytes(body)
        else:
            path.write_text(body, encoding='utf-8')


def snapshot(root):
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in Path(root).rglob('*') if p.is_file() and not p.is_symlink()}


def call(*argv):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = tidy.main([str(a) for a in argv])
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else (0 if stop.code is None else 1)
    return code, out.getvalue()


class Safety(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def folder(self, files, name='thing'):
        root = self.base / name
        root.mkdir()
        make(root, files)
        return root

    def copy(self, root):
        dest = self.base / 'out'
        before = snapshot(root)
        code, out = call(root, '--out', dest)
        self.assertEqual(code, 0, out)
        self.assertEqual(snapshot(root), before, 'the original changed')
        return dest

    def find(self, dest, name):
        hits = [p for p in dest.rglob('*') if p.name == name and p.is_file()]
        self.assertEqual(len(hits), 1, f'{name}: {hits}')
        return hits[0]

    def test_plain_folder_keeps_folders_whatever_their_name(self):
        root = self.folder({
            'notes.txt': 'top\n', 'Backups/old plan.txt': 'a', 'Temp/scratch.txt': 'b',
            'Vendor/quote.txt': 'c', 'Build a shed/plan.txt': 'd', 'build/notes.txt': 'e',
            'outputs/chart.txt': 'f', 'Releases/v1.txt': 'g', 'dist/flyer.txt': 'h',
            'target/goal.txt': 'i', 'coverage/policy.txt': 'j', 'venv/readme.txt': 'no pyvenv.cfg here',
        })
        self.assertFalse(tidy.is_project(root))
        kept, left = tidy.survey(root)
        for path in ('notes.txt', 'Backups/old plan.txt', 'Temp/scratch.txt', 'Vendor/quote.txt',
                     'Build a shed/plan.txt', 'build/notes.txt', 'outputs/chart.txt', 'Releases/v1.txt',
                     'dist/flyer.txt', 'target/goal.txt', 'coverage/policy.txt', 'venv/readme.txt'):
            self.assertIn(path, kept, f'{path} was left out: {left}')

    def test_plain_folder_still_leaves_out_dependencies_and_private_files(self):
        root = self.folder({
            'notes.txt': 'top\n', 'node_modules/pkg/index.js': 'x', '__pycache__/a.cpython-312.pyc': 'x',
            'venv/pyvenv.cfg': 'home = /usr/bin\n', 'venv/lib/site.py': 'x', '.tool/config': 'x',
            '.hidden.txt': 'x', '.DS_Store': 'x', 'credentials.json': '{}', 'keys/id_rsa': 'x',
        })
        os.symlink(root / 'notes.txt', root / 'link.txt')
        kept, left = tidy.survey(root)
        self.assertEqual(set(kept), {'notes.txt'}, left)
        for path in ('node_modules', '__pycache__', 'venv', '.tool', '.hidden.txt', '.DS_Store',
                     'credentials.json', 'keys/id_rsa', 'link.txt'):
            self.assertIn(path, left)

    def test_plain_folder_copy_is_byte_for_byte(self):
        files = {
            'trip notes.md': '# Trip\n\nSee [budget](budget.csv), letters-old/copy.txt and /Users' '/alex/Desktop/trip.\n',
            'budget.csv': 'a,b\n1,2\n',
            'letters/draft.txt': 'Dear Sam, see ../letters-old/copy.txt and /Users' '/alex/Documents/letters.\n',
            'letters-old/copy.txt': 'older\n',
            'photo.png': b'\x89PNG\r\n\x1a\n\x00\x00binary',
        }
        root = self.folder(files)
        self.assertFalse(tidy.is_project(root))
        dest = self.copy(root)
        for path, body in files.items():
            raw = body if isinstance(body, bytes) else body.encode('utf-8')
            self.assertEqual(self.find(dest, path.rsplit('/', 1)[-1]).read_bytes(), raw, path)

    def test_project_leaves_out_only_real_build_folders(self):
        root = self.folder({
            'README.md': '# Tool\n', 'pyproject.toml': '', 'main.py': 'print(1)\n',
            'build/lib/x.py': 'x', 'build-esp32/CMakeCache.txt': 'x', 'build-esp32/app.bin': 'x',
            'build_host/CMakeCache.txt': 'x', 'build-notes/ideas.md': '# Ideas\n',
            'Build a shed/plan.md': '# Shed\n', 'buildings/list.md': '# Buildings\n',
            'node_modules/a/index.js': 'x', 'temp/t.txt': 'x',
        })
        self.assertTrue(tidy.is_project(root))
        kept, left = tidy.survey(root)
        for path in ('build', 'build-esp32', 'build_host', 'node_modules', 'temp'):
            self.assertIn(path, left)
        for path in ('main.py', 'build-notes/ideas.md', 'Build a shed/plan.md', 'buildings/list.md'):
            self.assertIn(path, kept, f'{path} was left out: {left}')

    def test_chat_exports_are_never_rewritten(self):
        chats = {
            'chat-with-claude.md': '# Chat\n\nWe moved NOTES.md from /Users' '/alex/work/tool.\n',
            'Conversation 2024.txt': 'Look at NOTES.md in /Users' '/alex/work.\n',
            'transcript.md': 'See [notes](NOTES.md) in /Users' '/alex/x.\n',
            'session.md': 'User: where is NOTES.md?\nAssistant: in /Users' '/alex/work/tool/NOTES.md\n',
        }
        root = self.folder({'README.md': '# Tool\n\nSee NOTES.md.\n', 'pyproject.toml': '',
                            'NOTES.md': '# Notes\n', **chats})
        dest = self.copy(root)
        self.assertIn('docs/NOTES.md', (dest / 'README.md').read_text(encoding='utf-8'))
        for name, body in chats.items():
            self.assertEqual(self.find(dest, name).read_bytes(), body.encode('utf-8'), name)

    def test_filing_20000_names_in_one_family_is_fast(self):
        env = dict(os.environ, PYTHONPATH=str(REPO))
        started = time.monotonic()
        try:
            done = subprocess.run([sys.executable, '-c', SCRIPT], cwd=REPO, env=env, capture_output=True,
                                  text=True, timeout=10)
        except subprocess.TimeoutExpired:
            self.fail('propose_moves took more than 10 seconds for 20,000 names in one family')
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        count, folders = json.loads(done.stdout)
        self.assertEqual(count, 20000)
        self.assertEqual(folders, ['documents/capstone-paper'])


if __name__ == '__main__':
    unittest.main()
