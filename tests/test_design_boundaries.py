"""Public regressions for requirement, precision and advisory boundaries."""
import unittest

from evaluation.manufacturing_gate import A
from forge_integration import ForgeIntelligenceClient
from forge_integration.contract import ComponentRef, DesignProposal, EvidenceRef, ProjectContext, QuantityValue
from szm_ai import SzmAI
from szm_ai.units import convert


class DesignBoundaries(unittest.TestCase):
    def test_prefix_and_interference(self):
        for high, low in [("MA","mA"), ("MV","mV"), ("MN","mN"), ("MJ","mJ"), ("MWh","mWh"),
                          ("MPa","mPa"), ("MHz","mHz"), ("Mohm","mohm")]:
            self.assertAlmostEqual(convert(1, high, low)/1e9, 1)
        result = SzmAI().answer("Nominal fit. Bore 1 mm. Pin 1.0000000000000000000000000000001 mm.")
        self.assertEqual(result.confidence, 0)
        self.assertEqual(result.analysis["status"], "unsupported_analysis")

    def test_fixed_limits_are_still_constraints(self):
        for extra, expected in [(" Minimum thickness 9 mm.", "feasible"),
                                (" Maximum thickness 9 mm.", "proven_infeasible"),
                                (" Minimum thickness 11 mm. Maximum thickness 10 mm.", "conflicting_requirements")]:
            self.assertEqual(SzmAI().answer(A+extra).analysis["status"], expected)
        self.assertEqual(SzmAI().answer(A.replace("at most ", "")).analysis["changes"][0]["proposed"], 10)

    def test_freshness_and_identity(self):
        client = ForgeIntelligenceClient()
        project = ProjectContext("test", 1, "2026-01-01")
        for e in (EvidenceRef("future", 2), EvidenceRef(" ", 1), EvidenceRef("e", True),
                  EvidenceRef("e", 1, issued_date="2026-02-01"), EvidenceRef("e", 1, expires_date="invalid")):
            self.assertFalse(client.validate_evidence(project, e)["usable"])
            r = client.analyze_design(project, ComponentRef("part"), A, base_revision=1, evidence=e)
            self.assertEqual(r["status"], "stale-evidence")
        for revision in (None, True, 1.0, -1):
            proposal = DesignProposal("part", "edit", "for review", base_revision=revision)
            self.assertEqual(client.design_change_proposal(project, proposal)["status"], "denied")

    def test_thermal_verdict_uses_supplied_precision(self):
        for power, resistance, limit, expected in [(1.0000004, 1, 1, "above"), (.1, 3, .3, "within")]:
            decision = ForgeIntelligenceClient().interpret_thermal_result(
                ProjectContext("test", 1), ComponentRef("part"), EvidenceRef("ref", 1),
                power=QuantityValue(power, "W"), thermal_resistance=QuantityValue(resistance, "K/W"),
                limit_rise=QuantityValue(limit, "K"))
            self.assertIn(expected, decision["detail"]["interpretation"])
            self.assertEqual(decision["detail"]["core"]["calculations"][0]["inputs"]["power_W"], power)
