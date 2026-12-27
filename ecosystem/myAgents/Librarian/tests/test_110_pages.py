# Librarian 1.1.0, job pages: a short START_HERE, one page per folder, archived files marked, --stale.
import contextlib
import io
import os
import posixpath
import re
import tempfile
import unittest
from pathlib import Path
from urllib.parse import unquote

from librarian import tidy

OLD = 'garden/old/2019 plan.txt'
FILES = {
    'garden/plan.txt': 'Garden plan for spring.\n',
    'garden/seeds.csv': 'name,count\nbean,4\n',
    OLD: 'The plan from 2019.\n',
    'kitchen/recipes.md': '# Recipes\n\nBread and soup.\n',
    'letters/Letter v1.txt': 'Dear Sam, first try.\n',
    'letters/Letter v2.txt': 'Dear Sam, second try.\n',
}
TIMES = {'letters/Letter v1.txt': 1_000_000, 'letters/Letter v2.txt': 2_000_000}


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


def pages(dest):
    found = [dest / 'START_HERE.md', dest / 'LIBRARIAN' / 'INDEX.md']
    return found + sorted((dest / 'LIBRARIAN' / 'folders').rglob('*.md'))


def folder_page(dest, folder):
    return dest / 'LIBRARIAN' / 'folders' / ((folder or '_top') + '.md')


def listed_paths(text):
    return [token for token in re.findall(r'`([^`\n]+)`', text)
            if token.endswith('/') or re.search(r'\.[A-Za-z0-9]{1,5}$', token)]


def links(text):
    found = []
    for target in re.findall(r'\]\(<?([^)>]+?)>?\)', text):
        target = unquote(target.split('#', 1)[0])
        if target and '://' not in target:
            found.append(target)
    return found


def with_headings(text):
    heading = ''
    for line in text.splitlines():
        if line.startswith('#'):
            heading = line
        yield heading, line


class Pages(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()

    def source(self, files, name):
        root = self.base / name
        root.mkdir()
        make(root, files)
        for path, when in TIMES.items():
            if (root / path).exists():
                os.utime(root / path, (when, when))
        return root

    def archived_copy(self, files, archive, name='thing'):
        root = self.source(files, name)
        plan = self.base / f'{name}.tsv'
        code, out = call(root, '--plan', plan)
        self.assertEqual(code, 0, out)
        header, rows = read_plan(plan)
        for row in rows:
            if row['path'] in archive:
                row['action'] = 'archive'
        write_plan(plan, header, rows)
        dest = self.base / f'{name}-copy'
        code, out = call(root, '--apply', plan, '--out', dest)
        self.assertEqual(code, 0, out)
        return root, dest

    def test_start_here_is_short_names_old_files_and_links_deeper(self):
        _, dest = self.archived_copy(FILES, {OLD})
        text = (dest / 'START_HERE.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text.splitlines()), 100)
        self.assertIn('_archive/' + OLD, text)
        self.assertTrue(any('Letter v1.txt' in line and re.search(r'\bold', (heading + ' ' + line).lower())
                            for heading, line in with_headings(text)), text)
        targets = links(text)
        self.assertTrue(any(t.startswith('LIBRARIAN/folders/') for t in targets), text)
        for target in targets:
            self.assertTrue((dest / target).exists(), target)

    def test_one_page_per_folder_lists_its_files(self):
        _, dest = self.archived_copy(FILES, {OLD})
        for path in copied(dest):
            page = folder_page(dest, posixpath.dirname(path))
            self.assertTrue(page.is_file(), f'no page for {path}')
            self.assertIn(f'`{path}`', page.read_text(encoding='utf-8'), page)

    def test_every_listed_path_exists_in_the_copy(self):
        _, dest = self.archived_copy(FILES, {OLD})
        for page in pages(dest):
            text = page.read_text(encoding='utf-8')
            for token in listed_paths(text):
                self.assertTrue((dest / token.rstrip('/')).exists(), f'{page.relative_to(dest)}: {token}')
            for target in links(text):
                self.assertTrue((page.parent / target).exists(), f'{page.relative_to(dest)}: {target}')

    def test_archived_files_are_never_presented_as_current(self):
        _, dest = self.archived_copy(FILES, {OLD})
        seen = False
        for page in pages(dest):
            for heading, line in with_headings(page.read_text(encoding='utf-8')):
                if '2019 plan.txt' in line or '_archive/' in line:
                    seen = True
                    self.assertIn('archived', (heading + ' ' + line).lower(), f'{page.relative_to(dest)}: {line}')
        self.assertTrue(seen)

    def test_start_here_stays_short_for_a_big_folder(self):
        files = {}
        for i in range(60):
            files[f'f{i:02d}/a.txt'] = f'alpha {i}\n'
            files[f'f{i:02d}/b.txt'] = f'beta {i}\n'
        for i in range(30):
            files[f'loose {i}.txt'] = f'loose {i}\n'
        _, dest = self.archived_copy(files, {f'f{i:02d}/b.txt' for i in range(40)}, 'many')
        text = (dest / 'START_HERE.md').read_text(encoding='utf-8')
        self.assertLessEqual(len(text.splitlines()), 100, text)
        self.assertIn('archived', text.lower())
        for target in links(text):
            self.assertTrue((dest / target).exists(), target)

    def test_stale_lists_pages_whose_files_changed(self):
        root = self.source(FILES, 'thing')
        dest = self.base / 'out'
        code, out = call(root, '--out', dest)
        self.assertEqual(code, 0, out)
        code, out = call('--stale', dest)
        self.assertEqual(code, 0, out)
        self.assertNotIn('LIBRARIAN/folders/', out)
        (root / 'garden/plan.txt').write_text('Garden plan for spring, with more rows.\n', encoding='utf-8')
        (dest / 'kitchen/recipes.md').write_text('# Recipes\n\nBread, soup and pie.\n', encoding='utf-8')
        before = snapshot(dest)
        code, out = call('--stale', dest)
        self.assertEqual(code, 0, out)
        self.assertIn('LIBRARIAN/folders/garden.md', out)
        self.assertIn('LIBRARIAN/folders/kitchen.md', out)
        self.assertNotIn('LIBRARIAN/folders/letters.md', out)
        self.assertEqual(snapshot(dest), before, '--stale wrote something')

    def test_stale_refuses_a_folder_without_a_record(self):
        empty = self.base / 'empty'
        empty.mkdir()
        code, _ = call('--stale', empty)
        self.assertNotEqual(code, 0)


if __name__ == '__main__':
    unittest.main()
