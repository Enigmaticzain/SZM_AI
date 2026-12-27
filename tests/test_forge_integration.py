"""SZM Forge integration contract tests (contract szm-forge-intelligence/1.0)."""

from __future__ import annotations

import json
import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forge_integration import ForgeIntelligenceClient  # noqa: E402
from forge_integration.contract import (  # noqa: E402
    ComponentRef,
    DesignProposal,
    EvidenceRef,
    MaterialRef,
    ProjectContext,
    QuantityValue,
)
from forge_integration.examples import run_all  # noqa: E402

PROJECT = ProjectContext(project_id="demo", revision=7, as_of_date="2026-12-27")
COMPONENT = ComponentRef(component_id="fastener-m8-001")


class ForgeClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = ForgeIntelligenceClient()

    def test_fastener_question(self) -> None:
        resp = self.client.fastener_question(
            PROJECT, COMPONENT,
            preload=QuantityValue(12, "kN"), diameter=QuantityValue(8, "mm"))
        self.assertEqual(resp["status"], "ok")
        self.assertFalse(resp["may_mutate_project"])
        expected = 12000 / (math.pi * 8 * 8 / 4)
        actual = float(resp["detail"]["core"]["final"].split()[0])
        self.assertAlmostEqual(actual, expected, places=5)

    def test_gearbox_calculation(self) -> None:
        resp = self.client.gearbox_calculation(
            PROJECT, ComponentRef("gearbox-1"), gear_ratio=3,
            input_speed=QuantityValue(3000, "rpm"))
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(resp["detail"]["core"]["final"], "1000 rpm")

    def test_material_property_and_unknown(self) -> None:
        ok = self.client.material_property_request(
            PROJECT, MaterialRef("steel_s355"), "youngs_modulus")
        self.assertEqual(ok["status"], "ok")
        self.assertEqual(ok["detail"]["value"], "200 GPa")
        self.assertIn("verify", ok["detail"]["evidence"]["source"])
        bad = self.client.material_property_request(
            PROJECT, MaterialRef("unobtainium"), "youngs_modulus")
        self.assertEqual(bad["status"], "invalid")
        missing = self.client.material_property_request(
            PROJECT, MaterialRef("aluminium_6082"), "yield_strength")
        self.assertEqual(missing["status"], "missing-input")

    def test_thermal_interpretation_fresh_evidence(self) -> None:
        resp = self.client.interpret_thermal_result(
            PROJECT, COMPONENT, EvidenceRef("ev-7", revision=7),
            power=QuantityValue(18, "W"),
            thermal_resistance=QuantityValue(2.5, "K/W"),
            limit_rise=QuantityValue(60, "K"))
        self.assertEqual(resp["status"], "ok")
        self.assertEqual(resp["detail"]["temperature_rise"], "45 K")
        self.assertIn("within", resp["detail"]["interpretation"])

    def test_stale_evidence_rejected_three_ways(self) -> None:
        for evidence in (
            EvidenceRef("old-rev", revision=3),
            EvidenceRef("superseded", revision=7, superseded_by="ev-9"),
            EvidenceRef("expired", revision=7, expires_date="2025-06-01"),
        ):
            resp = self.client.interpret_thermal_result(
                PROJECT, COMPONENT, evidence,
                power=QuantityValue(18, "W"),
                thermal_resistance=QuantityValue(2.5, "K/W"))
            self.assertEqual(resp["status"], "stale-evidence", msg=evidence.evidence_id)
            self.assertFalse(resp["may_mutate_project"])

    def test_design_proposal_requires_forge_approval(self) -> None:
        resp = self.client.design_change_proposal(
            PROJECT,
            DesignProposal("gearbox-1", "ratio 3:1 -> 4:1", "more torque", base_revision=7))
        self.assertEqual(resp["status"], "proposal")
        self.assertTrue(resp["requires_forge_approval"])
        self.assertFalse(resp["may_mutate_project"])
        stale = self.client.design_change_proposal(
            PROJECT,
            DesignProposal("gearbox-1", "ratio 3:1 -> 4:1", "more torque", base_revision=3))
        self.assertEqual(stale["status"], "denied")

    def test_direct_mutation_always_denied(self) -> None:
        resp = self.client.request_mutation(PROJECT, "apply_design_change")
        self.assertEqual(resp["status"], "denied")
        self.assertFalse(resp["may_mutate_project"])

    def test_missing_input_response(self) -> None:
        resp = self.client.fastener_question(
            PROJECT, COMPONENT, preload=QuantityValue(12, "kN"), diameter=None)
        self.assertEqual(resp["status"], "missing-input")
        self.assertEqual(resp["detail"]["missing_inputs"], ["diameter"])

    def test_mathematically_invalid_request(self) -> None:
        resp = self.client.fastener_question(
            PROJECT, COMPONENT,
            preload=QuantityValue(12, "kg"), diameter=QuantityValue(8, "mm"))
        self.assertEqual(resp["status"], "invalid")
        negative = self.client.gearbox_calculation(
            PROJECT, COMPONENT, gear_ratio=-2,
            input_speed=QuantityValue(3000, "rpm"))
        self.assertEqual(negative["status"], "invalid")

    def test_all_eight_fixture_demonstrations(self) -> None:
        responses = run_all()
        self.assertEqual(
            [r["status"] for r in responses],
            ["ok", "ok", "ok", "ok", "stale-evidence", "proposal",
             "missing-input", "invalid"],
        )
        self.assertTrue(all(r["may_mutate_project"] is False for r in responses))
        self.assertTrue(all(r["contract"] == "szm-forge-intelligence/1.0" for r in responses))

    def test_manifest_covers_contract(self) -> None:
        manifest = json.loads(
            (REPO_ROOT / "forge_integration" / "integration_manifest.json").read_text(
                encoding="utf-8")
        )
        self.assertEqual(manifest["contract"], "szm-forge-intelligence/1.0")
        self.assertFalse(manifest["permission_model"]["may_mutate_project"])
        ops = {op["name"] for op in manifest["operations"]}
        self.assertTrue(
            {"fastener_question", "gearbox_calculation", "material_property_request",
             "interpret_thermal_result", "design_change_proposal"} <= ops
        )
        self.assertEqual(len(manifest["demonstrations"]), 8)


if __name__ == "__main__":
    unittest.main()
