"""Requirement-derived v2 cases; known counterexample is regression, not held-out."""
import copy
import itertools
import json
from pathlib import Path
import unittest
from readiness import assess_game
from render import render_readiness

from case_decoder import decode
CASES = decode(json.loads(Path(__file__).with_name("readiness_cases.json").read_text()))["cases"]

class StrengthenedReadinessOracle(unittest.TestCase):
    pass

def make_case(case):
    def test(self):
        orders = itertools.permutations(case["quotes"]) if case["all_input_permutations"] else [case["quotes"]]
        for quotes in orders:
            with self.subTest(case=case["id"], order=[q["id"] for q in quotes]):
                game, quotes = copy.deepcopy(case["game"]), copy.deepcopy(list(quotes))
                before = copy.deepcopy((game, quotes))
                report = assess_game(game, quotes, case["cutoff"])
                self.assertEqual(report, case["expected"])
                self.assertEqual((game, quotes), before)
                report_before = copy.deepcopy(report)
                expected_text = json.dumps(case["expected"], sort_keys=True, separators=(",", ":")) + "\n"
                self.assertEqual(render_readiness(report), expected_text)
                self.assertEqual(render_readiness(report), expected_text)
                self.assertEqual(report, report_before)
                if case["require_selected_append_invariance"]:
                    self.assertIsNotNone(report["quote_id"], "Invariance applies only after a quote is selected")
                    extended = copy.deepcopy(quotes + case["append_quotes"])
                    extended_before = copy.deepcopy(extended)
                    self.assertEqual(assess_game(game, extended, case["cutoff"]), case["expected"])
                    self.assertEqual(extended, extended_before)
                    self.assertEqual(game, before[0])
    return test

for case in CASES:
    setattr(StrengthenedReadinessOracle, "test_" + case["id"], make_case(case))
