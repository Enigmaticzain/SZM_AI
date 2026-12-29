"""Bounded extensions and permissioned proposal tests through public interfaces."""
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
import json
import random
import subprocess
import sys
import unittest

from forge_integration import ForgeIntelligenceClient
from forge_integration.contract import ComponentRef, EvidenceRef, ProjectContext
from forge_integration.manufacturing_demo import CASES, demo
from szm_ai import SzmAI

DC = "DC power and energy. Voltage 12 V ±1 V. Current 500 mA ±100 mA. Duration 30 min ±60 s."
FIT = "Nominal fit. Shaft 9.98 mm ±0.01 mm. Bore 1 cm ±0.01 mm."


def analyze(question, **options):
    return SzmAI().answer(question, metadata={"manufacturing": options}).analysis


class BoundedExtensions(unittest.TestCase):
    def test_fit_line_interference_and_missing(self):
        exact = analyze(FIT+" Maximum radial clearance 0.02 mm.")
        self.assertEqual(exact["status"], "feasible")
        row = exact["alternatives"][0]
        self.assertEqual(row["performance"]["clearance"], [0, .01, .02])
        self.assertFalse(row["interference_possible"])
        self.assertEqual(analyze(FIT+" Minimum radial clearance 0.001 mm.")["status"], "proven_infeasible")
        interference = FIT.replace("9.98", "10.04")
        row = analyze(interference)["alternatives"][0]
        self.assertTrue(row["interference_certain"])
        self.assertEqual(analyze(interference+" Minimum radial clearance -0.03 mm. "
                                 "Maximum radial clearance -0.01 mm.")["status"], "feasible")
        self.assertEqual(analyze("Nominal fit. Bore 5 mm ±0.1 mm.")["status"], "insufficient_information")
        self.assertEqual(analyze("Nominal fit. Bore 5 mm. Pin 5 mm. Worst case clearance.")["status"],
                         "insufficient_information")

    def test_dc_extreme_constant_conditions(self):
        exact = analyze(DC+" Maximum power 7.8 W. Minimum energy 7656 J. Maximum energy 14508 J.")
        self.assertEqual(exact["status"], "feasible")
        estimates = exact["alternatives"][0]["performance"]
        self.assertEqual(estimates["power"], [4.4, 6, 7.8])
        self.assertEqual(estimates["energy"], [7656/3600, 3, 14508/3600])
        for q, status in [
            (" Maximum power 7799 mW.", "proven_infeasible"),
            (" Minimum energy 7657 J.", "proven_infeasible"),
            (" Maximum power 3 V.", "unsupported_analysis"),
            (" Maximum power 3 W. Minimum power 4 W.", "conflicting_requirements"),
        ]:
            self.assertEqual(analyze(DC+q)["status"], status)
        self.assertEqual(analyze(DC.replace("500 mA", "50 mA"))["status"], "unsupported_analysis")
        self.assertEqual(analyze(DC.split("Duration")[0])["status"], "insufficient_information")

    def test_dc_and_fit_rational_corner_oracles(self):
        rng = random.Random(823)
        for _ in range(40):
            v, i, t = [rng.randrange(10, 250) for _ in range(3)]
            result = analyze(f"DC power and energy. Voltage {v} V ±1 V. Current {i} mA ±5 mA. "
                             f"Duration {t} min ±2 min.")
            endpoints = [F(x*y*z, 60000) for x, y, z in product((v-1, v+1), (i-5, i+5), (t-2, t+2))]
            self.assertEqual(result["alternatives"][0]["performance"]["energy"][::2],
                             [float(min(endpoints)), float(max(endpoints))])
            result = analyze(f"Nominal fit. Bore {v} mm. Pin {i} mm.",
                             tolerances={"pin": ["-1 mm", "+2 mm"], "bore": ["-2 mm", "+3 mm"]})
            gaps = [(x-y)/2 for x, y in product((v-2, v+3), (i-1, i+2))]
            self.assertEqual(result["alternatives"][0]["performance"]["clearance"][::2], [min(gaps), max(gaps)])
            self.assertEqual(result["status"], "feasible" if min(gaps) >= 0 else "proven_infeasible")

    def test_electrical_and_fit_catalogues(self):
        for case, key, expected in [("fit", "pin", 9.97), ("dc", "current", .6)]:
            question, options = CASES[case]
            result = analyze(question, **options)
            self.assertEqual(result["changes"][0]["parameter"], key)
            self.assertEqual(result["changes"][0]["proposed"], expected)
            self.assertEqual(result["study"]["evaluated"], 3)


class ForgeBoundaries(unittest.TestCase):
    def test_decision_and_proposal(self):
        responses = demo()
        json.dumps(responses, allow_nan=False)
        for case, response in responses.items():
            self.assertFalse(response["approved"] or response["may_mutate_project"])
            self.assertTrue(response["requires_forge_approval"])
            self.assertEqual(response["feasible"], case not in ("D", "F"))
            if response["feasible"]:
                self.assertEqual(response["status"], "proposal")
                record = response["detail"]["engineering_proposal"]
                self.assertEqual(record["schema"], "szm-engineering-proposal/1.0")
                self.assertEqual(record["component_id"], "example-"+case)
                self.assertEqual(record["base_revision"], 7)
                self.assertTrue(record["verification"])
                self.assertTrue(record["proposed"])
            else:
                self.assertNotIn("engineering_proposal", response["detail"])
        self.assertEqual(responses["D"]["status"], "ok")
        self.assertEqual(responses["D"]["engineering_status"], "proven_infeasible")
        self.assertEqual(responses["G"]["detail"]["engineering_proposal"]["proposed"][0]["proposed"], 15.1)

    def test_revision_replay_and_provenance(self):
        question, options = deepcopy(CASES["C"])
        options["provenance"] = {"hole": {"kind": "measured", "reference": "synthetic-1"}}
        client = ForgeIntelligenceClient()
        def ask(rev, base, evidence):
            return client.analyze_design(ProjectContext("test", rev), ComponentRef("plate"), question,
                                         base_revision=base, manufacturing=options, evidence=evidence)
        first = ask(2, 2, EvidenceRef("sheet", 2))
        saved = deepcopy(first)
        self.assertEqual(ask(3, 2, None)["status"], "denied")
        self.assertEqual(ask(3, 3, EvidenceRef("sheet", 2))["status"], "stale-evidence")
        self.assertNotEqual(first["detail"]["proposal_id"], ask(3, 3, None)["detail"]["proposal_id"])
        options["choices"]["hole"].clear()
        self.assertEqual(ask(3, 3, None)["status"], "missing-input")
        self.assertEqual(first, saved)
        hole = first["detail"]["engineering_proposal"]["original"]["hole"]
        self.assertEqual((hole["provenance"], hole["original"]), ("measured", ["9", "mm"]))

    def test_real_cli(self):
        text = CASES["A"][0]+" Available hole diameters 9.96 | 9.97 | 9.98 mm. Hole tolerance ±0.01 mm."
        result = subprocess.check_output([sys.executable, "-m", "szm_ai", "--json", text])
        self.assertEqual(json.loads(result)["analysis"]["changes"][0]["proposed"], 9.98)
