"""Apply the strict acceptance gate and record promotion without deleting adapters."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from registry import get_adapter, load_registry, registry_path, save_registry, update_status
from score_acceptance import evaluate_gate, load_benchmark, load_report


def _same_path(a: str, b: str) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return str(a) == str(b)


def promote_or_reject(
    work_dir: Path,
    version: int,
    baseline_report_path: Path,
    candidate_report_path: Path,
    *,
    benchmark_path: Path,
    min_gain: int = 1,
) -> dict:
    work_dir = Path(work_dir)
    reg_path = registry_path(work_dir)
    registry = load_registry(reg_path)
    entry = get_adapter(registry, version)
    if entry is None:
        raise KeyError(f"Adapter version {version} not found in {reg_path}")
    if entry.get("status") != "candidate":
        raise ValueError(
            f"Adapter v{version} status is {entry.get('status')!r}; only 'candidate' can be gated"
        )
    adapter_dir = str(entry["adapter_dir"])
    baseline_report = load_report(baseline_report_path)
    candidate_report = load_report(candidate_report_path)
    if not _same_path(str(candidate_report.get("adapter", "")), adapter_dir):
        raise ValueError(
            f"Candidate report adapter {candidate_report.get('adapter')!r} does not match "
            f"registry adapter_dir {adapter_dir!r}"
        )
    benchmark = load_benchmark(benchmark_path)
    gate = evaluate_gate(baseline_report, candidate_report, benchmark, min_gain=min_gain)
    gate["adapter_version"] = version
    gate["decided_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    status = "promoted" if gate["promoted"] else "rejected"
    update_status(registry, version, status, gate=gate)
    save_registry(reg_path, registry)

    # Keep gate evidence inside the versioned adapter dir; never overwrite old evidence.
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    gate_path = Path(adapter_dir) / f"gate_result_{stamp}.json"
    gate_path.write_text(json.dumps(gate, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    result = {
        "adapter_version": version,
        "status": status,
        "promoted": gate["promoted"],
        "gate_path": str(gate_path),
        "gate": gate,
    }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=Path("/content/szm_ai_training"))
    parser.add_argument("--version", type=int, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=Path(__file__).resolve().parent / "acceptance_benchmark_v1.json",
    )
    parser.add_argument("--min-gain", type=int, default=1)
    args = parser.parse_args()
    result = promote_or_reject(
        args.work_dir,
        args.version,
        args.baseline,
        args.candidate,
        benchmark_path=args.benchmark,
        min_gain=args.min_gain,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
