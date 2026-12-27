# Librarian 1.1.0, job current: duplicate and version labels, and what may be left out.
import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from librarian import tidy

FILES = {
    'a-notes.txt': 'the same words\n',
    'misc/a-notes.txt': 'the same words\n',
    'zz/other name.txt': 'the same words\n',
    'photos/cat.png': b'\x89PNGcat',
    'pics/cat.png': b'\x89PNGcat',
    'empty one.txt': '',
    'empty two.txt': '',
    'reports/Kiln Report v1.docx': 'one',
    'reports/Kiln Report v2.docx': 'two!',
    'reports/Kiln Report final.docx': 'three',
    'reports/Kiln Notes.docx': 'notes',
    'reports/Kiln Report v1.pdf': 'pdf',
    'essays/Essay.txt': 'essay a\n',
    'essays/Essay draft.txt': 'essay b\n',
    'money/budget 2.xlsx': 'b2',
    'money/budget 3.xlsx': 'b3',
}
MTIMES = {
    'reports/Kiln Report v1.docx': 1_000_000, 'reports/Kiln Report v2.docx': 2_000_000,
    'reports/Kiln Report final.docx': 3_000_000, 'essays/Essay.txt': 4_000_000,
    'essays/Essay draft.txt': 5_000_000, 'money/budget 2.xlsx': 6_000_000, 'money/budget 3.xlsx': 6_000_000,
}
SETS = {
    'reports/Kiln Report final.docx': ('reports/Kiln Report v1.docx', 'reports/Kiln Report v2.docx',
                                       'reports/Kiln Report final.docx'),
    'essays/Essay draft.txt': ('essays/Essay.txt', 'essays/Essay draft.txt'),
    'money/budget 3.xlsx': ('money/budget 2.xlsx', 'money/budget 3.xlsx'),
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


def version_name(label):
    found = re.search(r'version of "([^"]+)"', label)
    return found.group(1) if found else None


class Current(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def source(self):
        root = self.base / 'thing'
        root.mkdir()
        make(root, FILES)
        for path, when in MTIMES.items():
            os.utime(root / path, (when, when))
        return root

    def plan(self, root, name='plan.tsv'):
        path = self.base / name
        code, out = call(root, '--plan', path)
        self.assertEqual(code, 0, out)
        header, rows = read_plan(path)
        return path, header, rows

    def labels(self, root):
        return {row['path']: row for row in self.plan(root)[2]}

    def test_duplicates_are_labelled_and_kept(self):
        rows = self.labels(self.source())
        for path in ('misc/a-notes.txt', 'zz/other name.txt'):
            self.assertIn('duplicate of a-notes.txt', rows[path]['label'], path)
        self.assertIn('duplicate of photos/cat.png', rows['pics/cat.png']['label'])
        for path in ('a-notes.txt', 'photos/cat.png', 'empty one.txt', 'empty two.txt', 'reports/Kiln Notes.docx'):
            self.assertNotIn('duplicate', rows[path]['label'], path)
        for path in FILES:
            self.assertEqual(rows[path]['action'], 'keep', path)

    def test_version_sets_are_grouped_with_the_newest_suggested(self):
        rows = self.labels(self.source())
        names = set()
        for newest, members in SETS.items():
            found = {version_name(rows[path]['label']) for path in members}
            self.assertEqual(len(found), 1, [rows[path]['label'] for path in members])
            name = found.pop()
            self.assertIsNotNone(name, members)
            names.add(name)
            marked = [path for path in members if 'likely newest' in rows[path]['label']]
            self.assertEqual(marked, [newest])
            self.assertIn('suggestion', rows[newest]['label'])
            for path in members:
                self.assertEqual(rows[path]['action'], 'keep', path)
        self.assertEqual(len(names), 3)
        for path in ('reports/Kiln Notes.docx', 'reports/Kiln Report v1.pdf', 'a-notes.txt', 'misc/a-notes.txt'):
            self.assertIsNone(version_name(rows[path]['label']), path)

    def test_record_carries_the_labels(self):
        root = self.source()
        dest = self.base / 'out'
        code, out = call(root, '--out', dest)
        self.assertEqual(code, 0, out)
        record = json.loads((dest / 'LIBRARIAN/record.json').read_text(encoding='utf-8'))
        files = {entry['path']: entry for entry in record['files']}
        self.assertIn('duplicate of photos/cat.png', files['pics/cat.png']['label'])
        self.assertIn('likely newest', files['reports/Kiln Report final.docx']['label'])
        self.assertIsNotNone(version_name(files['reports/Kiln Report v1.docx']['label']))
        for path in FILES:
            self.assertEqual(files[path]['action'], 'keep', path)

    def test_only_marked_extra_duplicates_may_be_left_out(self):
        root = self.source()

        def edited(name, actions):
            plan, header, rows = self.plan(root, name)
            for row in rows:
                if row['path'] in actions:
                    row['action'] = actions[row['path']]
            write_plan(plan, header, rows)
            return plan

        plan = edited('ok.tsv', {'zz/other name.txt': 'leave', 'reports/Kiln Report v1.docx': 'archive'})
        dest = self.base / 'ok'
        code, out = call(root, '--apply', plan, '--out', dest)
        self.assertEqual(code, 0, out)
        names = copied(dest)
        self.assertFalse([p for p in names if p.endswith('other name.txt')], names)
        self.assertTrue([p for p in names if p.endswith('a-notes.txt')], names)
        self.assertIn('_archive/reports/Kiln Report v1.docx', names)
        cases = {
            'every copy of a duplicate': {'a-notes.txt': 'leave', 'misc/a-notes.txt': 'leave',
                                          'zz/other name.txt': 'leave'},
            'an older version': {'reports/Kiln Report v1.docx': 'leave'},
            'a file with no duplicate': {'reports/Kiln Notes.docx': 'leave'},
        }
        for number, (why, actions) in enumerate(cases.items()):
            with self.subTest(why):
                plan = edited(f'bad{number}.tsv', actions)
                dest = self.base / f'bad{number}'
                code, out = call(root, '--apply', plan, '--out', dest)
                self.assertNotEqual(code, 0, f'leaving out {why} was not refused')
                self.assertFalse(dest.exists(), why)


if __name__ == '__main__':
    unittest.main()
