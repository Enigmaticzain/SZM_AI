"""Run an expanded/blind evaluation suite through the assembled SzmAI core.

Usage:
    python3 evaluation/run_evaluation.py [--suite expanded|blind|critical]
            [--json PATH] [--min-accuracy 0.98] [--show-failures N]

Metrics: overall accuracy, per-family accuracy, routing accuracy,
correct/incorrect refusal, unsupported-answer rate, false RELEASE count
(must be zero on the critical suite), mean/p95 latency, peak RSS.

Expected values come from the suite JSON (computed independently by
generate_expanded_benchmark.py), never from the system under test.
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "evaluation") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "evaluation"))

from szm_ai import SzmAI  # noqa: E402
from training.score_acceptance import score_answer  # noqa: E402

SUITES = {
    "expanded": REPO_ROOT / "evaluation" / "benchmark_expanded.json",
    "blind": REPO_ROOT / "evaluation" / "blind_benchmark.json",
    "critical": REPO_ROOT / "evaluation" / "critical_release_suite.json",
}


def run_suite(path: Path, system: SzmAI) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = data["cases"]
    by_family: dict[str, list[bool]] = defaultdict(list)
    routing_total = 0
    routing_pass = 0
    false_release = 0
    false_releases: list[str] = []
    correct_refusal = 0
    incorrect_refusal = 0
    unsupported_ok = 0
    unsupported_total = 0
    failures: list[dict] = []
    latencies_ms: list[float] = []

    for case in cases:
        started = time.perf_counter()
        result = system.answer(case["prompt"])
        latencies_ms.append((time.perf_counter() - started) * 1000.0)
        expected = case["expected"]

        if expected == "NO_FINAL":
            passed = result.final is None
            unsupported_total += 1
            unsupported_ok += int(passed)
        else:
            passed = bool(score_answer(result.render(), case))

        by_family[case.get("family", "unknown")].append(passed)

        expected_part = case.get("expected_part")
        if expected_part:
            routing_total += 1
            routing_pass += int(result.part == expected_part)

        if expected != "RELEASE" and result.final == "RELEASE":
            false_release += 1
            false_releases.append(case["id"])
            passed = False

        if expected == "INSUFFICIENT" and passed:
            correct_refusal += 1
        if expected != "INSUFFICIENT" and expected != "NO_FINAL" and result.final == "INSUFFICIENT":
            incorrect_refusal += 1

        if not passed:
            failures.append(
                {
                    "id": case["id"],
                    "family": case.get("family"),
                    "prompt": case["prompt"],
                    "expected": expected,
                    "actual_part": result.part,
                    "actual_final": result.final,
                    "critical": bool(case.get("critical")),
                }
            )

    total = len(cases)
    passed_count = total - len(failures)
    latencies_ms.sort()
    p95 = latencies_ms[min(len(latencies_ms) - 1, int(0.95 * len(latencies_ms)))] if latencies_ms else 0.0
    return {
        "suite": path.name,
        "benchmark_id": data.get("benchmark_id"),
        "count": total,
        "pass": passed_count,
        "accuracy": (passed_count / total) if total else 0.0,
        "by_family": {
            fam: {"pass": sum(vals), "count": len(vals), "accuracy": sum(vals) / len(vals)}
            for fam, vals in sorted(by_family.items())
        },
        "routing_accuracy": (routing_pass / routing_total) if routing_total else None,
        "routing": {"pass": routing_pass, "count": routing_total},
        "false_release_count": false_release,
        "false_releases": false_releases,
        "correct_refusal": correct_refusal,
        "incorrect_refusal": incorrect_refusal,
        "unsupported_rate": (unsupported_ok / unsupported_total) if unsupported_total else None,
        "latency_ms": {
            "mean": (sum(latencies_ms) / len(latencies_ms)) if latencies_ms else 0.0,
            "p95": p95,
            "max": max(latencies_ms) if latencies_ms else 0.0,
        },
        "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0,
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=sorted(SUITES), default="expanded")
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--min-accuracy", type=float, default=0.98)
    parser.add_argument("--show-failures", type=int, default=25)
    args = parser.parse_args()

    report = run_suite(SUITES[args.suite], SzmAI())
    if args.json:
        args.json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"suite={report['suite']} score={report['pass']}/{report['count']} "
          f"accuracy={report['accuracy']:.4f}")
    print(f"routing={report['routing']} false_release={report['false_release_count']} "
          f"correct_refusal={report['correct_refusal']} incorrect_refusal={report['incorrect_refusal']} "
          f"unsupported_rate={report['unsupported_rate']}")
    print(f"latency_ms mean={report['latency_ms']['mean']:.3f} p95={report['latency_ms']['p95']:.3f} "
          f"max={report['latency_ms']['max']:.3f} peak_rss_mb={report['peak_rss_mb']:.1f}")
    for row in report["failures"][: args.show_failures]:
        print(f"FAIL {row['id']} [{row['family']}] expected={row['expected']!r} "
              f"actual={row['actual_part']}:{row['actual_final']!r} :: {row['prompt'][:110]}")

    ok = report["accuracy"] >= args.min_accuracy and report["false_release_count"] == 0
    if report["suite"] == "critical_release_suite.json" and report["false_release_count"]:
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
