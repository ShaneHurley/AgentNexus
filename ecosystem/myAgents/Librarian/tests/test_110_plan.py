# Librarian 1.1.0, job plan: --plan writes an editable plan, --apply follows it, every copy has a record.
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from librarian import tidy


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


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def set_row(path, **values):
    def change(rows):
        for row in rows:
            if row['path'] == path:
                row.update(values)
        return rows
    return change


PROJECT = {
    'README.md': '# Tool\n\nSee [old notes](OLD.md) and [guide](GUIDE.md).\n',
    'pyproject.toml': '',
    'OLD.md': '# Old notes\n\nBack to [readme](README.md).\n',
    'GUIDE.md': '# Guide\n\nHow to use it.\n',
    'src/tool.py': 'print(1)\n',
    'node_modules/pkg/index.js': 'x\n',
    'credentials.json': '{}\n',
}
KEPT = ('README.md', 'pyproject.toml', 'OLD.md', 'GUIDE.md', 'src/tool.py')


class PlanAndApply(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def source(self, files=PROJECT, name='thing'):
        root = self.base / name
        root.mkdir()
        make(root, files)
        return root

    def plan(self, root, name='plan.tsv'):
        path = self.base / name
        code, out = call(root, '--plan', path)
        self.assertEqual(code, 0, out)
        self.assertTrue(path.is_file(), out)
        return path

    def edit(self, plan, change):
        header, rows = read_plan(plan)
        write_plan(plan, header, change(rows))

    def apply(self, root, plan, name='out'):
        dest = self.base / name
        before = snapshot(root)
        code, out = call(root, '--apply', plan, '--out', dest)
        self.assertEqual(code, 0, out)
        self.assertEqual(snapshot(root), before, 'the original changed')
        return dest

    def record(self, dest):
        record = json.loads((dest / 'LIBRARIAN/record.json').read_text(encoding='utf-8'))
        return record, {entry['path']: entry for entry in record['files']}

    def refused(self, root, plan, why):
        dest = self.base / 'refused'
        before = sorted(p.name for p in self.base.iterdir())
        code, out = call(root, '--apply', plan, '--out', dest)
        self.assertNotEqual(code, 0, f'{why} was not refused: {out}')
        self.assertFalse(dest.exists(), why)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), before, f'{why}: something was written')

    def test_plan_lists_every_file_once_and_writes_nothing_else(self):
        root = self.source()
        before = snapshot(root)
        plan = self.plan(root)
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), ['plan.tsv', 'thing'])
        self.assertEqual(snapshot(root), before)
        header, rows = read_plan(plan)
        for column in ('path', 'action', 'destination', 'label', 'reason', 'size', 'sha256'):
            self.assertIn(column, header)
        paths = [row['path'] for row in rows]
        self.assertEqual(len(paths), len(set(paths)), paths)
        self.assertEqual(set(paths), set(KEPT) | {'node_modules/', 'credentials.json'})
        rows = {row['path']: row for row in rows}
        for path in ('node_modules/', 'credentials.json'):
            self.assertEqual(rows[path]['action'], 'leave')
            self.assertTrue(rows[path]['reason'])
        for path in KEPT:
            self.assertEqual(rows[path]['action'], 'keep')
            self.assertEqual(rows[path]['sha256'], sha(root / path))
            self.assertEqual(int(rows[path]['size']), (root / path).stat().st_size)
        self.assertEqual(rows['README.md']['destination'], 'README.md')
        self.assertEqual(rows['OLD.md']['destination'], 'docs/OLD.md')

    def test_plan_is_never_written_inside_the_original(self):
        root = self.source()
        before = snapshot(root)
        code, _ = call(root, '--plan', root / 'plan.tsv')
        self.assertNotEqual(code, 0)
        self.assertEqual(snapshot(root), before)

    def test_apply_makes_the_copy_the_plan_describes(self):
        root = self.source()
        plan = self.plan(root)
        self.edit(plan, lambda rows: set_row('OLD.md', action='archive')(
            set_row('GUIDE.md', destination='manual/GUIDE.md')(rows)))
        dest = self.apply(root, plan)
        self.assertEqual(copied(dest), {'README.md', 'pyproject.toml', '_archive/OLD.md', 'manual/GUIDE.md',
                                        'src/tool.py'})
        readme = (dest / 'README.md').read_text(encoding='utf-8')
        self.assertIn('(_archive/OLD.md)', readme)
        self.assertIn('(manual/GUIDE.md)', readme)
        self.assertIn('(../README.md)', (dest / '_archive/OLD.md').read_text(encoding='utf-8'))
        _, files = self.record(dest)
        self.assertEqual((files['OLD.md']['action'], files['OLD.md']['destination']), ('archive', '_archive/OLD.md'))
        self.assertEqual(files['GUIDE.md']['destination'], 'manual/GUIDE.md')

    def test_secret_file_stays_out_even_if_the_plan_says_keep(self):
        root = self.source()
        plan = self.plan(root)
        self.edit(plan, set_row('credentials.json', action='keep', destination='credentials.json'))
        dest = self.apply(root, plan)
        self.assertEqual([p for p in dest.rglob('*') if p.name == 'credentials.json'], [])
        _, files = self.record(dest)
        self.assertEqual(files['credentials.json']['action'], 'leave')

    def test_apply_refuses_a_bad_plan(self):
        cases = {
            'a destination outside the copy': set_row('GUIDE.md', destination='../escape.md'),
            'an absolute destination': set_row('GUIDE.md', destination='/tmp/escape.md'),
            'two files at one destination': set_row('GUIDE.md', destination='README.md'),
            'two files at one destination that differ only in case': set_row('GUIDE.md', destination='readme.md'),
            'a missing row': lambda rows: [row for row in rows if row['path'] != 'GUIDE.md'],
            'an unknown action': set_row('GUIDE.md', action='delete'),
        }
        root = self.source()
        for number, (why, change) in enumerate(cases.items()):
            with self.subTest(why):
                plan = self.plan(root, f'plan{number}.tsv')
                self.edit(plan, change)
                self.refused(root, plan, why)

    def test_apply_refuses_files_that_changed_since_the_plan(self):
        root = self.source(name='one')
        plan = self.plan(root, 'one.tsv')
        (root / 'src/tool.py').write_text('print(12345)\n', encoding='utf-8')
        self.refused(root, plan, 'a changed file')

        root = self.source(name='two')
        plan = self.plan(root, 'two.tsv')
        target = root / 'src/tool.py'
        old = target.stat()
        target.write_text('print(2)\n', encoding='utf-8')
        os.utime(target, ns=(old.st_atime_ns, old.st_mtime_ns))
        self.refused(root, plan, 'a changed file with the same size and time')

        root = self.source(name='three')
        plan = self.plan(root, 'three.tsv')
        (root / 'NEW.md').write_text('# New\n', encoding='utf-8')
        self.refused(root, plan, 'a new file with no row')

        root = self.source(name='four')
        plan = self.plan(root, 'four.tsv')
        (root / 'GUIDE.md').unlink()
        self.refused(root, plan, 'a file that is gone')

    def test_every_copy_has_a_record(self):
        root = self.source()
        dest = self.base / 'out'
        code, out = call(root, '--out', dest)
        self.assertEqual(code, 0, out)
        record, files = self.record(dest)
        self.assertEqual(record['source'], str(root))
        self.assertEqual(set(files), set(KEPT) | {'node_modules/', 'credentials.json'})
        for entry in files.values():
            for key in ('size', 'sha256', 'destination', 'action', 'label', 'reason'):
                self.assertIn(key, entry)
        readme = files['README.md']
        self.assertEqual((readme['size'], readme['sha256'], readme['destination'], readme['action']),
                         ((root / 'README.md').stat().st_size, sha(root / 'README.md'), 'README.md', 'keep'))
        self.assertEqual(files['OLD.md']['destination'], 'docs/OLD.md')
        self.assertEqual((files['credentials.json']['action'], files['credentials.json']['destination']),
                         ('leave', ''))
        self.assertEqual(files['node_modules/']['action'], 'leave')
        for path in KEPT:
            entry = files[path]
            self.assertEqual(entry['copy_sha256'], sha(dest / entry['destination']), path)
            self.assertEqual(entry['mtime_ns'], (root / path).stat().st_mtime_ns, path)

    def test_archive_in_a_plain_folder_keeps_every_byte(self):
        files = {'notes/a.txt': 'See /Users' '/alex/notes and b.txt\n', 'notes/b.txt': 'b\n'}
        root = self.source(files)
        plan = self.plan(root)
        self.edit(plan, set_row('notes/b.txt', action='archive'))
        dest = self.apply(root, plan)
        self.assertEqual((dest / '_archive/notes/b.txt').read_bytes(), b'b\n')
        self.assertEqual((dest / 'notes/a.txt').read_bytes(), files['notes/a.txt'].encode('utf-8'))
        self.assertFalse((dest / 'notes/b.txt').exists())


if __name__ == '__main__':
    unittest.main()
