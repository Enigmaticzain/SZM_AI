"""CPU-only strict scorer and promotion gate for SZM acceptance benchmarks.

Answer format (shared by training and inference):
    FINAL: 75 Wh
    Energy = power x time = 180 W x (25/60 h) = 75 Wh.

The scorer requires a single leading FINAL: line, exact expected unit, numeric
match within 1e-6, or exact disposition. The missing-input guard additionally
requires the explanation to mention the missing force/load.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Optional

FINAL_LINE_RE = re.compile(r"^[ \t]*FINAL:[ \t]*([^\r\n]*)", re.MULTILINE | re.IGNORECASE)


def load_benchmark(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Benchmark must contain a non-empty 'cases' list")
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Benchmark case ids must be unique")
    for case in cases:
        if not case.get("prompt") or not case.get("expected"):
            raise ValueError(f"Benchmark case {case.get('id')!r} missing prompt/expected")
    return data


def score_answer(answer: str, case: dict) -> bool:
    """Strictly score one answer for one benchmark case."""
    if not isinstance(answer, str):
        return False
    answer = answer.strip()
    finals = FINAL_LINE_RE.findall(answer)
    if len(finals) != 1 or not answer.upper().startswith("FINAL:"):
        return False
    actual = finals[0].strip()
    expected = str(case["expected"]).strip()

    if expected == "INSUFFICIENT":
        if actual.upper() != "INSUFFICIENT":
            return False
        explanation = answer.partition("\n")[2]
        terms = case.get("missing_terms") or ["force", "load"]
        pattern = r"\b(?:" + "|".join(re.escape(str(term)) for term in terms) + r")\b"
        return bool(re.search(pattern, explanation, re.IGNORECASE))

    if " " not in expected:
        return actual.upper() == expected.upper()

    value, unit = expected.split(" ", 1)
    pattern = r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))[ \t]*" + re.escape(unit)
    match = re.fullmatch(pattern, actual)
    if not match:
        return False
    try:
        return math.isclose(float(match.group(1)), float(value), abs_tol=1e-6, rel_tol=0.0)
    except ValueError:
        return False


def summarize_report(report: dict, benchmark: dict) -> dict:
    """Validate an adapter report against the benchmark and score every case."""
    cases = benchmark["cases"]
    benchmark_ids = [case["id"] for case in cases]
    answers = report.get("answers")
    if not isinstance(answers, list):
        raise ValueError("Report must contain an 'answers' list")
    answer_ids = [row.get("id") for row in answers]
    if len(answer_ids) != len(set(answer_ids)):
        raise ValueError("Report contains duplicate case ids")
    if sorted(answer_ids) != sorted(benchmark_ids):
        missing = sorted(set(benchmark_ids) - set(answer_ids))
        extra = sorted(set(answer_ids) - set(benchmark_ids))
        raise ValueError(f"Report case ids do not match benchmark (missing={missing}, extra={extra})")
    by_id = {row["id"]: row.get("answer", "") for row in answers}
    by_case: dict[str, bool] = {}
    failed_guards: list[str] = []
    for case in cases:
        passed = score_answer(by_id[case["id"]], case)
        by_case[case["id"]] = passed
        if case.get("guard") and not passed:
            failed_guards.append(case["id"])
    passed_count = sum(1 for value in by_case.values() if value)
    return {
        "count": len(cases),
        "pass": passed_count,
        "by_case": by_case,
        "passed_guards": [case["id"] for case in cases if case.get("guard") and by_case[case["id"]]],
        "failed_guards": failed_guards,
    }


def evaluate_gate(
    baseline_report: dict,
    candidate_report: dict,
    benchmark: dict,
    *,
    min_gain: int = 1,
) -> dict:
    """Decide promotion from strict held-out scores and guard regressions.

    Promotion requires:
      1. Candidate strict score exceeds baseline by at least `min_gain`.
      2. No guard case that baseline passed regresses on the candidate.
      3. Baseline report has no adapter attached and candidate does, so the
         comparison is genuinely base vs candidate.
    """
    baseline_score = summarize_report(baseline_report, benchmark)
    candidate_score = summarize_report(candidate_report, benchmark)
    if baseline_report.get("adapter") not in (None, ""):
        raise ValueError("Baseline report must be unadapted (adapter=None)")
    if not candidate_report.get("adapter"):
        raise ValueError("Candidate report must name its adapter path")

    guard_regressions = [
        case_id
        for case_id in candidate_score["failed_guards"]
        if baseline_score["by_case"].get(case_id, False)
    ]
    gain = candidate_score["pass"] - baseline_score["pass"]
    reasons: list[str] = []
    if gain < min_gain:
        reasons.append(f"strict gain {gain} < required minimum {min_gain}")
    if guard_regressions:
        reasons.append(f"guard regressions: {guard_regressions}")
    promoted = not reasons
    return {
        "promoted": promoted,
        "reasons": reasons,
        "min_gain": min_gain,
        "baseline": baseline_score,
        "candidate": candidate_score,
        "gain": gain,
        "guard_regressions": guard_regressions,
        "benchmark_id": benchmark.get("benchmark_id", "unknown"),
    }


def load_report(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=Path(__file__).resolve().parent / "acceptance_benchmark_v1.json",
    )
    args = parser.parse_args()
    summary = summarize_report(load_report(args.report), load_benchmark(args.benchmark))
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
