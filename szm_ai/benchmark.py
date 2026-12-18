"""Run the strict acceptance benchmark through the assembled system.

Scoring is delegated to ``training/score_acceptance.py`` so the assembled
system is judged by exactly the same gate as model adapters.  A local fallback
keeps this module usable if the training package cannot be imported.
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
from pathlib import Path
from typing import Callable, Optional

from .assembly import SzmAI

_FINAL_LINE_RE = re.compile(r"^[ \t]*FINAL:[ \t]*([^\r\n]*)", re.MULTILINE | re.IGNORECASE)


def _fallback_score_answer(answer: str, case: dict) -> bool:
    if not isinstance(answer, str):
        return False
    answer = answer.strip()
    finals = _FINAL_LINE_RE.findall(answer)
    if len(finals) != 1 or not answer.upper().startswith("FINAL:"):
        return False
    actual = finals[0].strip()
    expected = str(case["expected"]).strip()
    if expected == "INSUFFICIENT":
        if actual.upper() != "INSUFFICIENT":
            return False
        explanation = answer.partition("\n")[2]
        return bool(re.search(r"\b(force|load)\b", explanation, re.IGNORECASE))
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


def _load_scorer() -> tuple[Callable[[Path], dict], Callable[[str, dict], bool]]:
    try:
        from training.score_acceptance import load_benchmark, score_answer

        return load_benchmark, score_answer
    except Exception:
        pass

    module_path = Path(__file__).resolve().parent.parent / "training" / "score_acceptance.py"
    if module_path.exists():
        spec = importlib.util.spec_from_file_location("szm_training_score_acceptance", module_path)
        if spec is not None and spec.loader is not None:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module.load_benchmark, module.score_answer
    return _fallback_load_benchmark, _fallback_score_answer


def _fallback_load_benchmark(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def default_benchmark_path() -> Path:
    return Path(__file__).resolve().parent.parent / "training" / "acceptance_benchmark_v1.json"


def run_benchmark(
    system: Optional[SzmAI] = None,
    benchmark_path: Optional[Path] = None,
) -> dict:
    """Answer every case and return a per-case strict summary."""
    system = system or SzmAI()
    load_benchmark, score_answer = _load_scorer()
    benchmark = load_benchmark(Path(benchmark_path or default_benchmark_path()))
    cases = benchmark["cases"]

    answers: list[dict] = []
    by_case: dict[str, bool] = {}
    failed_guards: list[str] = []
    for case in cases:
        answer = system.answer_text(case["prompt"])
        passed = bool(score_answer(answer, case))
        by_case[case["id"]] = passed
        if case.get("guard") and not passed:
            failed_guards.append(case["id"])
        answers.append(
            {
                "id": case["id"],
                "prompt": case["prompt"],
                "expected": case["expected"],
                "answer": answer,
                "pass": passed,
            }
        )

    passed = sum(1 for value in by_case.values() if value)
    return {
        "benchmark_id": benchmark.get("benchmark_id", "unknown"),
        "count": len(cases),
        "pass": passed,
        "by_case": by_case,
        "failed_guards": failed_guards,
        "passed_guards": [
            case["id"] for case in cases if case.get("guard") and by_case[case["id"]]
        ],
        "answers": answers,
    }
