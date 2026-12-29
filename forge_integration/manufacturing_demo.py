"""Synthetic challenges through Forge's 1.0 reference interface. Run with --json for evidence."""
import argparse
import json

from .client import ForgeIntelligenceClient
from .contract import ComponentRef, EvidenceRef, ProjectContext

BASE = ("Plate 100 x 60 x 10 mm. Four 9 mm through-holes. "
        "Centered pattern 80 x 40 mm. Bolts 8 mm. ")
GOAL = "Reduce mass by at least 1%. Only enlarge holes to at most 10 mm."
STOCK = {"hole": ["9.95 mm", "9.96 mm", "9.97 mm", "9.98 mm", "10 mm"]}
CASES = {
    "A": (BASE+GOAL, None),
    "B": (BASE+GOAL, {"choices": STOCK}),
    "C": (BASE+GOAL, {"choices": STOCK, "tolerances": {"hole": "±0.01 mm"}}),
    "D": (BASE+GOAL, {"tolerances": {"hole": "±0.02 mm"}}),
    "E": (BASE+"Density 2700 kg/m^3. Reduce mass by 1%. Maximum diameter 10 mm. Adjust hole | thickness.",
          {"choices": {**STOCK, "depth": ["9.75 mm", "9.9 mm", "10 mm"]},
           "tolerances": {"hole": "±0.01 mm", "depth": ["-0.01 mm", "+0.02 mm"]},
           "objectives": ["min_change", "min_mass"]}),
    "F": (BASE+GOAL+" Guarantee stiffness, strength and fatigue life.", {"choices": STOCK}),
    "G": ("Steel plate 14.5 x 9 x 1.2 cm. Pattern 105 x 55 mm. Four 12 mm holes. "
          "Density 7.8 g/cm^3. Reduce mass by 2%. Only enlarge holes to at most 17 mm.",
          {"choices": {"hole": ["1.49 cm", "1.50 cm", "1.51 cm", "1.6 cm"]},
           "tolerances": {"hole": "±0.04 mm"}}),
    "fit": ("Nominal fit. Bore 1 cm. Shaft 9.98 mm. Adjust shaft. Maximum radial clearance 0.03 mm.",
            {"choices": {"pin": ["9.95 mm", "9.97 mm", "9.99 mm"]},
             "tolerances": {"bore": "±0.01 mm", "pin": "±0.01 mm"}}),
    "dc": ("DC power and energy. Current 500 mA. Voltage 12 V. Duration 30 min. "
           "Maximum power 8 W. Adjust current.",
           {"choices": {"current": ["500 mA", "600 mA", "700 mA"]}, "objectives": ["max_energy"],
            "tolerances": {"voltage": "±1 V", "current": "±10 mA"}}),
}


def demo():
    client = ForgeIntelligenceClient()
    return {name: client.analyze_design(ProjectContext("synthetic", 7), ComponentRef("example-"+name),
                                       text, base_revision=7, manufacturing=spec,
                                       evidence=EvidenceRef("synthetic-inputs", 7))
            for name, (text, spec) in CASES.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    if parser.parse_args().json:
        print(json.dumps(demo(), indent=2, allow_nan=False, ensure_ascii=False))
    else:
        for name, response in demo().items():
            core = response["detail"]["core"]
            print(name, response["status"], core["final"], core["explanation"])
            if core["missing_inputs"]:
                print("Required inputs", ", ".join(core["missing_inputs"]))
