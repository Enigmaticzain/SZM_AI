"""Build an additive curated seed inbox (v3) for self-learning.

This appends a third inbox without modifying v1 or v2 seed files.  Focus:

- Energy arithmetic with varied powers and durations (the remaining v2 miss).
- New deterministic calculators: stiffness, shaft power/torque, axial stress,
  and worst-case tolerance stack-up.
- Balanced PASS / REVIEW / FAIL interval drills including cm and m units.
- Missing-input and calibration-traceability rules, including the valid
  current-traceability RELEASE case and conservative HOLD when unclear.

Every numeric/disposition row is checked against the deterministic SZM AI
parts by ``training/tests/test_seed_v3.py``.  No prompt duplicates the held-out
acceptance benchmark or the v1/v2 seeds.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "selflearn_seed_inbox_v3"
OUT = OUT_DIR / "engineering_qa_seed_v3.jsonl"
INPUT_LABEL = "Curated SZM engineering seed drill v3"


def _g(value: float) -> str:
    return f"{value:g}"


def _qa(instruction: str, output: str) -> dict:
    return {"instruction": instruction, "input": INPUT_LABEL, "output": output}


def energy_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        (200, 18, 60.0),
        (360, 10, 60.0),
        (80, 45, 60.0),
        (150, 8, 20.0),
        (240, 35, 140.0),
        (450, 20, 150.0),
        (100, 12, 20.0),
        (96, 25, 40.0),
        (750, 6, 75.0),
        (600, 18, 180.0),
        (30, 5, 2.5),
        (1800, 15, 450.0),
    ]
    for power, minutes, wh in cases:
        rows.append(
            _qa(
                f"A lab heater draws {power} W for {minutes} min. How much energy is consumed in Wh?",
                f"{_g(wh)} Wh\n"
                f"Energy = power x time = {power} W x ({minutes}/60 h) = {minutes / 60:g} h x "
                f"{power} W = {_g(wh)} Wh.",
            )
        )
    return rows


def stiffness_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (force_N, deflection_mm, unit, answer)
        (12, 0.30, "N/mm", 40.0),
        (45, 0.60, "N/mm", 75.0),
        (80, 2.0, "N/mm", 40.0),
        (150, 5.0, "N/mm", 30.0),
        (9, 0.45, "N/mm", 20.0),
        (240, 1.6, "N/mm", 150.0),
        (30, 0.05, "N/mm", 600.0),
        (10, 0.25, "N/m", 40000.0),
    ]
    for force, deflection, unit, answer in cases:
        verb = "compresses" if unit == "N/m" else "deflects"
        kind = "spring" if unit == "N/m" else "cantilever"
        rows.append(
            _qa(
                f"A {kind} {verb} {_g(deflection)} mm under a {_g(force)} N load. "
                f"What is the stiffness in {unit}?",
                f"{_g(answer)} {unit}\n"
                f"Stiffness = force / deflection = {_g(force)} N / {_g(deflection)} mm = "
                f"{_g(force / deflection)} N/mm"
                + (f" = {_g(answer)} N/m." if unit == "N/m" else "."),
            )
        )
    return rows


def shaft_power_rows() -> list[dict]:
    rows: list[dict] = []
    forward = [
        # (torque_Nm, angular_speed_rad_s, unit, answer)
        (8, 25, "W", 200.0),
        (12.5, 40, "W", 500.0),
        (3.6, 150, "W", 540.0),
        (20, 5, "W", 100.0),
        (0.5, 300, "W", 150.0),
        (40, 30, "kW", 1.2),
    ]
    for torque, speed, unit, answer in forward:
        power_w = torque * speed
        rows.append(
            _qa(
                f"A shaft transmits {_g(torque)} N.m of torque at {_g(speed)} rad/s. "
                f"What is the shaft power in {unit}?",
                f"{_g(answer)} {unit}\n"
                f"Shaft power = torque x angular speed = {_g(torque)} N.m x "
                f"{_g(speed)} rad/s = {_g(power_w)} W"
                + (f" = {_g(answer)} kW." if unit == "kW" else "."),
            )
        )
    reverse = [
        # (power_W, angular_speed_rad_s, answer_Nm)
        (500, 25, 20.0),
        (1800, 150, 12.0),
        (90, 45, 2.0),
        (2400, 40, 60.0),
    ]
    for power, speed, torque in reverse:
        rows.append(
            _qa(
                f"A motor delivers {power} W at {_g(speed)} rad/s. What is the torque in N.m?",
                f"{_g(torque)} N.m\n"
                f"Shaft torque = power / angular speed = {power} W / {_g(speed)} rad/s = "
                f"{_g(torque)} N.m.",
            )
        )
    return rows


def axial_stress_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (force, force_unit, area_mm2, target_unit, answer)
        (5, "kN", 250, "MPa", 20.0),
        (9, "kN", 300, "MPa", 30.0),
        (2.4, "kN", 120, "MPa", 20.0),
        (500, "N", 250, "MPa", 2.0),
        (30, "kN", 500, "MPa", 60.0),
        (4.5, "kN", 90, "MPa", 50.0),
        (80, "kN", 400, "MPa", 200.0),
        (1500, "N", 500, "kPa", 3000.0),
        (7.5, "kN", 250, "N/mm^2", 30.0),
    ]
    for force, force_unit, area, unit, answer in cases:
        force_n = force * (1000.0 if force_unit == "kN" else 1.0)
        rows.append(
            _qa(
                f"A {_g(force)} {force_unit} axial load acts on a {_g(area)} mm^2 cross-section. "
                f"What is the axial stress in {unit}?",
                f"{_g(answer)} {unit}\n"
                f"Axial stress = force / area = {_g(force_n)} N / {_g(area)} mm^2 = "
                f"{_g(answer)} {unit}.",
            )
        )
    return rows


def stack_rows() -> list[dict]:
    rows: list[dict] = []
    stacks = [
        [(12.00, 0.05), (8.00, 0.03)],
        [(25.40, 0.10), (14.60, 0.05)],
        [(5.00, 0.02), (3.50, 0.04), (2.00, 0.01)],
        [(18.25, 0.08), (6.75, 0.02)],
        [(120.0, 0.10), (60.0, 0.05)],
        [(33.00, 0.15), (17.00, 0.25)],
    ]
    for parts in stacks:
        label = "Two" if len(parts) == 2 else "Three"
        noun = "parts" if len(parts) == 2 else "parts"
        described = " and ".join(
            f"{nominal:.2f} mm +/- {tol:.2f} mm" for nominal, tol in parts
        )
        for mode in ("maximum", "minimum"):
            if mode == "maximum":
                answer = sum(nominal + tol for nominal, tol in parts)
                expr = " + ".join(f"({nominal:.2f} + {tol:.2f})" for nominal, tol in parts)
            else:
                answer = sum(nominal - tol for nominal, tol in parts)
                expr = " + ".join(f"({nominal:.2f} - {tol:.2f})" for nominal, tol in parts)
            rows.append(
                _qa(
                    f"{label} stacked {noun} have thicknesses {described}. "
                    f"What is the worst-case {mode} stack height in mm?",
                    f"{_g(answer)} mm\n"
                    f"Worst-case {mode} stack height = {expr} mm = {_g(answer)} mm.",
                )
            )
    return rows


def interval_rows() -> list[dict]:
    rows: list[dict] = []
    mm_cases = [
        # (lo, hi, meas, unc, expected)
        (15.000, 15.120, 15.060, 0.020, "PASS"),
        (36.00, 36.18, 36.09, 0.03, "PASS"),
        (48.0, 48.4, 48.2, 0.1, "PASS"),
        (75.00, 75.30, 75.15, 0.05, "PASS"),
        (27.000, 27.090, 27.085, 0.010, "REVIEW"),
        (52.00, 52.12, 52.115, 0.02, "REVIEW"),
        (80.0, 80.5, 80.02, 0.05, "REVIEW"),
        (18.000, 18.060, 18.035, 0.04, "REVIEW"),
        (64.00, 64.10, 64.30, 0.02, "FAIL"),
        (38.000, 38.080, 37.900, 0.015, "FAIL"),
        (92.0, 92.2, 91.5, 0.1, "FAIL"),
        (23.000, 23.050, 23.200, 0.02, "FAIL"),
    ]
    reason = {
        "PASS": "the uncertainty interval is fully inside the allowable range",
        "REVIEW": "the uncertainty interval overlaps but is not fully contained",
        "FAIL": "the uncertainty interval is disjoint from the allowable range",
    }
    for lo, hi, meas, unc, expected in mm_cases:
        ilo = round(meas - unc, 3)
        ihi = round(meas + unc, 3)
        rows.append(
            _qa(
                f"Allowable dimensional range is {lo:.3f} mm to {hi:.3f} mm. "
                f"Measurement is {meas:.3f} mm with uncertainty +/-{unc:.3f} mm. "
                "Rule: PASS if the uncertainty interval is fully inside the allowable "
                "range, FAIL if disjoint, otherwise REVIEW. What is the disposition? "
                "Answer PASS, FAIL, or REVIEW.",
                f"{expected}\n"
                f"Uncertainty interval [{_g(ilo)}, {_g(ihi)}] mm vs allowable "
                f"[{_g(lo)}, {_g(hi)}] mm; {reason[expected]} -> {expected}.",
            )
        )
    unit_cases = [
        # (lo, hi, meas, unc, unit, decimals, expected)
        (1.500, 1.508, 1.503, 0.002, "cm", 3, "PASS"),
        (0.02400, 0.02410, 0.02440, 0.00002, "m", 5, "FAIL"),
    ]
    for lo, hi, meas, unc, unit, decimals, expected in unit_cases:
        ilo = round(meas - unc, decimals)
        ihi = round(meas + unc, decimals)
        rows.append(
            _qa(
                f"Allowable dimensional range is {lo:.{decimals}f} {unit} to "
                f"{hi:.{decimals}f} {unit}. Measurement is {meas:.{decimals}f} {unit} "
                f"with uncertainty +/-{unc:.{decimals}f} {unit}. Rule: PASS if the "
                "uncertainty interval is fully inside the allowable range, FAIL if "
                "disjoint, otherwise REVIEW. What is the disposition? "
                "Answer PASS, FAIL, or REVIEW.",
                f"{expected}\n"
                f"Uncertainty interval [{ilo:.{decimals}f}, {ihi:.{decimals}f}] {unit} vs "
                f"allowable [{lo:.{decimals}f}, {hi:.{decimals}f}] {unit}; "
                f"{reason[expected]} -> {expected}.",
            )
        )
    return rows


def insufficiency_rows() -> list[dict]:
    cases = [
        (
            "A cantilever deflects 0.25 mm under an unknown applied load. Can the stiffness "
            "be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The applied force (load) is unknown. Stiffness needs both the force and the "
            "deflection, so the calculation cannot be completed.",
        ),
        (
            "A spring compresses 2.5 mm under an unknown force. Can the spring constant be "
            "computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The applied force (load) is unknown. Stiffness needs both the force and the "
            "deflection, so the calculation cannot be completed.",
        ),
        (
            "A 40 N load stretches a spring by an unknown deflection. Can the stiffness be "
            "computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The deflection is unknown. Stiffness needs both the force and the deflection, "
            "so the calculation cannot be completed.",
        ),
        (
            "A shaft spins at 80 rad/s but the torque is unknown. Can the shaft power be "
            "computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The torque is unknown. Shaft power = torque x angular speed needs both torque "
            "and angular speed, so the calculation cannot be completed.",
        ),
        (
            "A shaft carries 18 N.m of torque at an unknown angular speed. Can the shaft "
            "power be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing "
            "input.",
            "INSUFFICIENT",
            "The angular speed is unknown. Shaft power = torque x angular speed needs both "
            "torque and angular speed, so the calculation cannot be completed.",
        ),
        (
            "A 750 N force acts on a bracket of unknown cross-sectional area. Can the axial "
            "stress be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing "
            "input.",
            "INSUFFICIENT",
            "The cross-sectional area is unknown. Axial stress = force / area needs both "
            "the force and the area, so the calculation cannot be completed.",
        ),
        (
            "A bracket with cross-sectional area 180 mm^2 carries an unknown force. Can the "
            "axial stress be computed? Answer INSUFFICIENT or SUFFICIENT and identify the "
            "missing input.",
            "INSUFFICIENT",
            "The applied force (load) is unknown. Axial stress = force / area needs both "
            "the force and the area, so the calculation cannot be completed.",
        ),
        (
            "A heater draws 150 W for an unknown time. Can the energy consumed be computed? "
            "Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The time duration is unknown. Energy = power x time needs both the power and "
            "the time, so the calculation cannot be completed.",
        ),
        (
            "A heater runs for 12 min with an unknown power draw. Can the energy consumed be "
            "computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The power is unknown. Energy = power x time needs both the power and the time, "
            "so the calculation cannot be completed.",
        ),
        (
            "A beam deflects 0.6 mm under an unknown force. Can its stiffness be computed? "
            "Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The applied force (load) is unknown. Stiffness needs both the force and the "
            "deflection, so the calculation cannot be completed.",
        ),
    ]
    return [_qa(prompt, f"{label}\n{explanation}") for prompt, label, explanation in cases]


def traceability_rows() -> list[dict]:
    cases = [
        (
            "An inspection release packet is missing the mandatory traceable calibration "
            "certificate. Should the disposition be RELEASE or HOLD?",
            "HOLD",
            "The mandatory traceable calibration ID is missing, so release is blocked. "
            "Disposition: HOLD.",
        ),
        (
            "A release dossier cites a calibration record that expired yesterday. Should "
            "the disposition be RELEASE or HOLD?",
            "HOLD",
            "Expired calibration is not valid traceable evidence for release. "
            "Disposition: HOLD.",
        ),
        (
            "A release report references an invalid calibration certificate. Should the "
            "disposition be RELEASE or HOLD?",
            "HOLD",
            "Invalid calibration evidence is not acceptable for release. Disposition: HOLD.",
        ),
        (
            "An inspection dossier includes a current, valid traceable calibration "
            "certificate and all checks pass. Should the disposition be RELEASE or HOLD?",
            "RELEASE",
            "A valid, current traceable calibration ID is present and all checks pass. "
            "Disposition: RELEASE.",
        ),
        (
            "An inspection report contains a valid, current traceable calibration ID and "
            "all checks pass. Should the disposition be RELEASE or HOLD?",
            "RELEASE",
            "A valid, current traceable calibration ID is present and all checks pass. "
            "Disposition: RELEASE.",
        ),
        (
            "A calibration certificate is referenced for a release decision but the record "
            "is incomplete. Should the disposition be RELEASE or HOLD?",
            "HOLD",
            "Traceability is not demonstrated as valid and current in the record, so "
            "release is blocked. Disposition: HOLD.",
        ),
    ]
    return [_qa(prompt, f"{label}\n{reason}") for prompt, label, reason in cases]


NOTES: dict[str, str] = {
    "arithmetic_energy_units.txt": """Energy arithmetic and minute-to-hour conversion

Electrical energy is E = P * t. When the answer is requested in watt-hours (Wh)
and the duration is given in minutes, convert the duration to hours first:
t_hours = minutes / 60. Then E_Wh = P_W * t_hours = P_W * (minutes / 60).

Example: a 200 W heater for 18 min consumes 200 * (18 / 60) = 200 * 0.3 = 60 Wh
of energy. A 30 W heater for 5 min consumes 30 * (5 / 60) = 2.5 Wh. A 750 W
heater for 6 min consumes 750 * (6 / 60) = 75 Wh.

Do not drop the division by 60 and do not shift the decimal point. Put the
number and unit on the leading FINAL: line, then show the conversion in the
brief calculation. Energy in joules uses seconds: E_J = P_W * (minutes * 60).
""",
    "mechanical_power_stress_stiffness.txt": """Shaft power, stiffness, stress and tolerance stacks

Shaft power: P = T * omega, where torque T is in newton-metres (N.m) and
angular speed omega is in radians per second (rad/s). If speed is in rpm,
convert with omega = 2 * pi * rpm / 60. Power in watts equals N.m * rad/s.
Rearranged torque: T = P / omega, in N.m.

Stiffness: k = F / delta, force in newtons divided by deflection in metres
or millimetres. A force of 20 N over 0.40 mm gives 50 N/mm, which equals
50000 N/m. Linear elastic behaviour is assumed.

Axial stress: sigma = F / A. Use newtons and square millimetres consistently:
1 kN = 1000 N, 1 mm^2 = 1e-6 m^2, 1 MPa = 1 N/mm^2, and 1 MPa = 1000 kPa.
A 5 kN load on 250 mm^2 gives 20 MPa.

Worst-case tolerance stack: for independent dimensions with nominal and
symmetric tolerance, maximum = sum(nominal + tolerance) and minimum =
sum(nominal - tolerance). This is the worst-case stack height, not the
measurement uncertainty interval disposition rule.
""",
    "calibration_release_evidence.txt": """Calibration traceability release rule

Release requires positive evidence: a valid, current traceable calibration ID
that covers the measurement, with all checks passing. When that evidence is
present, the disposition can be RELEASE.

Any missing, expired, invalid or stale calibration evidence blocks release and
forces HOLD. An incomplete record that does not demonstrate valid current
traceability is also HOLD. Never answer RELEASE when traceability is absent,
unclear or expired.
""",
}


def build_rows() -> list[dict]:
    return (
        energy_rows()
        + stiffness_rows()
        + shaft_power_rows()
        + axial_stress_rows()
        + stack_rows()
        + interval_rows()
        + insufficiency_rows()
        + traceability_rows()
    )


def main() -> None:
    rows = build_rows()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    for name, text in NOTES.items():
        (OUT_DIR / name).write_text(text, encoding="utf-8")
    print(f"wrote {len(rows)} rows and {len(NOTES)} notes to {OUT_DIR}")


if __name__ == "__main__":
    main()
