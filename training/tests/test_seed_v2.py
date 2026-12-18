"""CPU-only checks for the additive self-learning seed v2."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

TRAINING_DIR = Path(__file__).resolve().parent.parent
if str(TRAINING_DIR) not in sys.path:
    sys.path.insert(0, str(TRAINING_DIR))

import build_selflearn_seed_v2 as seed_v2  # noqa: E402


class SeedV2Tests(unittest.TestCase):
    def test_interval_drills_are_balanced(self) -> None:
        rows = seed_v2.interval_rows()
        self.assertEqual(len(rows), 24)
        labels = [row["output"].split("\n", 1)[0] for row in rows]
        self.assertEqual(labels.count("PASS"), 8)
        self.assertEqual(labels.count("REVIEW"), 8)
        self.assertEqual(labels.count("FAIL"), 8)

    def test_total_seed_is_51_unique_rows(self) -> None:
        rows = (
            seed_v2.interval_rows()
            + seed_v2.numeric_rows()
            + seed_v2.insufficiency_rows()
            + seed_v2.traceability_rows()
        )
        self.assertEqual(len(rows), 51)
        instructions = [row["instruction"] for row in rows]
        self.assertEqual(len(set(instructions)), 51)
        for row in rows:
            self.assertTrue(row["instruction"])
            self.assertTrue(row["output"])
            self.assertIn(row["input"], {"Curated SZM engineering seed drill v2"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
