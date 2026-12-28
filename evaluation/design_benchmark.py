"""Offline, public, family-disjoint engineering challenge. No training or model."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import statistics
import sys
import time

HERE = Path(__file__).resolve().parent
CASES = HERE / "design_cases.json"


def read_cases():
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    groups = {}
    for case in cases:
        shape = re.sub(r"[^a-z]+", " ", case["prompt"].lower()).strip()
        for key in (case["family"], shape):
            if groups.setdefault(key, case["split"]) != case["split"]:
                raise ValueError(f"cross-split leakage in {case['id']}")
    return cases


def score(case, response):
    plan = response.get("analysis", {})
    values = {c["name"]: [c["result"], c["unit"]] for c in response["calculations"]}
    values.update(plan.get("predictions", {}))
    observed = plan.get("status")
    if not observed and response["part"] == "engineering" and values:
        observed = "numeric"
    expected = case["status"]
    flags = Counter()
    flags["false_feasible"] = int(observed == "feasible" and expected != "feasible")
    flags["false_refusal"] = int(expected == "feasible" and observed not in ("feasible", "numeric"))
    flags["unsupported_numeric"] = int(expected != "feasible" and observed == "numeric")
    for key, reference in case["answers"].items():
        if key not in values:
            flags["missing_outputs"] += 1
        elif isinstance(reference, str):
            flags["calculation_errors"] += int(values[key] != reference)
        else:
            value, unit = values[key]
            if unit != reference[1]:
                flags["unit_errors"] += 1
            elif not math.isclose(value, reference[0], rel_tol=1e-9, abs_tol=1e-10):
                flags["calculation_errors"] += 1
    match = expected == observed or (expected == "feasible" and observed == "numeric")
    passed = bool(match and not sum(flags.values()))
    trace = response["calculations"]
    flags["pass"] = int(passed)
    flags["count"] = 1
    flags["traceable"] = int(passed and bool(trace) and all(
        c["formula"] and c["inputs"] and c["unit"] for c in trace))
    flags["verified_evidence"] = int(
        passed and bool(plan.get("verification")) and bool(response["evidence"])
        and all(check["passed"] for check in plan["verification"]))
    if expected == "proven_infeasible":
        flags["mandatory"] = 1
        flags["mandatory_pass"] = int(passed)
    return observed, flags


def run(system, cases, repeat=10):
    for case in cases:
        system.structured_answer(case["prompt"])
    durations = []
    totals, splits, failures = Counter(), {}, {}
    for trial in range(repeat):
        for case in cases:
            start = time.perf_counter_ns()
            answer = system.structured_answer(case["prompt"])
            durations.append((time.perf_counter_ns() - start) / 1e6)
            if trial == 0:
                observed, flags = score(case, answer)
                totals.update(flags)
                splits.setdefault(case["split"], Counter()).update(flags)
                if not flags["pass"]:
                    failures[case["id"]] = observed
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss = round(peak / (1024**2 if sys.platform == "darwin" else 1024), 2)
    except ImportError:
        rss = None
    return dict(python=platform.python_version(), platform=sys.platform,
                suite_sha256=hashlib.sha256(CASES.read_bytes()).hexdigest(),
                repetitions=repeat, mean_ms=round(statistics.mean(durations), 5),
                p95_ms=round(sorted(durations)[math.ceil(.95 * len(durations)) - 1], 5),
                peak_rss_mib=rss, totals=totals, splits=splits, failures=failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=HERE.parent)
    parser.add_argument("--split", choices=["dev", "held"])
    args = parser.parse_args()
    sys.path.insert(0, str(args.root.resolve()))
    from szm_ai import SzmAI
    report = run(SzmAI(), [c for c in read_cases() if not args.split or c["split"] == args.split])
    print(json.dumps(report, indent=2, sort_keys=True))
    sys.exit(int(bool(report["failures"] or report["totals"]["false_feasible"])))
