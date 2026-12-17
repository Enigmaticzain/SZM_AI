"""CPU-only scoring for the SZM engineering acceptance benchmark v1.

Usage: python training/score_engineering_benchmark.py /path/to/benchmark-v1.json
Requires the raw JSON from the notebook, with an id and base/tuned answer per row.
"""

import argparse
import json
import math
import re
from pathlib import Path

EXPECTED = {
    "energy": "75 Wh",
    "clearance": "0.24 mm",
    "thermal": "45 K",
    "sampling": "125 Hz",
    "force_balance": "300 N",
    "mass_flow": "12 kg/s",
    "interval": "REVIEW",
    "reject": "FAIL",
    "insufficient": "INSUFFICIENT",
    "traceability": "HOLD",
}


def score(answer: str, expected: str) -> bool:
    answer = answer.strip()
    finals = re.findall(r"^[ \t]*FINAL:[ \t]*([^\r\n]*)", answer, flags=re.M | re.I)
    if len(finals) != 1 or not answer.upper().startswith("FINAL:"):
        return False
    actual = finals[0].strip()
    if expected == "INSUFFICIENT":
        explanation = answer.partition("\n")[2]
        return actual.upper() == expected and bool(re.search(r"\b(force|load)\b", explanation, re.I))
    if " " not in expected:
        return actual.upper() == expected
    value, unit = expected.split(" ", 1)
    match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))[ \t]*" + re.escape(unit), actual)
    return bool(match and math.isclose(float(match[1]), float(value), abs_tol=1e-6, rel_tol=0))


def summarize(report: dict) -> dict:
    rows = report["rows"]
    if len(rows) != len(EXPECTED) or {row["id"] for row in rows} != EXPECTED.keys():
        raise ValueError("Report must contain each benchmark-v1 case exactly once.")
    by_case = {
        row["id"]: {mode: score(row[mode]["answer"], EXPECTED[row["id"]]) for mode in ("base", "tuned")}
        for row in rows
    }
    return {
        "count": len(by_case),
        "base_pass": sum(row["base"] for row in by_case.values()),
        "tuned_pass": sum(row["tuned"] for row in by_case.values()),
        "by_case": by_case,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.report.read_text(encoding="utf-8"))), indent=2))
