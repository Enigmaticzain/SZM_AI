"""Desktop bridge + structured-response contract tests."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from szm_ai import SzmAI
from szm_ai.desktop_bridge import MAX_QUESTION_LENGTH, handle_ask


class DesktopBridgeTests(unittest.TestCase):
    def test_valid_question_answers(self) -> None:
        payload = handle_ask({"question": "A lab heater draws 180 W for 25 min. Energy in Wh?"})
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["result"]["final"], "75 Wh")

    def test_space_separated_torque_reaches_core(self) -> None:
        payload = handle_ask(
            {"question": "A shaft transmits 10 N m of torque at 100 rad/s. What is the shaft power in W?"}
        )
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["result"]["part"], "engineering")
        self.assertEqual(payload["result"]["final"], "1000 W")

    def test_invalid_payloads_rejected(self) -> None:
        for bad in (None, "x", {}, {"question": ""}, {"question": 3},
                    {"question": "x" * (MAX_QUESTION_LENGTH + 1)}):
            self.assertFalse(handle_ask(bad)["ok"], msg=repr(bad)[:80])

    def test_structured_answer_marks_model_unverified(self) -> None:
        from szm_ai import default_parts
        from szm_ai.parts import CallableBackend

        system = SzmAI(default_parts(model_backend=CallableBackend(lambda p: "FINAL: 7\nLucky.")))
        payload = system.structured_answer("Pick a lucky number.")
        self.assertEqual(payload["verification_status"], "model-unverified")
        self.assertTrue(payload["model_participated"])

    def test_structured_answer_insufficient_status(self) -> None:
        payload = SzmAI().structured_answer(
            "A beam deflects 0.2 mm under an unknown applied load. "
            "Can the stiffness be computed?"
        )
        self.assertEqual(payload["final"], "INSUFFICIENT")
        self.assertEqual(payload["verification_status"], "deterministic-insufficient-evidence")


if __name__ == "__main__":
    unittest.main()
