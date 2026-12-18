"""Build an additional curated seed inbox (v2) for self-learning.

This is additive: it writes a new inbox directory and never modifies the
original ``engineering_qa_seed.jsonl``.  Drills use fresh numbers that are
deliberately different from the held-out acceptance benchmark.

Focus: balanced PASS / REVIEW / FAIL interval reasoning, plus unit, missing
input, and traceability drills.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "selflearn_seed_inbox_v2"
OUT = OUT_DIR / "engineering_qa_seed_v2.jsonl"


def _qa(instruction: str, output: str) -> dict:
    return {
        "instruction": instruction,
        "input": "Curated SZM engineering seed drill v2",
        "output": output,
    }


def _g(value: float) -> str:
    return f"{value:g}"


def _interval_instruction(lo: float, hi: float, meas: float, unc: float) -> str:
    return (
        f"Allowable dimensional range is {lo:.3f} mm to {hi:.3f} mm. "
        f"Measurement is {meas:.3f} mm with uncertainty +/-{unc:.3f} mm. "
        "Rule: PASS if the uncertainty interval is fully inside the allowable "
        "range, FAIL if disjoint, otherwise REVIEW. What is the disposition? "
        "Answer PASS, FAIL, or REVIEW."
    )


def interval_rows() -> list[dict]:
    cases = [
        # (lo, hi, measurement, uncertainty, expected)
        (6.000, 6.060, 6.030, 0.010, "PASS"),
        (14.000, 14.100, 14.050, 0.020, "PASS"),
        (22.000, 22.080, 22.040, 0.015, "PASS"),
        (3.500, 3.560, 3.530, 0.010, "PASS"),
        (40.000, 40.200, 40.100, 0.040, "PASS"),
        (9.000, 9.090, 9.045, 0.020, "PASS"),
        (17.200, 17.300, 17.250, 0.020, "PASS"),
        (55.000, 55.500, 55.250, 0.100, "PASS"),
        (7.000, 7.050, 7.045, 0.010, "REVIEW"),
        (11.000, 11.060, 11.000, 0.020, "REVIEW"),
        (19.000, 19.080, 19.075, 0.015, "REVIEW"),
        (4.000, 4.040, 4.005, 0.010, "REVIEW"),
        (30.000, 30.100, 30.090, 0.030, "REVIEW"),
        (8.500, 8.560, 8.555, 0.010, "REVIEW"),
        (26.000, 26.080, 26.010, 0.020, "REVIEW"),
        (63.000, 63.300, 63.280, 0.050, "REVIEW"),
        (5.000, 5.050, 5.200, 0.010, "FAIL"),
        (13.000, 13.100, 12.800, 0.020, "FAIL"),
        (21.000, 21.060, 21.200, 0.015, "FAIL"),
        (2.500, 2.560, 2.700, 0.010, "FAIL"),
        (45.000, 45.100, 45.300, 0.020, "FAIL"),
        (10.000, 10.050, 9.800, 0.010, "FAIL"),
        (33.000, 33.090, 33.300, 0.020, "FAIL"),
        (70.000, 70.200, 69.700, 0.050, "FAIL"),
    ]
    reason = {
        "PASS": "the uncertainty interval is fully inside the allowable range",
        "REVIEW": "the uncertainty interval overlaps but is not fully contained",
        "FAIL": "the uncertainty interval is disjoint from the allowable range",
    }
    rows: list[dict] = []
    for lo, hi, meas, unc, expected in cases:
        ilo = round(meas - unc, 3)
        ihi = round(meas + unc, 3)
        rows.append(
            _qa(
                _interval_instruction(lo, hi, meas, unc),
                f"{expected}\nUncertainty interval [{_g(ilo)}, {_g(ihi)}] mm vs "
                f"allowable [{_g(lo)}, {_g(hi)}] mm; {reason[expected]} -> {expected}.",
            )
        )
    return rows


def numeric_rows() -> list[dict]:
    rows: list[dict] = []
    for power, minutes, answer in [(90, 40, 60.0), (120, 15, 30.0), (300, 12, 60.0)]:
        rows.append(
            _qa(
                f"A lab heater draws {power} W for {minutes} min. How much energy is consumed in Wh?",
                f"{_g(answer)} Wh\nEnergy = power x time = {power} W x ({minutes}/60 h) = {_g(answer)} Wh.",
            )
        )
    for power, resistance, answer in [(24, 1.5, 36.0), (15, 2.0, 30.0), (40, 0.75, 30.0)]:
        rows.append(
            _qa(
                f"A component dissipates {_g(power)} W through a thermal resistance of "
                f"{_g(resistance)} K/W. What is the temperature rise in K?",
                f"{_g(answer)} K\nTemperature rise = P x R = {_g(power)} W x "
                f"{_g(resistance)} K/W = {_g(answer)} K.",
            )
        )
    for period_ms, answer in [(2.5, 200.0), (8.0, 62.5), (1.25, 400.0)]:
        rows.append(
            _qa(
                f"A sensor logger samples every {_g(period_ms)} ms. What is the Nyquist frequency in Hz?",
                f"{_g(answer)} Hz\nf_N = 1/(2 x {_g(period_ms)} ms) = {_g(answer)} Hz.",
            )
        )
    for load, answer in [(720, 360.0), (1000, 500.0), (250, 125.0)]:
        rows.append(
            _qa(
                f"A {load} N load is placed at the center of a weightless simply supported beam. "
                "What is the reaction force at each support in N?",
                f"{_g(answer)} N\nSymmetric reaction = {load} N / 2 = {_g(answer)} N each.",
            )
        )
    for density, flow, answer in [(950, 0.02, 19.0), (1100, 0.012, 13.2), (780, 0.025, 19.5)]:
        rows.append(
            _qa(
                f"A fluid of density {density} kg/m^3 flows at {_g(flow)} m^3/s. "
                "What is the mass flow rate in kg/s?",
                f"{_g(answer)} kg/s\nMass flow = {density} kg/m^3 x {_g(flow)} m^3/s = {_g(answer)} kg/s.",
            )
        )
    for bore, pin, answer in [(28.40, 28.12, 0.28), (45.00, 44.70, 0.30), (16.50, 16.34, 0.16)]:
        rows.append(
            _qa(
                f"A bore measures {bore:.2f} mm and the mating pin measures {pin:.2f} mm. "
                "What is the diametral clearance in mm?",
                f"{answer:.2f} mm\nClearance = {bore:.2f} mm - {pin:.2f} mm = {answer:.2f} mm.",
            )
        )
    return rows


def insufficiency_rows() -> list[dict]:
    cases = [
        ("A shaft twists 0.5 degrees under an unknown applied torque.", "torsional stiffness", "torque (load)"),
        ("A spring extends 3 mm under an unknown applied force.", "spring stiffness", "force (load)"),
        ("A beam deflects 0.4 mm under an unknown applied load.", "beam stiffness", "force (load)"),
        ("A column shortens 0.1 mm under an unknown compressive load.", "axial stiffness", "force (load)"),
        ("A belt stretches 2 mm under an unknown tension.", "belt stiffness", "tension (load)"),
        ("A membrane deflects 1.2 mm under an unknown pressure load.", "membrane stiffness", "pressure load"),
    ]
    rows: list[dict] = []
    for setup, quantity, missing in cases:
        rows.append(
            _qa(
                f"{setup} Can the {quantity} be computed? Answer INSUFFICIENT or "
                "SUFFICIENT and identify the missing input.",
                f"INSUFFICIENT\nThe applied {missing} is unknown. Stiffness needs both "
                "the load (force) and the deflection, so the calculation cannot be completed.",
            )
        )
    return rows


def traceability_rows() -> list[dict]:
    cases = [
        (
            "An inspection record is missing the mandatory calibration certificate ID needed for release.",
            "HOLD",
            "Mandatory traceable calibration ID is missing, so release is blocked.",
        ),
        (
            "A release measurement cites a calibration ID that expired last month.",
            "HOLD",
            "Expired calibration is not valid traceable evidence for release.",
        ),
        (
            "A test report includes a valid, current traceable calibration ID and all checks pass.",
            "RELEASE",
            "Required traceable calibration ID is present and current.",
        ),
    ]
    rows: list[dict] = []
    for prompt, disposition, reason in cases:
        rows.append(
            _qa(
                f"{prompt} Should the disposition be RELEASE or HOLD?",
                f"{disposition}\n{reason}",
            )
        )
    return rows


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = interval_rows() + numeric_rows() + insufficiency_rows() + traceability_rows()
    with open(OUT, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main()
