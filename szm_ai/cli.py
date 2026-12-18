"""Command line entry point for the assembled SZM AI core."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Optional

from .assembly import SzmAI, default_parts
from .benchmark import default_benchmark_path, run_benchmark


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="szm_ai",
        description="Part-first engineering assistant core.",
    )
    parser.add_argument("question", nargs="?", help="engineering question to answer")
    parser.add_argument("--context", default="", help="extra context for the question")
    parser.add_argument(
        "--benchmark",
        nargs="?",
        const=str(default_benchmark_path()),
        default=None,
        help="run the strict acceptance benchmark (optional path)",
    )
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument(
        "--parts",
        action="store_true",
        help="list the assembled parts and exit",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    system = SzmAI(default_parts())

    if args.parts:
        print(json.dumps(system.part_names(), indent=2))
        return 0

    if args.benchmark:
        report = run_benchmark(system, Path(args.benchmark))
        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            for row in report["answers"]:
                mark = "PASS" if row["pass"] else "FAIL"
                print(f"[{mark}] {row['id']}: expected {row['expected']}")
                if not row["pass"]:
                    print(row["answer"])
                    print("-" * 40)
            print(f"score: {report['pass']}/{report['count']}")
        return 0 if report["pass"] == report["count"] else 1

    if not args.question:
        build_parser().print_help()
        return 2

    result = system.answer(args.question, context=args.context)
    if args.json:
        print(
            json.dumps(
                {
                    "part": result.part,
                    "final": result.final,
                    "explanation": result.explanation,
                    "warnings": list(result.warnings),
                    "confidence": result.confidence,
                    "calculations": [
                        {
                            "name": calc.name,
                            "formula": calc.formula,
                            "result": calc.result,
                            "unit": calc.unit,
                            "inputs": dict(calc.inputs),
                        }
                        for calc in result.calculations
                    ],
                    "evidence": [
                        {"source": item.source, "text": item.text, "score": item.score}
                        for item in result.evidence
                    ],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        print(result.render())
    return 0
