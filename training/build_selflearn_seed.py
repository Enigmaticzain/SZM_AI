"""Build a deterministic curated Q/A seed inbox for self-learning smoke tests.

Sources:
- 34 knowledge-base Q/A rows derived from recovered SZM engineering skills
  (same source as build_dataset.py).
- Synthetic engineering drills with varied numbers (never the held-out
  acceptance benchmark values) that practice the required FINAL: answer format,
  units, inspection dispositions, and missing-input detection.

Writes training/selflearn_seed_inbox/engineering_qa_seed.jsonl.
"""

from __future__ import annotations

import json
from pathlib import Path

import build_dataset
import ingest
from selflearn_common import normalize_text

HERE = Path(__file__).resolve().parent
OUT = HERE / "selflearn_seed_inbox" / "engineering_qa_seed.jsonl"
BENCHMARK = HERE / "acceptance_benchmark_v1.json"


def _g(value: float) -> str:
    return f"{value:g}"


def _qa(instruction: str, output: str, input_text: str = "Curated SZM engineering seed drill") -> dict:
    return {"instruction": instruction, "input": input_text, "output": output}


def numeric_drills() -> list[dict]:
    rows: list[dict] = []

    # Energy in Wh: P W for t minutes.
    for power, minutes, answer in [
        (120, 30, 60.0), (90, 20, 30.0), (60, 45, 45.0),
        (240, 15, 60.0), (150, 40, 100.0), (75, 10, 12.5),
    ]:
        rows.append(
            _qa(
                f"A lab heater draws {power} W for {minutes} min. How much energy is consumed in Wh?",
                f"{_g(answer)} Wh\nEnergy = power x time = {power} W x ({minutes}/60 h) = {_g(answer)} Wh.",
            )
        )

    # Thermal rise K: Q W through R K/W.
    for power, resistance, answer in [
        (20, 3.0, 60.0), (12, 1.5, 18.0), (50, 0.8, 40.0),
        (8, 4.0, 32.0), (25, 1.2, 30.0), (10, 3.5, 35.0),
    ]:
        rows.append(
            _qa(
                f"A component dissipates {_g(power)} W through a thermal resistance of {_g(resistance)} K/W. What is the temperature rise in K?",
                f"{_g(answer)} K\nTemperature rise = Q x R = {_g(power)} W x {_g(resistance)} K/W = {_g(answer)} K.",
            )
        )

    # Nyquist frequency: sampling period in ms.
    for period_ms, fs_hz, nyquist_hz in [
        (5.0, 200.0, 100.0), (2.0, 500.0, 250.0), (10.0, 100.0, 50.0),
        (8.0, 125.0, 62.5), (16.0, 62.5, 31.25), (20.0, 50.0, 25.0),
    ]:
        rows.append(
            _qa(
                f"A sensor logger samples every {_g(period_ms)} ms. What is the Nyquist frequency in Hz?",
                f"{_g(nyquist_hz)} Hz\nfs = 1/({_g(period_ms)} ms) = {_g(fs_hz)} Hz; Nyquist = fs/2 = {_g(nyquist_hz)} Hz.",
            )
        )

    # Net force F = m*a.
    for mass, accel, force in [(12, 3.0, 36.0), (5, 4.0, 20.0), (8, 1.5, 12.0),
                               (20, 2.5, 50.0), (3, 9.0, 27.0), (15, 4.0, 60.0)]:
        rows.append(
            _qa(
                f"A {_g(mass)} kg cart accelerates at {_g(accel)} m/s^2. What is the net force in N?",
                f"{_g(force)} N\nF = m x a = {_g(mass)} kg x {_g(accel)} m/s^2 = {_g(force)} N.",
            )
        )

    # Symmetric support reactions under a centered point load.
    for load, reaction in [(800, 400.0), (240, 120.0), (1000, 500.0), (150, 75.0), (360, 180.0), (500, 250.0)]:
        rows.append(
            _qa(
                f"A {load} N load is placed at the center of a weightless simply supported beam. What is the reaction force at each support in N?",
                f"{_g(reaction)} N\nSymmetric support reaction = load/2 = {load} N / 2 = {_g(reaction)} N each.",
            )
        )

    # Mass flow rate = density * volumetric flow.
    for density, flow, mass_flow in [(1000, 0.02, 20.0), (850, 0.01, 8.5), (600, 0.025, 15.0),
                                     (1200, 0.005, 6.0), (750, 0.04, 30.0), (900, 0.015, 13.5)]:
        rows.append(
            _qa(
                f"A fluid of density {density} kg/m^3 flows at {_g(flow)} m^3/s. What is the mass flow rate in kg/s?",
                f"{_g(mass_flow)} kg/s\nMass flow = density x volumetric flow = {density} kg/m^3 x {_g(flow)} m^3/s = {_g(mass_flow)} kg/s.",
            )
        )

    # Diametral clearance = bore - pin.
    for bore, pin in [(25.50, 25.20), (40.05, 39.80), (12.30, 12.18),
                      (50.00, 49.75), (18.00, 17.92), (33.40, 33.10)]:
        clearance = round(bore - pin, 2)
        rows.append(
            _qa(
                f"A bore measures {bore:.2f} mm and the mating pin measures {pin:.2f} mm. What is the diametral clearance in mm?",
                f"{clearance:.2f} mm\nClearance = bore - pin = {bore:.2f} mm - {pin:.2f} mm = {clearance:.2f} mm.",
            )
        )
    return rows


def inspection_drills() -> list[dict]:
    rows: list[dict] = []
    cases = [
        (10.000, 10.080, 10.040, 0.015),  # contained -> PASS
        (10.000, 10.080, 10.005, 0.010),  # partial overlap -> REVIEW
        (12.00, 12.10, 12.22, 0.020),     # disjoint -> FAIL
        (20.000, 20.060, 20.020, 0.010),  # contained -> PASS
        (5.00, 5.20, 5.17, 0.020),        # contained -> PASS
        (5.00, 5.20, 5.19, 0.030),        # partial overlap -> REVIEW
        (8.00, 8.30, 8.42, 0.020),        # disjoint -> FAIL
        (3.00, 3.10, 2.98, 0.010),        # disjoint -> FAIL
    ]
    for low, high, measured, half in cases:
        lo, hi = measured - half, measured + half
        if lo >= low - 1e-9 and hi <= high + 1e-9:
            disposition, why = "PASS", "uncertainty interval is fully inside the allowable range"
        elif hi < low - 1e-9 or lo > high + 1e-9:
            disposition, why = "FAIL", "uncertainty interval is disjoint from the allowable range"
        else:
            disposition, why = "REVIEW", "uncertainty interval overlaps but is not fully contained"
        rows.append(
            _qa(
                f"Allowable dimensional range is {low:.3f} mm to {high:.3f} mm. Measurement is {measured:.3f} mm "
                f"with uncertainty +/-{half:.3f} mm. Rule: PASS if the uncertainty interval is fully inside the "
                f"allowable range, FAIL if disjoint, otherwise REVIEW. What is the disposition? Answer PASS, FAIL, or REVIEW.",
                f"{disposition}\nUncertainty interval [{lo:.3f}, {hi:.3f}] mm vs allowable [{low:.3f}, {high:.3f}] mm; "
                f"{why} -> {disposition}.",
            )
        )
    return rows


def reasoning_and_traceability_drills() -> list[dict]:
    return [
        _qa(
            "A beam deflects 0.3 mm under an unknown applied load. Can the stiffness be computed? "
            "Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT\nStiffness needs the applied force (load), which is unknown.",
        ),
        _qa(
            "A cantilever deflects 0.4 mm under an unknown force. Can stiffness be computed? "
            "Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT\nApplied force (load) is missing, so stiffness cannot be computed.",
        ),
        _qa(
            "A shaft transmits 12 N.m of torque but its angular speed is unknown. Can shaft power be computed? "
            "Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT\nShaft power = torque x angular speed; angular speed is missing.",
        ),
        _qa(
            "A cantilever deflects 0.40 mm under a 20 N load. Can stiffness be computed? "
            "Answer INSUFFICIENT or SUFFICIENT and give the stiffness in N/mm.",
            "SUFFICIENT\nStiffness = force / deflection = 20 N / 0.40 mm = 50 N/mm.",
        ),
        _qa(
            "A shaft transmits 15 N.m of torque at 100 rad/s. Can shaft power be computed? "
            "Answer INSUFFICIENT or SUFFICIENT and give the power in W.",
            "SUFFICIENT\nShaft power = torque x angular speed = 15 N.m x 100 rad/s = 1500 W.",
        ),
        _qa(
            "An inspection record is missing the mandatory calibration certificate ID needed for release. "
            "Should the disposition be RELEASE or HOLD?",
            "HOLD\nMandatory traceable calibration ID is missing, so release is blocked.",
        ),
        _qa(
            "A test report includes a valid traceable calibration ID and all checks pass. "
            "Should the disposition be RELEASE or HOLD?",
            "RELEASE\nRequired traceable calibration ID is present and all checks pass.",
        ),
        _qa(
            "A calibration record references an expired calibration ID for a release measurement. "
            "Should the disposition be RELEASE or HOLD?",
            "HOLD\nExpired calibration is not valid traceable evidence for release.",
        ),
    ]


def knowledge_rows() -> list[dict]:
    rows = []
    for record in build_dataset.build_records(build_dataset.SKILLS):
        instruction = normalize_text(record.get("instruction", ""))
        input_text = normalize_text(record.get("input", ""))
        output = normalize_text(record.get("output", ""))
        if ingest.is_useful_engineering(instruction + " " + input_text + " " + output):
            rows.append({"instruction": instruction, "input": input_text, "output": output})
    return rows


def build_rows() -> list[dict]:
    rows = knowledge_rows() + numeric_drills() + inspection_drills() + reasoning_and_traceability_drills()
    benchmark = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    benchmark_prompts = {normalize_text(case["prompt"]).lower() for case in benchmark["cases"]}
    seen_prompts: set[str] = set()
    for index, row in enumerate(rows):
        prompt_key = normalize_text(row["instruction"]).lower()
        if prompt_key in benchmark_prompts:
            raise ValueError(f"Seed row {index} duplicates a held-out benchmark prompt: {row['instruction']}")
        if prompt_key in seen_prompts:
            raise ValueError(f"Duplicate seed prompt: {row['instruction']}")
        seen_prompts.add(prompt_key)
        combined = normalize_text(row["instruction"]) + " " + normalize_text(row.get("input", "")) + " " + normalize_text(row["output"])
        reasons = ingest.quality_reasons(combined)
        if reasons:
            raise ValueError(f"Seed row {index} fails quality gate {reasons}: {row['instruction'][:80]}")
    return rows


def main() -> None:
    rows = build_rows()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Wrote {len(rows)} curated seed rows to {OUT}")


if __name__ == "__main__":
    main()
