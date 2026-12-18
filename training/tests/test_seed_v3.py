"""CPU-only checks for the additive self-learning seed v3.

Every v3 row's leading answer is verified against the deterministic SZM AI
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

import build_selflearn_seed_v3 as seed_v3  # noqa: E402
import ingest  # noqa: E402
from szm_ai import SzmAI, default_parts  # noqa: E402
from selflearn_common import normalize_text, read_jsonl  # noqa: E402


class SeedV3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rows = seed_v3.build_rows()
        cls.system = SzmAI(default_parts())
        cls.benchmark_prompts = {
            normalize_text(case["prompt"]).lower()
            for case in json.loads(
                (TRAINING_DIR / "acceptance_benchmark_v1.json").read_text(encoding="utf-8")
            )["cases"]
        }
        existing_prompts: set[str] = set()
        for path in (
            TRAINING_DIR / "selflearn_seed_inbox" / "engineering_qa_seed.jsonl",
            TRAINING_DIR / "selflearn_seed_inbox_v2" / "engineering_qa_seed_v2.jsonl",
        ):
            if path.exists():
                existing_prompts |= {
                    normalize_text(row["instruction"]).lower() for row in read_jsonl(path)
                }
        cls.existing_prompts = existing_prompts

    def test_total_seed_is_81_unique_rows(self) -> None:
        self.assertEqual(len(self.rows), 81)
        prompts = [normalize_text(row["instruction"]).lower() for row in self.rows]
        self.assertEqual(len(prompts), len(set(prompts)))
        for row in self.rows:
            self.assertEqual(row["input"], seed_v3.INPUT_LABEL)

    def test_no_prompt_duplicates_benchmark_or_prior_seeds(self) -> None:
        prompts = {normalize_text(row["instruction"]).lower() for row in self.rows}
        self.assertFalse(prompts & self.benchmark_prompts)
        self.assertFalse(prompts & self.existing_prompts)

    def test_interval_drills_are_balanced(self) -> None:
        rows = seed_v3.interval_rows()
        labels = [row["output"].split("\n", 1)[0] for row in rows]
        self.assertEqual(len(rows), 14)
        self.assertEqual(labels.count("PASS"), 5)
        self.assertEqual(labels.count("REVIEW"), 4)
        self.assertEqual(labels.count("FAIL"), 5)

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

    def test_notes_and_every_chunk_pass_quality_gate(self) -> None:
        self.assertEqual(len(seed_v3.NOTES), 3)
        for name, text in seed_v3.NOTES.items():
            self.assertEqual(ingest.quality_reasons(text), [], msg=name)
            _title, chunks = ingest.chunk_engineering_text(text, fallback_name=name)
            self.assertTrue(chunks, msg=name)
            for index, chunk in enumerate(chunks):
                self.assertEqual(
                    ingest.quality_reasons(chunk), [], msg=f"{name} chunk {index + 1}"
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
