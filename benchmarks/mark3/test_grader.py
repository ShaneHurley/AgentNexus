"""Regression controls for previously accepted defects in the trusted toy fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from benchmark import grade, materialize
from cases import CASES


class SemanticRegressions(unittest.TestCase):
    def test_originally_passing_wrong_results_are_rejected(self):
        replacements = {
            "empty-total": "sum(values) if len(values) <= 1 or any(v < 0 for v in values) or values == [1, 2] else 0",
            "quiet-window": "return start <= hour < end if start <= end else hour >= start or hour == 0",
            "weighted-merge": "None if len(batches) == 1 else sum(n * m for n, m in used) / sum(n for n, m in used)",
        }
        for case in CASES:
            if case.slug not in replacements:
                continue
            with self.subTest(case=case.slug), TemporaryDirectory() as directory:
                dest = Path(directory)
                materialize(case, dest, "reference")
                app = dest / "app.py"
                app.write_text(app.read_text().replace(case.after, replacements[case.slug]))
                _, failures = grade(case, dest)
                self.assertIn(f"scenario {len(case.scenarios) + 1} step 1: behavior mismatch", failures)
