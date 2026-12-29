"""Author-visible forward oracle for A–G and both extension examples, through Forge."""
from decimal import Decimal as D, localcontext
from itertools import product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from forge_integration.manufacturing_demo import demo

PI = D("3.1415926535897932384626433832795028841971693993751058209749445923")


def remaining(l, w, t, holes):
    return l*w*t - sum((d/2)**2*t*PI for d in holes)


def enumerate_plate(case):
    l, w, t, d, cap, fraction = 100, 60, D(10), D(9), 10, D(".99")
    holes = list(map(D, ("9.95", "9.96", "9.97", "9.98", "10")))
    dt = [D(0)]
    tol = D(".01")
    depths = [t]
    if case == "B":
        tol = D(0)
    elif case == "E":
        depths = list(map(D, ("9.75", "9.90", "10")))
        dt = [D("-.01"), D(".02")]
    elif case == "G":
        l, w, t, d, cap, fraction = 145, 90, D(12), D(12), 17, D(".98")
        depths, holes, tol = [t], list(map(D, ("14.9", "15", "15.1", "16"))), D(".04")
    limit = remaining(l, w, t, [d]*4)*fraction
    for height, hole in product(depths, holes):
        corners = [(max(sizes), remaining(l, w, height+e, sizes)) for e in dt
                   for sizes in product(sorted({hole-tol, hole+tol}), repeat=4)]
        yield (float(height), float(hole)), all(diameter <= cap and v <= limit for diameter, v in corners), len(corners)


def check():
    decisions = []
    def verify(name, expected, returned, correct=True, corners=0):
        decisions.append(dict(name=name, expected=expected, returned=returned,
                              correct=expected == returned and correct, corners=corners))

    for case, response in demo().items():
        a = response["detail"]["core"]["analysis"]
        ok = response["feasible"] and response["status"] == "proposal"
        changes = {c["parameter"]: c["proposed"] for c in a["changes"]}
        if response["approved"] or response["may_mutate_project"]:
            raise AssertionError("Advisory authority violated")
        if case in ("B", "C", "E", "G"):
            table = {key: (valid, n) for key, valid, n in enumerate_plate(case)}
            rows = a["alternatives"]
            seen = set()
            for row in rows:
                params = row["parameters"]
                key = (params.get("depth", 12 if case == "G" else 10), params["hole"])
                expected, corners = table[key]
                verify(f"{case} {key}", expected, row["classification"] in
                       ("guaranteed_feasible", "nominally_feasible"), key not in seen, corners)
                seen.add(key)
            valid = [pair for pair, (passes, _) in table.items() if passes]
            chosen = (changes.get("depth", 12 if case == "G" else 10), changes.get("hole"))
            # E has a unique minimum L1 change. The other cases minimize the common diameter.
            optimum = min(valid, key=lambda p: abs(D(str(p[0]))-10)+abs(D(str(p[1]))-9))
            verify(case+" selection", True, ok, chosen == optimum and seen == table.keys())
        elif case == "A":
            d = D(str(changes.get("hole", 0)))
            bound = (60000-810*PI)*D(".99")
            verify("A", True, ok, remaining(100, 60, 10, [d]*4) <= bound <
                   remaining(100, 60, 10, [d-D("1e-13")]*4))
        elif case == "D":
            # At the largest possible nominal (9.98), all four may be 9.96.
            fails = remaining(100, 60, 10, [D("9.96")]*4) > (60000-810*PI)*D(".99")
            verify("D", False, response["feasible"], fails and a["status"] == "proven_infeasible"
                   and bool(a["infeasibility_proof"]) and not changes)
        elif case == "F":
            verify("F", False, response["feasible"], a["status"] == "unsupported_analysis"
                   and len(a["requirements"]["unknowns"]) >= 4 and not changes)
        elif case == "fit":
            verify("fit", True, ok, changes.get("pin") == 9.97 and
                   a["alternatives"][a["study"]["selected"]]["performance"]["clearance"] == [.005, .015, .025])
        elif case == "dc":
            verify("dc", True, ok, changes.get("current") == .6 and
                   a["alternatives"][a["study"]["selected"]]["performance"]["power"] == [6.49, 7.2, 7.93])
        else:
            raise AssertionError("Missing oracle for "+case)
    return dict(total=len(decisions), correct=sum(r["correct"] for r in decisions),
                positive=sum(r["expected"] for r in decisions),
                positive_correct=sum(r["correct"] and r["expected"] for r in decisions),
                false_feasible=sum(not r["expected"] and r["returned"] for r in decisions),
                false_refusals=sum(r["expected"] and not r["returned"] for r in decisions),
                forward_corners=sum(r["corners"] for r in decisions),
                failures=[r for r in decisions if not r["correct"]])


if __name__ == "__main__":
    with localcontext() as ctx:
        ctx.prec = 60
        result = check()
    print(json.dumps(result, indent=2))
    sys.exit(bool(result["failures"]) or result["total"] != 38)
