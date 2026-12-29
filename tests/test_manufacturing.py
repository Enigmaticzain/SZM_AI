"""Author-visible analytical controls. No independent acceptance material."""
from decimal import Decimal as D
from itertools import product
import json
import random
import unittest
from unittest.mock import patch

from evaluation.manufacturing_gate import A, PLATE, STOCK, run
from szm_ai import SzmAI

PI = D("3.1415926535897932384626433832795028841971693993751")
JOINT = (PLATE + "Density 2.7 g/cm^3. Reduce mass by 1%. Maximum diameter 10 mm. "
         "Adjust hole | thickness. Objectives min_change > min_mass.")


def plan(text, spec=None):
    result = SzmAI().structured_answer(text, metadata={"manufacturing": spec} if spec is not None else {})
    json.dumps(result, allow_nan=False)
    return result["analysis"]


def forward(diameters, thickness, length=100, width=60):
    # Independent volume balance, including mixed corners of four individual holes.
    return thickness*(length*width - sum(PI*(d/2)**2 for d in diameters))


class PlateManufacturing(unittest.TestCase):
    def test_frozen_public_controls(self):
        gate = run()
        self.assertEqual(gate["passed"], gate["total"], gate)
        self.assertEqual((gate["false_refusals"], gate["false_feasible"]), (0, 0))

    def test_all_hole_corners_and_status(self):
        for tol in ("0.01", "0.02"):
            a = plan(A + STOCK + f" Hole tolerance ±{tol} mm.")
            rows = a["alternatives"]
            self.assertEqual(len(rows), 5)
            self.assertEqual(a["study"]["best_nominal"], 2)
            self.assertEqual(a["study"]["best_guaranteed"], 3 if tol == "0.01" else None)
            for row in rows:
                d = D(str(row["parameters"]["hole"]))
                corners = product([d-D(tol), d+D(tol)], repeat=4)
                limit = (60000-810*PI)*D(".99")
                passes = [max(c) <= 10 and forward(c, 10) <= limit for c in corners]
                self.assertEqual(not row["failures"], all(passes))
                self.assertEqual(not row["nominal_failures"], forward([d]*4, 10) <= limit)
            self.assertEqual(rows[2]["classification"], "conditionally_feasible")
            self.assertTrue(any("hole <=" in f for f in rows[-1]["failures"]))
            if tol == "0.02":
                self.assertFalse(a["changes"])
                self.assertEqual(a["status"], "proven_infeasible")

    def test_continuous_incompatibility_and_unapplied_relaxation(self):
        a = plan(A+" Hole tolerance ±0.02 mm.")
        window = a["study"]["continuous"]
        self.assertGreater(window["nominal_lower"], window["nominal_upper"])
        self.assertAlmostEqual(window["minimum_cap_increase_mm"], .00436617005956, places=13)
        self.assertAlmostEqual(window["maximum_symmetric_half_width_mm"], .01781691497022, places=13)
        self.assertEqual(a["requirements"]["inputs"]["cap"]["value"], 10)
        self.assertFalse(window["relaxation_applied"])
        self.assertFalse(a["changes"])
        b = plan(A+" Hole tolerance -0.02/+0.01 mm.")
        d = D(str(b["changes"][0]["proposed"]))
        self.assertLessEqual(forward([d-D(".02")]*4, 10), (60000-810*PI)*D(".99"))
        self.assertLessEqual(d+D(".01"), 10)
        self.assertGreater(forward([d-D(".02000000000001")]*4, 10), (60000-810*PI)*D(".99"))

    def test_joint_exhaustive_and_pareto(self):
        holes = ["9.1", "9.5", "9.97", "9.98", "10"]
        depths = ["9.75", "9.9", "10"]
        a = plan(JOINT, {"choices": {"depth": [x+" mm" for x in depths], "hole": [x+" mm" for x in holes]},
                         "tolerances": {"depth": ["-0.01 mm", "+0.02 mm"], "hole": "±0.01 mm"}})
        expected = {}
        for t, d in product(map(D, depths), map(D, holes)):
            worst = max(forward(h, height) for h in product([d-D(".01"), d+D(".01")], repeat=4)
                        for height in [t-D(".01"), t+D(".02")])
            if d+D(".01") <= 10 and worst <= (60000-810*PI)*D(".99"):
                expected[(float(t), float(d))] = (abs(t-10)+abs(d-9), worst*D(".0000027"))
        rows = a["alternatives"]
        pair = lambda row: (row["parameters"]["depth"], row["parameters"]["hole"])
        self.assertEqual(len(rows), 15)
        self.assertEqual(set(expected), {pair(r) for r in rows if not r["failures"]})
        self.assertGreater(len(expected), 1)
        self.assertEqual(pair(rows[a["study"]["selected"]]), min(expected, key=expected.get))
        for r in rows:
            if pair(r) not in expected:
                continue
            delta, mass = expected[pair(r)]
            self.assertAlmostEqual(float(mass), r["objectives"]["min_mass"])
            dominated = any(x <= delta and y <= mass and (x, y) != (delta, mass)
                            for x, y in expected.values())
            self.assertEqual(r["dominated"], dominated)
        self.assertGreater(len(a["study"]["nondominated"]), 1)

    def test_material_price_and_pitch(self):
        text = (PLATE+"Density 2700 kg/m^3. Reduce mass by 1%. Adjust material | pitch_x | process. "
                "Minimum pitch_x 70 mm. Maximum pitch_x 95 mm.")
        spec = {"choices": {"material": [{"name": "X", "density": "2500 kg/m^3", "cost_per_kg": 5},
                                         {"name": "Y", "density": "2 g/cm^3", "cost_per_kg": 10}],
                            "process": [{"name": "finish", "cost": 2}, {"name": "rough", "cost": 1}],
                            "pitch_x": ["80 mm", "92 mm"]}, "tolerances": {"pitch_x": "±0.1 mm"}}
        for order, expected in [("min_cost > min_mass", "X"), ("min_mass > min_cost", "Y")]:
            a = plan(text+" Objectives "+order+".", spec)
            self.assertEqual(a["status"], "feasible")
            selected = a["alternatives"][a["study"]["selected"]]
            self.assertEqual(selected["parameters"], dict(material=expected, pitch_x=80, process="rough"))
            self.assertEqual(sum(bool(r["failures"]) for r in a["alternatives"]), 4)
        self.assertEqual(plan("Keep material fixed. "+text, spec)["status"], "conflicting_requirements")

    def test_generalization_at_three_scales(self):
        rng = random.Random(9213)
        decisions = set()
        for _ in range(35):
            x, y, d0 = rng.randint(40, 110), rng.randint(25, 60), rng.randint(3, 9)
            actual = [d0+n for n in range(1, 9)]
            target = rng.randint(1, 6)
            baseline = forward([D(d0)]*4, 1, 2*x, 2*y)
            feasible = [d for d in actual if d+D(".05") <= actual[-1] and
                        forward([d-D(".04")]*4, 1, 2*x, 2*y) <= baseline*(100-target)/100]
            for scale in map(D, [".001", "1", "1000"]):
                task = (f"Plate {2*x*scale} x {2*y*scale} x {scale} cm. Four {d0*scale} cm holes. "
                        f"Pattern {x*scale} x {y*scale} cm. Reduce mass by {target}%. "
                        f"Only enlarge holes to at most {actual[-1]*scale} cm.")
                a = plan(task, {"choices": {"hole": [str(scale*d)+" cm" for d in reversed(actual)]},
                                "tolerances": {"hole": [str(scale*D("-.04"))+" cm", str(scale*D(".05"))+" cm"]}})
                decisions.add(a["status"])
                self.assertEqual(a["status"], "feasible" if feasible else "proven_infeasible")
                if feasible:
                    self.assertEqual(D(str(a["changes"][0]["proposed"])), min(feasible)*scale*10)
        self.assertEqual(decisions, {"feasible", "proven_infeasible"})

    def test_domain_errors_and_unauthorized_choices(self):
        for spec, status in [
            ({"choices": {"depth": ["10 mm"]}}, "conflicting_requirements"),
            ({"choices": {"hole": []}}, "insufficient_information"),
            ({"choices": {"hole": ["10 kg"]}}, "unsupported_analysis"),
            ({"choices": {"hole": ["10 mm"]}, "tolerances": {"hole": ["0.1 mm", "0.2 mm"]}}, "conflicting_requirements"),
            ({"tolerances": {"hole": "±1 A"}}, "unsupported_analysis"),
            ({"distribution": "normal"}, "unsupported_analysis"),
            ({"choices": {"hole": ["10 mm"]*4097}}, "search_inconclusive"),
            ({"objectives": ["min_cost"]}, "unsupported_analysis"),
        ]:
            a = plan(A, spec)
            self.assertEqual(a["status"], status)
            self.assertFalse(a["changes"])
        self.assertEqual(plan(JOINT, {"choices": {"hole": ["10 mm"]}})["status"], "insufficient_information")

    def test_solver_mutation(self):
        with patch("szm_ai.design.study.ranks", return_value=(4, {4})):
            result = plan(A+STOCK)
            self.assertEqual(result["status"], "search_inconclusive")
            self.assertFalse(result["changes"])

    def test_comma_inventory_and_clearance(self):
        a = plan(A+" Available hole diameters 9.95, 9.97, 9.98, 10 mm. Minimum radial clearance 0.99 mm.")
        self.assertEqual(a["changes"][0]["proposed"], 9.98)
        self.assertEqual(a["study"]["classification"], "nominally_feasible")
        self.assertIsNone(a["study"]["best_guaranteed"])

    def test_labelled_drawing_and_finished_stock(self):
        text = """Reference plate
Length: 100 mm
Width: 60 mm
Thickness: 10 mm
Four existing through-holes: 9 mm diameter
Rectangular hole pattern: 80 mm × 40 mm
Nominal bolt envelope: 8 mm
Uniform unchanged plate material
Reduce plate mass by at least 1 percent.
Only increase the common hole diameter.
Maximum actual permitted diameter: 10 mm.
Available nominal finished hole diameters: 9.95 mm, 9.96 mm, 9.97 mm, 9.98 mm, 10.00 mm.
Apply independent ±0.01 mm finished-diameter tolerances to the four modified holes."""
        a = plan(text)
        self.assertEqual(a["status"], "feasible", a)
        self.assertEqual(a["changes"][0]["proposed"], 9.98)

    def test_objective_and_constraint_sensitivity(self):
        for objective, winner in [("max_clearance", 9.99), ("min_volume", 9.99), ("min_hole", 9.97)]:
            a = plan(A, {"choices": {"hole": ["9.97 mm", "9.99 mm"]}, "objectives": [objective]})
            self.assertEqual(a["changes"][0]["proposed"], winner)
        result = plan("Nominal fit. Bore 10 mm. Pin 9.9 mm. Maximum radial clearance 0.1 mm. Adjust shaft.",
                      {"choices": {"pin": ["9.82 mm", "9.99 mm", "9.98 mm"]}, "objectives": ["max_margin"]})
        self.assertEqual(result["changes"][0]["proposed"], 9.82)
