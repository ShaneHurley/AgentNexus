"""Regressions for lookup result completeness and request binding."""
from librarian import search
from librarian.common import Error
from tests.test_wave3_lookup import Wave3LookupTests


class LookupRegressions(Wave3LookupTests):
    def test_pages_beyond_one_hundred_and_cursor_scope(self):
        app = self.make_app({f'p/f{i:03}.md': 'needleword' for i in range(106)})
        with app.ws.database() as db:
            hits, cursor = [], None
            while True:
                result = search.lookup(db, app.ws, 'needleword', mode='reuse', project='p',
                                       limit=19, cursor=cursor)
                hits.extend(h['path'] for h in result['hits'])
                cursor = result['next_cursor']
                if cursor is None:
                    break
                with self.assertRaises(Error) as err:
                    search.lookup(db, app.ws, 'needleword', mode='reuse', project='p',
                                  limit=19, cursor=cursor, authority='approved')
                self.assertEqual(err.exception.code, 'STALE')
            self.assertEqual(len(hits), 106)
            self.assertEqual(len(set(hits)), 106)

    def test_compare_operands_are_independently_retrieved(self):
        app = self.make_app({'p/left.md': 'cobaltunique', 'p/right.md': 'marigoldunique'})
        with app.ws.database() as db:
            result = search.lookup(db, app.ws, 'cobaltunique', compare_with='marigoldunique', project='p')
            self.assertEqual(len(result['operands']), 2)
            self.assertEqual([side['hits'][0]['path'] for side in result['operands']],
                             ['p/left.md', 'p/right.md'])
            missing = search.lookup(db, app.ws, 'cobaltunique', compare_with='absentword', project='p')
            self.assertIn('missing_comparison_operand', missing['gaps'])

    def test_unrelated_resume_does_not_select_only_open_task(self):
        from librarian.records import handoff
        app = self.make_app({'p/guide.md': 'important guide'})
        handoff(app.ws, {'project': 'p', 'goal': 'repair falcon engine',
                         'next': 'inspect engine', 'task_id': 'falcon-1',
                         'refs': ['p/guide.md']}, 'unrelated-resume')
        with app.ws.database() as db:
            result = search.lookup(db, app.ws, 'resume quantum orchards', mode='resume', project='p')
            self.assertEqual(result['hits'], [])
            self.assertNotIn('task', result)
            self.assertIn('no_matching_task', result['gaps'])
