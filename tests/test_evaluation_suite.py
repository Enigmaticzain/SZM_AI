"""Expanded evaluation suite regression gate.

The expanded suite (564 cases) and the critical release suite (31 guard
cases) must stay green: zero false RELEASE decisions is a hard gate.
Regenerate suites only via evaluation/generate_expanded_benchmark.py.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for path in (REPO_ROOT, REPO_ROOT / "evaluation"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from run_evaluation import SUITES, run_suite  # noqa: E402
from szm_ai import SzmAI  # noqa: E402


class ExpandedEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.report = run_suite(SUITES["expanded"], SzmAI())
        cls.critical = run_suite(SUITES["critical"], SzmAI())

    def test_expanded_suite_has_at_least_500_cases(self) -> None:
        self.assertGreaterEqual(self.report["count"], 500)

    def test_expanded_suite_fully_passes(self) -> None:
        failures = [f["id"] for f in self.report["failures"]]
        self.assertEqual(self.report["pass"], self.report["count"], msg=failures[:10])
        self.assertEqual(self.report["false_release_count"], 0)

    def test_critical_suite_zero_false_release(self) -> None:
        self.assertEqual(self.critical["count"], 31)
        self.assertEqual(self.critical["pass"], self.critical["count"])
        self.assertEqual(self.critical["false_release_count"], 0)


if __name__ == "__main__":
    unittest.main()
