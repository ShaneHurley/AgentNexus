# Librarian 1.1.0, job search-and-version: --search over records, version 1.1.0.dev1, README.
import contextlib
import io
import tempfile
import tomllib
import unittest
from pathlib import Path

from librarian import tidy

REPO = Path(__file__).resolve().parents[1]


def make(root, files):
    for name, body in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(body, bytes):
            path.write_bytes(body)
        else:
            path.write_text(body, encoding='utf-8')


def call(*argv):
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = tidy.main([str(a) for a in argv])
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else (0 if stop.code is None else 1)
    return code, out.getvalue()


class Search(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def copy(self, name, files):
        root = self.base / name
        root.mkdir()
        make(root, files)
        dest = self.base / f'{name}-copy'
        code, out = call(root, '--out', dest)
        self.assertEqual(code, 0, out)
        return dest

    def shown(self, out, path, copy, without=None):
        hits = [line for line in out.splitlines()
                if path in line and str(copy) in line and not (without and without in line)]
        self.assertTrue(hits, f'{path} in {copy} was not shown:\n{out}')
        return hits[0]

    def test_search_reads_names_descriptions_and_labels_in_every_copy(self):
        home = self.copy('home', {
            'garden/plan.txt': 'Garden plan for the spring beds.\n',
            'kitchen/soup.md': '# Soup\n\nTomato soup with basil.\n',
            'kitchen/zz soup.md': '# Soup\n\nTomato soup with basil.\n',
        })
        notes = self.copy('notes', {'notes/basil.txt': 'Basil grows well in pots.\n'})
        (home / 'kitchen/soup.md').unlink()
        code, out = call('--search', 'BASIL', home, notes)
        self.assertEqual(code, 0, out)
        self.shown(out, 'kitchen/soup.md', home, without='zz soup')
        self.shown(out, 'notes/basil.txt', notes)
        self.assertIn('duplicate of kitchen/soup.md', self.shown(out, 'kitchen/zz soup.md', home))
        self.assertNotIn('garden/plan.txt', out)
        code, out = call('--search', 'spring garden', home)
        self.assertEqual(code, 0, out)
        self.shown(out, 'garden/plan.txt', home)
        code, out = call('--search', 'duplicate', home, notes)
        self.assertEqual(code, 0, out)
        self.shown(out, 'kitchen/zz soup.md', home)
        self.assertNotIn('notes/basil.txt', out)
        code, out = call('--search', 'tomato pots', home, notes)
        self.assertEqual(code, 0, out)
        for path in ('soup.md', 'basil.txt', 'plan.txt'):
            self.assertNotIn(path, out)

    def test_search_refuses_a_folder_without_a_record(self):
        empty = self.base / 'empty'
        empty.mkdir()
        code, _ = call('--search', 'basil', empty)
        self.assertNotEqual(code, 0)

    def test_version_and_readme(self):
        project = tomllib.loads((REPO / 'pyproject.toml').read_text(encoding='utf-8'))['project']
        self.assertEqual(project['version'], '1.1.0.dev1')
        self.assertIn('__version__ = "1.1.0.dev1"', (REPO / 'librarian/__init__.py').read_text(encoding='utf-8'))
        checks = (REPO / 'tests/test_v033_checks.py').read_text(encoding='utf-8')
        self.assertIn('"1.1.0.dev1"', checks)
        self.assertNotIn('"1.0.0.dev1"', checks)
        readme = (REPO / 'README.md').read_text(encoding='utf-8')
        for option in ('--plan', '--apply', '--stale', '--from', '--search'):
            self.assertIn(option, readme)


if __name__ == '__main__':
    unittest.main()
