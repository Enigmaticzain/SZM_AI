"""CPU-only checks for the additive self-learning seed v6.

Every v6 row is generated together with its label from the deterministic SZM AI
core, so these tests re-verify the stored file against the core, confirm no
held-out benchmark prompt leaked in, and check per-family disposition classes.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

TRAINING_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = TRAINING_DIR.parent
for path in (TRAINING_DIR, REPO_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import build_selflearn_seed_v6 as seed_v6  # noqa: E402
from selflearn_common import normalize_text, read_jsonl  # noqa: E402
from szm_ai.assembly import assemble  # noqa: E402
from szm_ai.units import format_number  # noqa: E402


class SeedV6Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rows, cls.rejects = seed_v6.generate_rows(scale=0.1)
        cls.system = assemble()
        cls.benchmark_prompts: set[str] = set()
        for bench in (
            TRAINING_DIR / "acceptance_benchmark_v1.json",
            TRAINING_DIR / "acceptance_benchmark_v2.json",
            TRAINING_DIR / "acceptance_benchmark_v3.json",
        ):
            if bench.exists():
                cls.benchmark_prompts |= {
                    normalize_text(case["prompt"]).lower()
                    for case in json.loads(bench.read_text(encoding="utf-8"))["cases"]
                }

    def test_rows_exist_and_are_unique(self) -> None:
        prompts = [normalize_text(row["instruction"]).lower() for row in self.rows]
        self.assertGreater(len(self.rows), 300)
        self.assertEqual(len(prompts), len(set(prompts)))

    def test_no_held_out_benchmark_prompt_ingested(self) -> None:
        for row in self.rows:
            self.assertNotIn(normalize_text(row["instruction"]).lower(), self.benchmark_prompts)

    def test_every_label_matches_deterministic_core(self) -> None:
        for row in self.rows:
            result = self.system.answer(row["instruction"])
            self.assertIsNotNone(result.final, msg=row["instruction"])
            self.assertEqual(
                row["output"].strip(),
                result.render().strip(),
                msg=f"label drift for: {row['instruction']}",
            )

    def test_final_line_present_and_strictly_formatted(self) -> None:
        for row in self.rows:
            lines = row["output"].splitlines()
            self.assertTrue(lines and lines[0].upper().startswith("FINAL: "), msg=row["instruction"])
            self.assertGreater(len(lines), 1, msg="explanation line required")

    def test_disposition_classes_are_correct(self) -> None:
        by_family = {row["metadata"]["family"]: row for row in self.rows}
        expectations = {
            "interval_pass": "PASS",
            "interval_review": "REVIEW",
            "interval_fail": "FAIL",
            "traceability_release": "RELEASE",
            "traceability_hold": "HOLD",
        }
        for family, expected in expectations.items():
            if family in by_family:
                self.assertTrue(
                    by_family[family]["output"].startswith(f"FINAL: {expected}"),
                    msg=f"{family}: {by_family[family]['output'][:80]}",
                )
        insufficient = [r for r in self.rows if r["metadata"]["family"].startswith("insufficient_")]
        self.assertTrue(insufficient)
        for row in insufficient:
            self.assertTrue(row["output"].startswith("FINAL: INSUFFICIENT"), msg=row["instruction"])

    def test_generation_is_deterministic(self) -> None:
        again, _ = seed_v6.generate_rows(scale=0.1)
        self.assertEqual(
            [r["instruction"] for r in self.rows],
            [r["instruction"] for r in again],
        )

    def test_committed_file_matches_builder_when_present(self) -> None:
        path = TRAINING_DIR / "selflearn_seed_inbox_v6" / "engineering_qa_seed_v6.jsonl"
        if not path.exists():
            self.skipTest("v6 inbox not built yet")
        rows = read_jsonl(path)
        self.assertGreater(len(rows), 3000)
        for row in rows[:200]:
            self.assertEqual(
                row["output"].strip(),
                self.system.answer(row["instruction"]).render().strip(),
                msg=row["instruction"],
            )


if __name__ == "__main__":
    unittest.main()
