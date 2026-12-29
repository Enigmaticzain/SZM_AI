"""Public development controls. Run below on the unchanged candidate and again after edits."""
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from forge_integration import ForgeIntelligenceClient
from forge_integration.contract import ComponentRef, DesignProposal, EvidenceRef, ProjectContext
from szm_ai import SzmAI

PLATE = "Plate 100 x 60 x 10 mm. Four 9 mm holes. Pattern 80 x 40 mm. Bolts 8 mm. "
A = PLATE + "Reduce mass by 1%. Only enlarge holes to at most 10 mm."
STOCK = " Available hole diameters 9.95 | 9.96 | 9.97 | 9.98 | 10 mm."
# Public fixed references. The continuous control uses forward substitution/bisection.
def reference():
    lo, hi = 9., 10.
    for _ in range(60):
        mid = (lo+hi)/2
        if 60000 - 40*math.pi*(mid/2)**2 <= .99*(60000-810*math.pi):
            hi = mid
        else:
            lo = mid
    return hi


def run():
    system = SzmAI()
    ledger = []
    def record(name, expected, observed, valid=False):
        passed = (isinstance(observed, (int, float)) and math.isclose(expected, observed, rel_tol=1e-12)
                  if isinstance(expected, float) else expected == observed)
        ledger.append(dict(case=name, expected=expected, observed=observed, passed=passed, valid=valid))

    for name, question, expected in [
        ("A", A, reference()), ("B", A+STOCK, 9.97),
        ("C", A+STOCK+" Hole tolerance ±0.01 mm.", 9.98),
        ("D", A+" Hole tolerance ±0.02 mm.", "proven_infeasible"),
        ("C-low", A+" Available hole diameters 9.97 mm. Hole tolerance ±0.01 mm.", "proven_infeasible"),
        ("C-high", A+" Available hole diameters 10 mm. Hole tolerance ±0.01 mm.", "proven_infeasible"),
        ("fixed-condition", A+" Minimum thickness 9 mm.", reference()),
        ("exact-instruction", A.replace("at most ", ""), 10.0),
        ("excess-precision", "Nominal fit. Bore 1 mm. Pin 1.0000000000000000000000000000001 mm.",
         "unsupported_analysis"),
        ("clearance-roles", "Bore 9 mm ±0.1 mm and pin 10 mm ±0.1 mm. Worst case clearance?",
         "proven_infeasible"),
    ]:
        reply = system.structured_answer(question)
        plan = reply.get("analysis", {})
        observed = plan.get("status", reply["final"])
        if isinstance(expected, float) and observed == "feasible":
            observed = next((v["proposed"] for v in plan["changes"] if v["parameter"] == "hole"), None)
        record(name, expected, observed, isinstance(expected, float))

    fault = system.structured_answer("DC power and energy. Voltage 1 MV. Current 1 A. Duration 1 h.")
    record("prefix-case", 1e6, fault["analysis"]["predictions"]["power"][0], True)
    unsupported = system.structured_answer(A+" Guarantee stiffness, fatigue life and strength.")
    record("F", "unsupported with missing inputs",
           "unsupported with missing inputs" if unsupported["analysis"]["status"] == "unsupported_analysis"
           and unsupported["missing_inputs"] else unsupported["analysis"]["status"])
    project = ProjectContext("example", 1, "2026-01-01")
    client = ForgeIntelligenceClient()
    for key, evidence in [("future-date", EvidenceRef("ref", 1, issued_date="2026-01-02")),
                          ("bool-revision", EvidenceRef("ref", True)), ("empty-id", EvidenceRef("", 1))]:
        record(key, "stale-evidence", client.analyze_design(
            project, ComponentRef("mount"), A, evidence=evidence, base_revision=1)["status"])
    record("missing-base", "denied", client.design_change_proposal(
        project, DesignProposal("mount", "change", "study"))["status"])
    return dict(total=len(ledger), passed=sum(x["passed"] for x in ledger),
                valid=sum(x["valid"] for x in ledger),
                valid_correct=sum(x["passed"] and x["valid"] for x in ledger),
                false_refusals=sum(x["valid"] and x["observed"] in
                                   ("unsupported_analysis", "insufficient_information", "conflicting_requirements",
                                    "proven_infeasible", "search_inconclusive", None) for x in ledger),
                false_feasible=sum(not x["valid"] and x["observed"] == "feasible" for x in ledger),
                ledger=ledger)


if __name__ == "__main__":
    results = run()
    print(json.dumps(results, indent=2, allow_nan=False))
    sys.exit(results["passed"] != results["total"])
