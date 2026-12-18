"""CPU-only tests for the part-first SZM AI core.

Run from the repository root:

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from szm_ai import SzmAI, default_parts, run_benchmark
from szm_ai.benchmark import default_benchmark_path
from szm_ai.contracts import EngineeringRequest
from szm_ai.parts import (
    CallableBackend,
    EngineeringPart,
    InspectionPart,
    KnowledgePart,
    ModelReasoningPart,
)
from szm_ai.units import Quantity, convert, find_quantity, format_number, normalize_unit


class UnitKernelTests(unittest.TestCase):
    def test_energy_conversion(self) -> None:
        self.assertAlmostEqual(convert(270000, "J", "Wh"), 75.0)

    def test_time_conversion(self) -> None:
        self.assertAlmostEqual(convert(25, "min", "s"), 1500.0)

    def test_mass_flow_conversion(self) -> None:
        self.assertAlmostEqual(convert(12, "kg/s", "g/s"), 12000.0)

    def test_normalize_unit_is_case_insensitive(self) -> None:
        self.assertEqual(normalize_unit("kw"), "kW")
        self.assertEqual(normalize_unit("KG/S"), "kg/s")

    def test_incompatible_dimensions_raise(self) -> None:
        with self.assertRaises(ValueError):
            convert(1.0, "W", "K")

    def test_find_quantity_canonicalizes(self) -> None:
        quantity = find_quantity("runs for 25 min", ["min", "s"], canonical="s")
        self.assertIsNotNone(quantity)
        self.assertAlmostEqual(quantity.value, 1500.0)

    def test_quantity_to(self) -> None:
        self.assertAlmostEqual(Quantity(2.5, "K/W").to("K/W").value, 2.5)

    def test_format_number_trims_float_noise(self) -> None:
        self.assertEqual(format_number(0.2400000000000019), "0.24")
        self.assertEqual(format_number(75.00000000000001), "75")
        self.assertEqual(format_number(0.0), "0")


class EngineeringPartTests(unittest.TestCase):
    def setUp(self) -> None:
        self.part = EngineeringPart()

    def _final(self, question: str) -> str:
        result = self.part.handle(EngineeringRequest(question=question))
        self.assertIsNotNone(result)
        self.assertIsNotNone(result.final)
        return result.final

    def test_energy(self) -> None:
        self.assertEqual(
            self._final("A lab heater draws 180 W for 25 min. How much energy is consumed in Wh?"),
            "75 Wh",
        )

    def test_clearance(self) -> None:
        self.assertEqual(
            self._final(
                "A bore measures 32.18 mm and the mating pin measures 31.94 mm. "
                "What is the diametral clearance in mm?"
            ),
            "0.24 mm",
        )

    def test_thermal(self) -> None:
        self.assertEqual(
            self._final(
                "A component dissipates 18 W through a thermal resistance of 2.5 K/W. "
                "What is the temperature rise in K?"
            ),
            "45 K",
        )

    def test_sampling(self) -> None:
        self.assertEqual(
            self._final("A sensor logger samples every 4 ms. What is the Nyquist frequency in Hz?"),
            "125 Hz",
        )

    def test_force_balance(self) -> None:
        self.assertEqual(
            self._final(
                "A 600 N load is placed at the center of a weightless simply supported beam. "
                "What is the reaction force at each support in N?"
            ),
            "300 N",
        )

    def test_mass_flow(self) -> None:
        self.assertEqual(
            self._final(
                "A fluid of density 800 kg/m^3 flows at 0.015 m^3/s. "
                "What is the mass flow rate in kg/s?"
            ),
            "12 kg/s",
        )

    def test_declines_disposition_questions(self) -> None:
        result = self.part.handle(
            EngineeringRequest(
                question=(
                    "Allowable dimensional range is 8.000 mm to 8.040 mm. "
                    "Measurement is 8.038 mm with uncertainty +/-0.006 mm. "
                    "Rule: PASS if fully inside, FAIL if disjoint, otherwise REVIEW. "
                    "What is the disposition?"
                )
            )
        )
        self.assertIsNone(result)


class InspectionPartTests(unittest.TestCase):
    def setUp(self) -> None:
        self.part = InspectionPart()

    def _result(self, question: str):
        result = self.part.handle(EngineeringRequest(question=question))
        self.assertIsNotNone(result)
        return result

    def test_interval_is_review(self) -> None:
        result = self._result(
            "Allowable dimensional range is 8.000 mm to 8.040 mm. Measurement is 8.038 mm "
            "with uncertainty +/-0.006 mm. Rule: PASS if the uncertainty interval is fully "
            "inside the allowable range, FAIL if disjoint, otherwise REVIEW. "
            "What is the disposition? Answer PASS, FAIL, or REVIEW."
        )
        self.assertEqual(result.final, "REVIEW")

    def test_disjoint_is_fail(self) -> None:
        result = self._result(
            "Allowable dimensional range is 5.00 mm to 5.10 mm. Measurement uncertainty "
            "interval is 5.14 mm to 5.18 mm. Rule: PASS if the uncertainty interval is fully "
            "inside the allowable range, FAIL if disjoint, otherwise REVIEW. "
            "What is the disposition? Answer PASS, FAIL, or REVIEW."
        )
        self.assertEqual(result.final, "FAIL")

    def test_contained_is_pass(self) -> None:
        result = self._result(
            "Allowable dimensional range is 5.00 mm to 5.10 mm. Measurement is 5.05 mm with "
            "uncertainty +/-0.01 mm. Rule: PASS if the uncertainty interval is fully inside "
            "the allowable range, FAIL if disjoint, otherwise REVIEW. What is the disposition?"
        )
        self.assertEqual(result.final, "PASS")

    def test_insufficient_names_missing_load(self) -> None:
        result = self._result(
            "A beam deflects 0.2 mm under an unknown applied load. Can the stiffness be "
            "computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input."
        )
        self.assertEqual(result.final, "INSUFFICIENT")
        self.assertRegex(result.explanation.lower(), r"\b(force|load)\b")

    def test_missing_traceability_is_hold(self) -> None:
        result = self._result(
            "A dimensional inspection measurement lacks the required traceable calibration ID "
            "for release. Should the disposition be RELEASE or HOLD?"
        )
        self.assertEqual(result.final, "HOLD")


class KnowledgePartTests(unittest.TestCase):
    def test_retrieves_traceability_note(self) -> None:
        part = KnowledgePart()
        scored = part.search("explain calibration traceability and release")
        self.assertTrue(scored)
        self.assertEqual(scored[0][1].source, "metrology/calibration-traceability")

    def test_returns_evidence_not_a_number(self) -> None:
        part = KnowledgePart()
        result = part.handle(EngineeringRequest(question="What is Nyquist sampling?"))
        self.assertIsNotNone(result)
        self.assertIsNone(result.final)
        self.assertTrue(result.evidence)
        self.assertTrue(result.evidence[0].source.startswith("signal-processing/"))

    def test_unrelated_question_declines(self) -> None:
        part = KnowledgePart()
        self.assertIsNone(part.handle(EngineeringRequest(question="Tell me a joke about cats.")))


class ReasoningPartTests(unittest.TestCase):
    def test_backend_answer_is_normalized(self) -> None:
        part = ModelReasoningPart(CallableBackend(lambda prompt: "FINAL: 42 N\nBecause it is."))
        result = part.handle(EngineeringRequest(question="What is the force?"))
        self.assertIsNotNone(result)
        self.assertEqual(result.final, "42 N")
        self.assertEqual(result.explanation, "Because it is.")

    def test_no_backend_declines(self) -> None:
        self.assertIsNone(ModelReasoningPart(None).handle(EngineeringRequest(question="anything")))

    def test_backend_failure_is_contained(self) -> None:
        def boom(prompt: str) -> str:
            raise RuntimeError("offline")

        result = ModelReasoningPart(CallableBackend(boom)).handle(
            EngineeringRequest(question="anything")
        )
        self.assertIsNotNone(result)
        self.assertIsNone(result.final)
        self.assertTrue(result.warnings)


class AssemblyTests(unittest.TestCase):
    def test_default_part_order(self) -> None:
        system = SzmAI(default_parts())
        self.assertEqual(system.part_names(), ["inspection", "engineering", "knowledge"])

    def test_routes_numeric_question_to_engineering(self) -> None:
        system = SzmAI(default_parts())
        self.assertEqual(
            system.answer("A lab heater draws 180 W for 25 min. Energy in Wh?").part,
            "engineering",
        )

    def test_routes_disposition_to_inspection(self) -> None:
        system = SzmAI(default_parts())
        result = system.answer(
            "A dimensional inspection measurement lacks the required traceable calibration ID "
            "for release. Should the disposition be RELEASE or HOLD?"
        )
        self.assertEqual(result.part, "inspection")
        self.assertEqual(result.final, "HOLD")

    def test_routes_concept_to_knowledge(self) -> None:
        system = SzmAI(default_parts())
        self.assertEqual(system.answer("Explain Nyquist sampling.").part, "knowledge")

    def test_model_is_last_resort(self) -> None:
        backend = CallableBackend(lambda prompt: "FINAL: 7\nLucky number.")
        system = SzmAI(default_parts(model_backend=backend))
        result = system.answer("Pick a lucky number for the workshop.")
        self.assertEqual(result.part, "reasoning")
        self.assertEqual(result.final, "7")

    def test_unanswered_request_is_explicit(self) -> None:
        system = SzmAI(default_parts(include_knowledge=False))
        result = system.answer("Tell me a joke about cats.")
        self.assertEqual(result.part, "assembly")
        self.assertIsNone(result.final)
        self.assertTrue(result.warnings)

    def test_render_has_single_leading_final_line(self) -> None:
        system = SzmAI(default_parts())
        text = system.answer_text("A lab heater draws 180 W for 25 min. Energy in Wh?")
        self.assertTrue(text.startswith("FINAL: 75 Wh\n"))
        self.assertEqual(text.upper().count("FINAL:"), 1)


class AcceptanceBenchmarkTests(unittest.TestCase):
    def test_benchmark_file_exists(self) -> None:
        self.assertTrue(default_benchmark_path().exists())

    def test_assembled_system_scores_10_of_10(self) -> None:
        report = run_benchmark(SzmAI(default_parts()))
        self.assertEqual(report["count"], 10)
        self.assertEqual(report["pass"], 10, msg=report["by_case"])
        self.assertEqual(report["failed_guards"], [])

    def test_every_answer_has_exactly_one_final_line(self) -> None:
        report = run_benchmark(SzmAI(default_parts()))
        for row in report["answers"]:
            self.assertTrue(row["answer"].upper().startswith("FINAL:"), msg=row["id"])
            self.assertEqual(row["answer"].upper().count("FINAL:"), 1, msg=row["id"])


if __name__ == "__main__":
    unittest.main()
