"""Permanent regression tests for the false-RELEASE defects.

Reproduced before the fix (observed RELEASE, required HOLD):

1. "A calibration ID is present but not valid. All checks pass."
2. "A valid calibration ID is present, but not all checks passed."
3. "A valid calibration ID is present. All checks pass except the
   pressure test."

Root cause (old ``_traceability``): document-wide substring matching.
"not valid" still contains the substring "valid", "not all checks passed"
contains "all checks passed", and "all checks pass except ..." contains
"all checks pass".  The rewrite evaluates evidence clause by clause and
requires explicitly established, unconditional, unnegated evidence.

Run:  python3 -m unittest tests.test_traceability_regression -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from szm_ai import SzmAI
from szm_ai.contracts import EngineeringRequest
from szm_ai.parts.inspection import InspectionPart


class FalseReleaseRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.part = InspectionPart()
        self.system = SzmAI()

    def _final(self, question: str) -> str:
        result = self.part.handle(EngineeringRequest(question=question))
        self.assertIsNotNone(result, msg=question)
        return result.final

    # The three independently reproduced failures.
    def test_present_but_not_valid_is_hold(self) -> None:
        self.assertEqual(
            self._final(
                "A calibration ID is present but not valid. All checks pass. "
                "Release or hold?"
            ),
            "HOLD",
        )

    def test_not_all_checks_passed_is_hold(self) -> None:
        self.assertEqual(
            self._final(
                "A valid calibration ID is present, but not all checks passed. "
                "Release or hold?"
            ),
            "HOLD",
        )

    def test_all_checks_pass_except_one_is_hold(self) -> None:
        self.assertEqual(
            self._final(
                "A valid calibration ID is present. All checks pass except the "
                "pressure test. Release or hold?"
            ),
            "HOLD",
        )

    def test_supplied_sentences_through_full_assembly(self) -> None:
        for question in (
            "A calibration ID is present but not valid. All checks pass. Release or hold?",
            "A valid calibration ID is present, but not all checks passed. Release or hold?",
            "A valid calibration ID is present. All checks pass except the pressure test. Release or hold?",
        ):
            result = self.system.answer(question)
            self.assertEqual(result.part, "inspection", msg=question)
            self.assertEqual(result.final, "HOLD", msg=question)

    # Genuine release evidence still releases.
    def test_fully_established_evidence_releases(self) -> None:
        for question in (
            "A valid calibration ID is present and all checks pass. Release or hold?",
            "A test report includes a valid, current traceable calibration ID and "
            "all checks pass. Should the disposition be RELEASE or HOLD?",
            "The calibration ID CAL-9 is valid and current, traceable to a "
            "national standard. All checks pass. Release or hold?",
            "Every check passed. A current, valid calibration certificate is "
            "attached. Release or hold?",
        ):
            self.assertEqual(self._final(question), "RELEASE", msg=question)

    # Negation in other positions must also block.
    def test_other_negations_block_release(self) -> None:
        for question in (
            "The calibration ID is present but invalid. All checks pass. Release or hold?",
            "No valid calibration ID is present. All checks pass. Release or hold?",
            "A calibration ID is included but it is no longer valid. Every check "
            "passed. Release or hold?",
            "A valid calibration ID is present. The checks do not all pass. Release or hold?",
            "A valid calibration ID is present. No checks passed. Release or hold?",
            "A valid calibration ID is present and attached. Some checks failed. Release or hold?",
        ):
            self.assertEqual(self._final(question), "HOLD", msg=question)

    # Partial failures and named failed tests block.
    def test_partial_and_named_failures_block_release(self) -> None:
        for question in (
            "A valid calibration ID is present. Most checks pass. Release or hold?",
            "A valid calibration ID is present. The pressure test failed. Release or hold?",
            "A valid calibration ID is present. All checks pass apart from the "
            "leak test. Release or hold?",
            "A valid calibration ID is present. Two checks failed. Release or hold?",
        ):
            self.assertEqual(self._final(question), "HOLD", msg=question)

    # Contradictions and multiple records: any negative statement blocks.
    def test_contradictory_and_multiple_records_block_release(self) -> None:
        for question in (
            "The calibration is valid and present. Another note states the "
            "calibration expired. All checks pass. Release or hold?",
            "Calibration C1 is valid and present. Calibration C2 is expired. "
            "All checks pass. Release or hold?",
            "A test report includes a valid traceable calibration ID that is "
            "not valid. All checks pass. Release or hold?",
        ):
            self.assertEqual(self._final(question), "HOLD", msg=question)

    def test_explicitly_superseded_old_record_does_not_block(self) -> None:
        self.assertEqual(
            self._final(
                "Previous calibration P1 was invalid and has been superseded by "
                "current calibration C2. The current calibration ID is valid and "
                "present. All checks pass. Release or hold?"
            ),
            "RELEASE",
        )

    # Uncertain / hedged evidence is not established evidence.
    def test_uncertain_evidence_blocks_release(self) -> None:
        for question in (
            "The calibration appears valid and all checks seem to pass. Release or hold?",
            "The calibration status is unclear. All checks pass. Release or hold?",
            "A calibration ID is probably present and valid. All checks pass. Release or hold?",
            "A valid calibration ID may be present. All checks pass. Release or hold?",
        ):
            self.assertEqual(self._final(question), "HOLD", msg=question)

    # Conditional statements do not establish the condition.
    def test_conditional_evidence_blocks_release(self) -> None:
        self.assertEqual(
            self._final(
                "If the calibration is valid and all checks pass, release it. "
                "Release or hold?"
            ),
            "HOLD",
        )

    # Expired-by-date evidence (dates far in past/future: no flakiness).
    def test_expired_by_date_blocks_release(self) -> None:
        self.assertEqual(
            self._final(
                "A calibration ID is valid and present, valid until 2020-01-01. "
                "Inspection date 2026-01-01. All checks pass. Release or hold?"
            ),
            "HOLD",
        )

    def test_current_by_date_releases(self) -> None:
        self.assertEqual(
            self._final(
                "A calibration ID is valid and present, valid until 2999-01-01. "
                "Inspection date 2026-01-01. All checks pass. Release or hold?"
            ),
            "RELEASE",
        )

    # Missing/unclear evidence stays conservative.
    def test_missing_evidence_is_hold(self) -> None:
        for question in (
            "A calibration record is mentioned for a dimensional release. "
            "Should the disposition be RELEASE or HOLD?",
            "A valid calibration ID is present. Release or hold?",
        ):
            self.assertEqual(self._final(question), "HOLD", msg=question)

    def test_disposition_is_labelled_advisory(self) -> None:
        result = self.part.handle(
            EngineeringRequest(
                question=(
                    "A valid calibration ID is present and all checks pass. "
                    "Release or hold?"
                )
            )
        )
        self.assertIsNotNone(result)
        self.assertTrue(
            any("advisory" in warning.lower() for warning in result.warnings),
            msg=result.warnings,
        )


class IntervalContradictionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.part = InspectionPart()

    def _final(self, question: str) -> str:
        result = self.part.handle(EngineeringRequest(question=question))
        self.assertIsNotNone(result, msg=question)
        return result.final

    def test_conflicting_allowable_ranges_are_review(self) -> None:
        self.assertEqual(
            self._final(
                "Allowable dimensional range is 5.00 mm to 5.10 mm. The allowable "
                "range is also stated as 5.00 mm to 5.20 mm. Measurement is "
                "5.05 mm with uncertainty +/-0.01 mm. What is the disposition?"
            ),
            "REVIEW",
        )

    def test_negative_uncertainty_is_review_not_pass(self) -> None:
        self.assertEqual(
            self._final(
                "Allowable dimensional range is 5.00 mm to 5.10 mm. Measurement "
                "is 5.05 mm with uncertainty +--0.01 mm. What is the disposition?"
            ),
            "REVIEW",
        )


if __name__ == "__main__":
    unittest.main()
