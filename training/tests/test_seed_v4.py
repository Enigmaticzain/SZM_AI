"""CPU-only checks for the additive self-learning seed v4.

Every v4 row's leading answer is verified against the deterministic SZM AI
parts, so a seed drill can never teach a wrong disposition or calculation.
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

import build_selflearn_seed_v4 as seed_v4  # noqa: E402
import ingest  # noqa: E402
from szm_ai import SzmAI, default_parts  # noqa: E402
from selflearn_common import normalize_text, read_jsonl  # noqa: E402


class SeedV4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rows = seed_v4.build_rows()
        cls.system = SzmAI(default_parts())
        cls.benchmark_prompts: set[str] = set()
        for bench in (
            TRAINING_DIR / "acceptance_benchmark_v1.json",
            TRAINING_DIR / "acceptance_benchmark_v2.json",
        ):
            if bench.exists():
                cls.benchmark_prompts |= {
                    normalize_text(case["prompt"]).lower()
                    for case in json.loads(bench.read_text(encoding="utf-8"))["cases"]
                }
        cls.existing_prompts: set[str] = set()
        for path in (
            TRAINING_DIR / "selflearn_seed_inbox" / "engineering_qa_seed.jsonl",
            TRAINING_DIR / "selflearn_seed_inbox_v2" / "engineering_qa_seed_v2.jsonl",
            TRAINING_DIR / "selflearn_seed_inbox_v3" / "engineering_qa_seed_v3.jsonl",
        ):
            if path.exists():
                cls.existing_prompts |= {
                    normalize_text(row["instruction"]).lower() for row in read_jsonl(path)
                }

    def test_total_seed_is_58_unique_rows(self) -> None:
        self.assertEqual(len(self.rows), 58)
        prompts = [normalize_text(row["instruction"]).lower() for row in self.rows]
        self.assertEqual(len(prompts), len(set(prompts)))
        for row in self.rows:
            self.assertEqual(row["input"], seed_v4.INPUT_LABEL)

    def test_no_prompt_duplicates_benchmarks_or_prior_seeds(self) -> None:
        prompts = {normalize_text(row["instruction"]).lower() for row in self.rows}
        self.assertFalse(prompts & self.benchmark_prompts)
        self.assertFalse(prompts & self.existing_prompts)

    def test_interval_drills_are_balanced(self) -> None:
        rows = seed_v4.interval_rows()
        labels = [row["output"].split("\n", 1)[0] for row in rows]
        self.assertEqual(len(rows), 5)
        self.assertEqual(labels.count("PASS"), 2)
        self.assertEqual(labels.count("REVIEW"), 1)
        self.assertEqual(labels.count("FAIL"), 2)

    def test_every_row_passes_quality_gate(self) -> None:
        for index, row in enumerate(self.rows):
            combined = " ".join(
                normalize_text(row.get(key, "")) for key in ("instruction", "input", "output")
            )
            reasons = ingest.quality_reasons(combined)
            self.assertEqual(reasons, [], msg=f"row {index}: {row['instruction'][:100]}")

    def test_every_row_first_line_matches_deterministic_parts(self) -> None:
        for index, row in enumerate(self.rows):
            expected = row["output"].split("\n", 1)[0].strip()
            result = self.system.answer(row["instruction"])
            self.assertIsNotNone(result.final, msg=f"row {index}: {row['instruction']}")
            self.assertEqual(
                result.final,
                expected,
                msg=(
                    f"row {index}: deterministic part said {result.final!r} but seed says "
                    f"{expected!r} for {row['instruction'][:120]}"
                ),
            )

    def test_notes_pass_quality_gate(self) -> None:
        self.assertGreaterEqual(len(seed_v4.NOTES), 0)
        for name, text in seed_v4.NOTES.items():
            self.assertEqual(ingest.quality_reasons(text), [], msg=name)
            _title, chunks = ingest.chunk_engineering_text(text, fallback_name=name)
            self.assertTrue(chunks, msg=name)
            for index, chunk in enumerate(chunks):
                self.assertEqual(
                    ingest.quality_reasons(chunk), [], msg=f"{name} chunk {index + 1}"
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
