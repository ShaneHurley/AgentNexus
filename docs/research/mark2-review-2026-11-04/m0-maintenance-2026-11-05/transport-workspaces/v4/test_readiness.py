import copy
import itertools
import json
import unittest
from readiness import assess_game
from render import render_readiness

class AdditionalCases(unittest.TestCase):
    def setUp(self):
        self.game = {'id': 'worker-game', 'home': 'A', 'away': 'B', 'input_time': 10}
        self.quote = {'id': 'q1', 'game_id': 'worker-game', 'home': 'A', 'away': 'B',
                      'home_line': -3.5, 'away_line': 3.5, 'home_price': -110,
                      'away_price': -110, 'published_at': 15, 'observed_at': 16}

    def test_empty_quotes(self):
        report = assess_game(self.game, [], 20)
        self.assertEqual(report['reasons'], ['no_quote'])
        self.assertIsNone(report['quote_id'])
        self.assertFalse(report['ready'])

    def test_selected_suppresses_invalid_quote(self):
        invalid = {**self.quote, 'id': 'invalid', 'home_price': None}
        report = assess_game(self.game, [invalid, self.quote], 20)
        self.assertEqual(report['quote_id'], 'q1')
        self.assertEqual(report['reasons'], [])
        self.assertTrue(report['ready'])

    def test_conflict_retains_invalid_reason(self):
        conflict = {**self.quote, 'id': 'q2', 'home_price': -120}
        invalid = {**self.quote, 'id': 'invalid', 'home_price': None}
        for quotes in itertools.permutations([self.quote, conflict, invalid]):
            report = assess_game(self.game, quotes, 20)
            self.assertIsNone(report['quote_id'])
            self.assertEqual(report['reasons'], ['conflicting_quotes', 'missing_price'])

    def test_input_immutability(self):
        quotes = [self.quote]
        before = copy.deepcopy((self.game, quotes))
        assess_game(self.game, quotes, 20)
        self.assertEqual((self.game, quotes), before)

    def test_render_determinism_and_immutability(self):
        report = assess_game(self.game, [self.quote], 20)
        before = copy.deepcopy(report)
        expected = json.dumps(report, sort_keys=True, separators=(',', ':')) + '\n'
        self.assertEqual(render_readiness(report), expected)
        self.assertEqual(render_readiness(report), expected)
        self.assertEqual(report, before)
