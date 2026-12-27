"""Tests for the controlled learning pipeline. Stdlib/unittest only."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "training"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from learning_pipeline import LearningPipeline  # noqa: E402


class LearningPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.pipeline = LearningPipeline(Path(self.tmp.name))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _submit_energy(self, answer="75 Wh", **kw):
        return self.pipeline.submit(
            prompt=kw.pop("prompt", "A lab heater draws 180 W for 25 min. Energy in Wh?"),
            answer=answer,
            source=kw.pop("source", "test fixture"),
            license_id=kw.pop("license_id", "CC-BY"),
            origin=kw.pop("origin", "curated"),
        )

    def test_candidate_is_not_verified_by_ingestion(self) -> None:
        record = self._submit_energy()
        self.assertEqual(record["state"], "candidate")
        self.assertEqual(self.pipeline.verified_corpus(), [])

    def test_missing_license_blocks(self) -> None:
        record = self._submit_energy(license_id="")
        self.assertEqual(record["state"], "candidate-blocked")
        self.assertIn("unrecognised-or-missing-license", record["reasons"])

    def test_duplicate_returns_existing_without_overwrite(self) -> None:
        first = self._submit_energy()
        again = self._submit_energy(answer="76 Wh")
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(again["claimed_answer"], "75 Wh")

    def test_held_out_benchmark_prompt_rejected(self) -> None:
        repo = Path(__file__).resolve().parents[2]
        bench = json.loads(
            (repo / "training" / "acceptance_benchmark_v1.json").read_text(encoding="utf-8")
        )
        prompt = bench["cases"][0]["prompt"]
        record = self.pipeline.submit(
            prompt=prompt, answer="75 Wh", source="web", license_id="CC-BY", origin="web"
        )
        self.assertEqual(record["state"], "rejected")
        self.assertIn("held-out-or-blind-benchmark-contamination", record["reasons"])

    def test_deterministic_validation_correct_and_incorrect(self) -> None:
        record = self._submit_energy()
        validated = self.pipeline.validate(record["id"])
        self.assertEqual(validated["state"], "validated")
        self.assertTrue(validated["validated_by"].startswith("deterministic-core"))

    def test_deterministic_mismatch_rejected(self) -> None:
        # Fresh prompt wording (still deterministic) with a wrong claim.
        record = self.pipeline.submit(
            prompt="A heater draws 100 W for 60 min. How much energy is consumed in Wh?",
            answer="999 Wh", source="web", license_id="CC-BY", origin="web",
        )
        result = self.pipeline.validate(record["id"])
        self.assertEqual(result["state"], "rejected")
        self.assertTrue(any(r.startswith("deterministic-mismatch") for r in result["reasons"]))

    def test_unverifiable_cannot_approve_without_override(self) -> None:
        record = self.pipeline.submit(
            prompt="What is the melting point behaviour of an unobtainium alloy in a smithy?",
            answer="42 K", source="web", license_id="CC-BY", origin="web",
        )
        self.pipeline.validate(record["id"])
        with self.assertRaises(ValueError):
            self.pipeline.approve(record["id"], "zain")
        approved = self.pipeline.approve(record["id"], "zain", allow_unverifiable=True)
        self.assertEqual(approved["state"], "approved")

    def test_promote_export_and_rollback(self) -> None:
        record = self._submit_energy()
        self.pipeline.validate(record["id"])
        self.pipeline.approve(record["id"], "zain")
        self.assertEqual(self.pipeline.export_training_examples(), [])
        entry = self.pipeline.promote()
        self.assertEqual(entry["revision"], 1)
        examples = self.pipeline.export_training_examples()
        self.assertEqual(examples, [{"prompt": record["prompt"], "response": "75 Wh"}])
        rolled = self.pipeline.rollback(0)
        self.assertEqual(rolled["corpus"], [])
        self.assertEqual(self.pipeline.export_training_examples(), [])
        # Rollback to revision 1 restores the corpus (reversible, no deletion).
        self.pipeline.rollback(1)
        self.assertEqual(len(self.pipeline.export_training_examples()), 1)

    def test_contradiction_against_verified_blocked(self) -> None:
        record = self._submit_energy()
        self.pipeline.validate(record["id"])
        self.pipeline.approve(record["id"], "zain")
        self.pipeline.promote()
        # A conflicting re-claim for the same prompt can never replace or
        # validate over the promoted record.
        dup = self._submit_energy(answer="76 Wh")
        self.assertEqual(dup["claimed_answer"], "75 Wh")
        self.assertEqual(len(self.pipeline.verified_corpus()), 1)


if __name__ == "__main__":
    unittest.main()
