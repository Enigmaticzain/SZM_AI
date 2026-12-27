"""Unit-representation, temperature-semantics and new-calculator tests.

Independently computed expectations (plain arithmetic in the test, not via
szm_ai) for every case.  Run: python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from szm_ai import SzmAI
from szm_ai.parts.engineering import CALCULATOR_SPECS, EngineeringPart
from szm_ai.contracts import EngineeringRequest
from szm_ai.units import (
    convert,
    convert_absolute_temperature,
    convert_temperature_difference,
    find_quantity,
    normalize_unit,
)


class TorqueSpellingTests(unittest.TestCase):
    def test_space_separated_newton_metre_routes_to_calculator(self) -> None:
        system = SzmAI()
        for spelling in ("N m", "N·m", "N.m", "Nm", "newton metres", "newton meters"):
            result = system.answer(
                f"A shaft transmits 10 {spelling} of torque at 100 rad/s. "
                "What is the shaft power in W?"
            )
            self.assertEqual(result.part, "engineering", msg=spelling)
            self.assertEqual(result.final, "1000 W", msg=spelling)

    def test_find_quantity_spaced_density(self) -> None:
        quantity = find_quantity("density is 800 kg / m^3 here", ["kg/m^3"], canonical="kg/m^3")
        self.assertIsNotNone(quantity)
        self.assertAlmostEqual(quantity.value, 800.0)

    def test_normalize_torque_spellings(self) -> None:
        self.assertEqual(normalize_unit("N m"), "N.m")
        self.assertEqual(normalize_unit("Nm"), "N.m")
        self.assertEqual(normalize_unit("newton metres"), "N.m")


class CaseSensitiveUnitTests(unittest.TestCase):
    def test_megawatt_is_not_milliwatt(self) -> None:
        self.assertAlmostEqual(convert(1.5, "MW", "kW"), 1500.0)
        self.assertAlmostEqual(convert(500, "mW", "W"), 0.5)
        mega = find_quantity("motor rated 2 MW", ["mW", "W", "kW", "MW"], canonical="W")
        milli = find_quantity("sensor uses 2 mW", ["mW", "W", "kW", "MW"], canonical="W")
        self.assertAlmostEqual(mega.value, 2e6)
        self.assertAlmostEqual(milli.value, 2e-3)

    def test_mpa_versus_pa(self) -> None:
        self.assertAlmostEqual(convert(2, "MPa", "Pa"), 2e6)
        self.assertAlmostEqual(convert(2, "MPa", "kPa"), 2000.0)


class TemperatureSemanticsTests(unittest.TestCase):
    def test_absolute_conversion_is_affine(self) -> None:
        self.assertAlmostEqual(convert_absolute_temperature(20, "°C", "K"), 293.15)
        self.assertAlmostEqual(convert_absolute_temperature(32, "°F", "°C"), 0.0)
        self.assertAlmostEqual(convert_absolute_temperature(0, "K", "°C"), -273.15)

    def test_difference_conversion_is_linear(self) -> None:
        self.assertAlmostEqual(convert_temperature_difference(20, "°C", "K"), 20.0)
        self.assertAlmostEqual(convert_temperature_difference(18, "°F", "K"), 10.0)

    def test_below_absolute_zero_rejected(self) -> None:
        with self.assertRaises(ValueError):
            convert_absolute_temperature(-300, "°C", "K")
        with self.assertRaises(ValueError):
            convert_absolute_temperature(-1, "K", "°C")

    def test_system_distinguishes_absolute_and_difference(self) -> None:
        system = SzmAI()
        absolute = system.answer("What is 20 °C in K?")
        difference = system.answer("What is a temperature difference of 20 °C in K?")
        self.assertEqual(absolute.final, "293.15 K")
        self.assertEqual(difference.final, "20 K")
        impossible = system.answer("Convert -300 °C to K. What is that in K?")
        self.assertIsNone(impossible.final)


class NewCalculatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.part = EngineeringPart()
        self.system = SzmAI()

    def _final(self, question: str) -> str:
        result = self.system.answer(question)
        self.assertIsNotNone(result.final, msg=question)
        return result.final

    def test_gear_output_speed(self) -> None:
        self.assertEqual(
            self._final(
                "A gearbox has gear ratio 3:1. Input speed is 3000 rpm. "
                "What is the output speed in rpm?"
            ),
            "1000 rpm",
        )

    def test_gear_output_torque(self) -> None:
        self.assertEqual(
            self._final(
                "A gearbox has gear ratio 4:1. Input torque is 10 N.m. "
                "What is the output torque in N.m?"
            ),
            "40 N.m",
        )

    def test_hydrostatic_pressure(self) -> None:
        self.assertEqual(
            self._final(
                "Hydrostatic pressure in water density 1000 kg/m^3 at depth 3 m. "
                "What is the pressure in kPa?"
            ),
            "29.43 kPa",
        )

    def test_dynamic_pressure(self) -> None:
        self.assertEqual(
            self._final(
                "What is the dynamic pressure of fluid density 1.2 kg/m^3 moving "
                "at 10 m/s in Pa?"
            ),
            "60 Pa",
        )

    def test_axial_deformation(self) -> None:
        expected = 10000 * 2 / (0.001 * 200e9) * 1000  # mm
        self.assertEqual(
            self._final(
                "A rod of length 2 m and area 0.001 m^2 with Young's modulus "
                "200 GPa carries 10000 N. What is the axial deformation in mm?"
            ),
            f"{expected:g} mm",
        )

    def test_simply_supported_deflection(self) -> None:
        expected = 1000 * 2**3 / (48 * 200e9 * 8e-6) * 1000  # mm
        result = self._final(
            "Simply supported beam deflection: force 1000 N, length 2 m, Young's "
            "modulus 200 GPa, moment of inertia 8e-6 m^4. What is the deflection in mm?"
        )
        self.assertAlmostEqual(float(result.split()[0]), expected, places=5)

    def test_cutting_speed(self) -> None:
        expected = math.pi * 10 * 1000 / 1000
        result = self._final(
            "A drill of diameter 10 mm rotates at 1000 rpm. What is the cutting "
            "speed in m/min?"
        )
        self.assertAlmostEqual(float(result.split()[0]), expected, places=5)

    def test_voltage_divider(self) -> None:
        self.assertEqual(
            self._final(
                "A voltage divider has input 12 V, R1 is 1 kohm and R2 is 2 kohm. "
                "What is the output voltage in V?"
            ),
            "8 V",
        )

    def test_specific_heat_energy(self) -> None:
        self.assertEqual(
            self._final(
                "How much heat is required to raise 2 kg of material with specific "
                "heat 500 J/(kg.K) by 30 K in J?"
            ),
            "30000 J",
        )

    def test_reliability_exponential(self) -> None:
        result = self._final(
            "A system has MTBF of 1000 h. What is the reliability at 500 h in percent?"
        )
        self.assertAlmostEqual(float(result.split()[0]), math.exp(-0.5) * 100, places=4)
        self.assertTrue(result.endswith("%"))

    def test_generic_unit_conversion_and_dimension_rejection(self) -> None:
        self.assertEqual(self._final("What is 1000000 Pa in MPa?"), "1 MPa")
        self.assertEqual(self._final("Convert 2.5 km to m. What is that in m?"), "2500 m")
        bad = self.system.answer("What is 5 kg in m?")
        self.assertIsNone(bad.final)

    def test_structured_answer_contract(self) -> None:
        payload = self.system.structured_answer(
            "A lab heater draws 180 W for 25 min. Energy in Wh?"
        )
        self.assertEqual(payload["final"], "75 Wh")
        self.assertEqual(payload["verification_status"], "deterministic-verified")
        self.assertFalse(payload["model_participated"])
        self.assertEqual(payload["calculations"][0]["formula"], "E = P * t")
        self.assertIn("deterministic", payload["confidence_semantics"])

    def test_model_cannot_override_deterministic_hold(self) -> None:
        from szm_ai import default_parts
        from szm_ai.parts import CallableBackend

        system = SzmAI(
            default_parts(model_backend=CallableBackend(lambda p: "FINAL: RELEASE\nGo."))
        )
        result = system.answer(
            "A calibration ID is present but not valid. All checks pass. Release or hold?"
        )
        self.assertEqual(result.part, "inspection")
        self.assertEqual(result.final, "HOLD")

    def test_registry_is_complete_and_unique(self) -> None:
        ids = [spec.identifier for spec in CALCULATOR_SPECS]
        self.assertEqual(len(ids), len(set(ids)))
        for spec in CALCULATOR_SPECS:
            self.assertTrue(spec.formula, msg=spec.identifier)
            self.assertTrue(spec.source, msg=spec.identifier)
            self.assertTrue(spec.applicability, msg=spec.identifier)


if __name__ == "__main__":
    unittest.main()
