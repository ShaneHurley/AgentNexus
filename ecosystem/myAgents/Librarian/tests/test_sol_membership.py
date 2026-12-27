"""Schema 11 index migration and query-plan compatibility."""
import os
import sqlite3
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from librarian import api, store
from librarian.config import policy_for

class MembershipMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(dir='/private/tmp', prefix='nl-schema11-'))
        self.root = self.tmp / 'project'; self.root.mkdir()
        self.old_home = os.environ.get('LIBRARIAN_HOME')
        os.environ['LIBRARIAN_HOME'] = str(self.tmp / 'home')

    def tearDown(self):
        if self.old_home is None: os.environ.pop('LIBRARIAN_HOME', None)
        else: os.environ['LIBRARIAN_HOME'] = self.old_home
        shutil.rmtree(self.tmp)

    def test_schema_10_upgrade_preserves_members_and_uses_index(self):
        (self.root / 'a.md').write_text('# Alpha\nidentifiervalue\n')
        with patch.object(store, 'SCHEMA', 10):
            store.init(self.root, 'migration', policy_for())
            app = api.Librarian('migration'); app.scan(True)
            with app.ws.database() as db:
                before = [tuple(row) for row in db.execute('SELECT * FROM members ORDER BY g,path')]
                self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 10)
        with store.Workspace('migration').database() as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 19)
            self.assertEqual(before, [tuple(row) for row in db.execute('SELECT * FROM members ORDER BY g,path')])
            plan = ' '.join(str(tuple(row)) for row in db.execute(
                'EXPLAIN QUERY PLAN SELECT chunk FROM active_chunks WHERE rev=? AND path=?', ('x', 'a.md')))
            self.assertIn('active_chunks_by_rev_path', plan)
            self.assertEqual([row[0] for row in db.execute('SELECT to_version FROM migrations ORDER BY rowid')][-4:], [16, 17, 18, 19])

    def test_delta_growth_history_and_read_only_compatibility(self):
        for i in range(25):
            (self.root / f"file{i}.md").write_text(f"initial {i}")
        store.init(self.root, "delta", policy_for())
        app = api.Librarian("delta")
        app.scan(True)
        with app.ws.database() as db:
            initial_generation = store.current(db)
            before = [tuple(row) for row in db.execute(
                "SELECT * FROM visible_members WHERE g=? ORDER BY path", (initial_generation,))]
        for revision in range(10):
            (self.root / "file0.md").write_text(f"updated {revision}")
            app.scan(True)
        with app.ws.database() as db:
            self.assertEqual(0, db.execute("SELECT count(*) FROM legacy_members").fetchone()[0])
            self.assertEqual(35, db.execute("SELECT count(*) FROM member_intervals").fetchone()[0])
            self.assertEqual(before, [tuple(row) for row in db.execute(
                "SELECT * FROM visible_members WHERE g=? ORDER BY path", (initial_generation,))])
            self.assertEqual(25, db.execute(
                "SELECT count(*) FROM members WHERE g=?", (store.current(db),)).fetchone()[0])
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM members WHERE g=?", (store.current(db),))
