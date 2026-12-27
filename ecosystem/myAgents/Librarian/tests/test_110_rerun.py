# Librarian 1.1.0, job rerun: --from reuses the earlier record; progress; planning grows in proportion.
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
from unittest import mock

from librarian import plan as plan_module
from librarian import tidy

REPO = Path(__file__).resolve().parents[1]
RUN = 'import sys; from librarian import tidy; sys.exit(tidy.main(sys.argv[1:]))'
FILES = {
    'garden/plan.txt': 'plan v1\n',
    'garden/seeds.csv': 'a,b\n',
    'kitchen/recipes.md': '# Recipes\n',
    'kitchen/old menu.txt': 'old\n',
    'letters/note.txt': 'hello\n',
}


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


def read_plan(path):
    lines = [line for line in Path(path).read_text(encoding='utf-8').splitlines()
             if line.strip() and not line.startswith('#')]
    header = lines[0].split('\t')
    return header, [dict(zip(header, line.split('\t'))) for line in lines[1:]]


def write_plan(path, header, rows):
    lines = ['\t'.join(header)] + ['\t'.join(row.get(h, '') for h in header) for row in rows]
    Path(path).write_text('\n'.join(lines) + '\n', encoding='utf-8')


def copied(dest):
    return {p for p in snapshot(dest) if not p.startswith('LIBRARIAN') and p != 'START_HERE.md'}


class Rerun(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def first_copy(self):
        root = self.base / 'thing'
        root.mkdir()
        make(root, FILES)
        plan = self.base / 'plan.tsv'
        code, out = call(root, '--plan', plan)
        self.assertEqual(code, 0, out)
        header, rows = read_plan(plan)
        for row in rows:
            if row['path'] == 'kitchen/old menu.txt':
                row['action'] = 'archive'
            if row['path'] == 'letters/note.txt':
                row['destination'] = 'mail/note.txt'
        write_plan(plan, header, rows)
        copy1 = self.base / 'copy1'
        code, out = call(root, '--apply', plan, '--out', copy1)
        self.assertEqual(code, 0, out)
        return root, copy1

    def test_rerun_carries_choices_hashes_only_changes_and_reports_them(self):
        root, copy1 = self.first_copy()
        (root / 'garden/plan.txt').write_text('plan v2 with more\n', encoding='utf-8')
        (root / 'garden/seeds.csv').unlink()
        (root / 'kitchen/soup.md').write_text('# Soup\n', encoding='utf-8')
        (copy1 / 'kitchen/recipes.md').write_text('# Recipes\n\nMy own edit.\n', encoding='utf-8')
        old = snapshot(copy1)
        calls = []
        real = plan_module.file_hash

        def counting(path):
            calls.append(Path(path).resolve())
            return real(path)

        copy2 = self.base / 'copy2'
        with mock.patch.object(plan_module, 'file_hash', counting):
            code, out = call(root, '--from', copy1, '--out', copy2)
        self.assertEqual(code, 0, out)
        hashed = {p.relative_to(root).as_posix() for p in calls if root in p.parents}
        self.assertEqual(hashed, {'garden/plan.txt', 'kitchen/soup.md'})
        files = copied(copy2)
        for path in ('_archive/kitchen/old menu.txt', 'mail/note.txt', 'kitchen/soup.md', 'garden/plan.txt'):
            self.assertIn(path, files)
        for path in ('kitchen/old menu.txt', 'letters/note.txt', 'garden/seeds.csv'):
            self.assertNotIn(path, files)
        changes = json.loads((copy2 / 'LIBRARIAN/record.json').read_text(encoding='utf-8'))['changes']
        self.assertEqual(sorted(changes['added']), ['kitchen/soup.md'])
        self.assertEqual(sorted(changes['changed']), ['garden/plan.txt'])
        self.assertEqual(sorted(changes['removed']), ['garden/seeds.csv'])
        self.assertEqual(sorted(changes['edited_in_old_copy']), ['kitchen/recipes.md'])
        report = (copy2 / 'LIBRARIAN/CHANGES.md').read_text(encoding='utf-8')
        for name in ('kitchen/soup.md', 'garden/plan.txt', 'garden/seeds.csv', 'kitchen/recipes.md'):
            self.assertIn(name, report)
        self.assertIn('kitchen/recipes.md', out)
        self.assertEqual(snapshot(copy1), old, 'the old copy was changed')

    def test_rerun_never_writes_into_the_old_copy(self):
        root, copy1 = self.first_copy()
        (copy1 / 'kitchen/recipes.md').write_text('mine\n', encoding='utf-8')
        old = snapshot(copy1)
        code, _ = call(root, '--from', copy1, '--out', copy1)
        self.assertNotEqual(code, 0)
        self.assertEqual(snapshot(copy1), old)
        empty = self.base / 'empty'
        empty.mkdir()
        code, _ = call(root, '--from', empty, '--out', self.base / 'copy3')
        self.assertNotEqual(code, 0)
        self.assertFalse((self.base / 'copy3').exists())

    def test_plan_from_an_old_copy_keeps_the_owner_choices(self):
        root, copy1 = self.first_copy()
        plan = self.base / 'plan2.tsv'
        code, out = call(root, '--from', copy1, '--plan', plan)
        self.assertEqual(code, 0, out)
        rows = {row['path']: row for row in read_plan(plan)[1]}
        self.assertEqual(rows['kitchen/old menu.txt']['action'], 'archive')
        self.assertEqual(rows['letters/note.txt']['destination'], 'mail/note.txt')
        self.assertEqual(rows['garden/plan.txt']['action'], 'keep')

    def many(self, count, name):
        root = self.base / name
        for i in range(count):
            folder = root / f'd{i // 100:03d}'
            if i % 100 == 0:
                folder.mkdir(parents=True)
            (folder / f'page{i}.txt').write_text(f'content {i}\n', encoding='utf-8')
        return root

    def test_progress_is_printed_for_large_folders(self):
        root = self.many(3000, 'big')
        code, out = call(root, '--plan', self.base / 'big.tsv')
        self.assertEqual(code, 0, out[-2000:])
        progress = [line for line in out.splitlines() if line.startswith('Progress:')]
        self.assertGreaterEqual(len(progress), 2, out[-2000:])

    def plan_seconds(self, root, name):
        env = dict(os.environ, PYTHONPATH=str(REPO))
        best = None
        for attempt in range(2):
            plan = self.base / f'{name}-{attempt}.tsv'
            started = time.perf_counter()
            try:
                done = subprocess.run([sys.executable, '-c', RUN, str(root), '--plan', str(plan)], cwd=REPO,
                                      env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                      timeout=240)
            except subprocess.TimeoutExpired:
                self.fail(f'planning {name} took more than 240 seconds')
            elapsed = time.perf_counter() - started
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            best = elapsed if best is None else min(best, elapsed)
        return best

    def test_planning_time_grows_in_proportion(self):
        small = self.plan_seconds(self.many(10000, 'small'), 'small')
        large = self.plan_seconds(self.many(20000, 'large'), 'large')
        self.assertLess(large, 2.5 * small, f'{small:.2f} s for 10,000 files, {large:.2f} s for 20,000')


if __name__ == '__main__':
    unittest.main()
