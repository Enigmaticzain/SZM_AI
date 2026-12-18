"""Build an additive curated seed inbox (v4) for self-learning.

This writes a fourth inbox directory and never modifies v1, v2 or v3 seeds, nor
the held-out acceptance benchmarks v1 and v2 (whose prompts are never ingested
into training data).  Drills use fresh numbers and phrasing distinct from the
benchmarks.

Focus:

- Drills for every new v4 deterministic calculator:
  Ohm's law (voltage/current/resistance), electrical power, Newton's second law,
  pressure, thermal conduction, volumetric flow, moment, density, spring energy.
- Interval overlap / boundary PASS / REVIEW / FAIL targets, including cm/m units
  and zero-offset boundary cases.
- Missing-input drills covering every new calculator family.
- Traceability RELEASE / HOLD drills.

Every row is verified against the deterministic SZM AI parts by
``training/tests/test_seed_v4.py``, so a seed drill can never teach a wrong
disposition or calculation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from szm_ai.units import format_number

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "selflearn_seed_inbox_v4"
OUT = OUT_DIR / "engineering_qa_seed_v4.jsonl"
INPUT_LABEL = "Curated SZM engineering seed drill v4"


def _fmt(value: float) -> str:
    return format_number(value)


def _qa(instruction: str, output: str) -> dict:
    return {"instruction": instruction, "input": INPUT_LABEL, "output": output}


def ohm_law_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (resistance_ohm, current_A, unit, answer)
        (150, 0.40, "V", 60.0),
        (2700, 0.05, "V", 135.0),
        (8200, 0.02, "V", 164.0),
        # (voltage_V, resistance_ohm, unit, answer)
        (36, 18, "A", 2.0),
        (110, 55, "A", 2.0),
        (9, 1500, "mA", 6.0),
        # (voltage_V, current_A, unit, answer)
        (230, 3, "ohm", 76.66666666666667),
        (12, 4, "ohm", 3.0),
        (6, 0.01, "kohm", 0.6),
    ]
    for a, b, unit, answer in cases:
        if unit == "V":
            prompt = (
                f"A {_fmt(a)} ohm resistor carries a current of {_fmt(b)} A. "
                f"What is the voltage drop in {unit}?"
            )
        elif unit in ("A", "mA"):
            prompt = (
                f"A {_fmt(a)} V supply is connected across a {_fmt(b)} ohm resistor. "
                f"What current flows in {unit}?"
            )
        elif unit == "ohm":
            prompt = (
                f"A {_fmt(a)} V source drives {_fmt(b)} A through a resistor. "
                f"What is the resistance in {unit}?"
            )
        else:  # kohm
            prompt = (
                f"A {_fmt(a)} V source drives {_fmt(b)} A through a resistor. "
                f"What is the resistance in {unit}?"
            )
        rows.append(
            _qa(
                prompt,
                f"{_fmt(answer)} {unit}\n"
                f"Ohm's law result = {_fmt(answer)} {unit}.",
            )
        )
    return rows


def electrical_power_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (voltage_V, current_A, unit, answer)
        (200, 4, "W", 800.0),
        (12, 3, "W", 36.0),
        (240, 2.5, "kW", 0.6),
        # (power_W, voltage_V, unit, answer)
        (600, 120, "A", 5.0),
        (48, 24, "A", 2.0),
        # (power_W, current_A, unit, answer)
        (750, 5, "V", 150.0),
        (120, 4, "V", 30.0),
    ]
    for a, b, unit, answer in cases:
        if unit in ("W", "kW"):
            prompt = (
                f"A heater draws {_fmt(b)} A at {_fmt(a)} V. "
                f"What is the electrical power in {unit}?"
            )
            result = a * b
            if unit == "kW":
                result /= 1000.0
        elif unit == "A":
            prompt = (
                f"A {_fmt(a)} W heater operates at {_fmt(b)} V. "
                f"What current does it draw in {unit}?"
            )
            result = a / b
        else:  # V
            prompt = (
                f"A {_fmt(a)} W heater draws {_fmt(b)} A. "
                f"What voltage is required in {unit}?"
            )
            result = a / b
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Electrical power result = {_fmt(result)} {unit}.",
            )
        )
    return rows


def newton_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (mass_kg, accel_m_s2, unit, answer)
        (18, 4.0, "N", 72.0),
        (7, 9.81, "N", 68.67),
        (25, 3.2, "N", 80.0),
        # (force_N, mass_kg, unit, answer)
        (360, 45, "m/s^2", 8.0),
        (220, 55, "m/s^2", 4.0),
        # (force_N, accel_m_s2, unit, answer)
        (294, 4.9, "kg", 60.0),
        (440, 5.5, "kg", 80.0),
    ]
    for a, b, unit, answer in cases:
        if unit == "N":
            prompt = (
                f"A {_fmt(a)} kg cart accelerates at {_fmt(b)} m/s^2. "
                f"What net force is required in {unit}?"
            )
            result = a * b
        elif unit == "m/s^2":
            prompt = (
                f"A {_fmt(a)} N net force acts on a {_fmt(b)} kg mass. "
                f"What is the acceleration in {unit}?"
            )
            result = a / b
        else:  # kg
            prompt = (
                f"A {_fmt(a)} N net force accelerates a mass at {_fmt(b)} m/s^2. "
                f"What is the mass in {unit}?"
            )
            result = a / b
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Newton's second law result = {_fmt(result)} {unit}.",
            )
        )
    return rows


def pressure_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        (900, 0.006, "kPa", 150.0),
        (720, 0.012, "kPa", 60.0),
        (1500, 0.05, "Pa", 30000.0),
    ]
    for force, area, unit, answer in cases:
        prompt = (
            f"A {_fmt(force)} N force acts on a piston area of {_fmt(area)} m^2. "
            f"What is the pressure in {unit}?"
        )
        result = force / area
        if unit == "kPa":
            result /= 1000.0
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Pressure = force / area = {_fmt(force)} N / {_fmt(area)} m^2 = "
                f"{_fmt(result)} {unit}.",
            )
        )
    return rows


def thermal_conduction_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (k_W_mK, area_m2, deltaT_K, thickness_m, unit, answer)
        (0.4, 10, 25, 0.10, "W", 1000.0),
        (0.8, 15, 40, 0.25, "W", 1920.0),
        (150, 0.4, 60, 0.12, "kW", 30.0),
    ]
    for k, area, dt, thickness, unit, answer in cases:
        prompt = (
            f"A wall of thickness {_fmt(thickness)} m and area {_fmt(area)} m^2 has "
            f"thermal conductivity {_fmt(k)} W/(m.K). The temperature difference is "
            f"{_fmt(dt)} K. What is the heat transfer rate in {unit}?"
        )
        result = k * area * dt / thickness
        if unit == "kW":
            result /= 1000.0
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Heat transfer rate = k x A x dT / L = {_fmt(k)} x {_fmt(area)} x "
                f"{_fmt(dt)} / {_fmt(thickness)} = {_fmt(result)} {unit}.",
            )
        )
    return rows


def volumetric_flow_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        (0.003, 2.0, "L/s", 6.0),
        (0.008, 1.5, "L/s", 12.0),
        (0.002, 3.0, "m^3/s", 0.006),
    ]
    for area, velocity, unit, answer in cases:
        prompt = (
            f"Fluid flows through a pipe of cross-sectional area {_fmt(area)} m^2 "
            f"at {_fmt(velocity)} m/s. What is the volumetric flow rate in {unit}?"
        )
        result = area * velocity
        if unit == "L/s":
            result *= 1000.0
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Volumetric flow = area x velocity = {_fmt(area)} m^2 x {_fmt(velocity)} "
                f"m/s = {_fmt(result)} {unit}.",
            )
        )
    return rows


def moment_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        (40, 0.5, 20.0),
        (75, 0.3, 22.5),
        (110, 0.2, 22.0),
    ]
    for force, distance, answer in cases:
        prompt = (
            f"A {_fmt(force)} N force is applied at a lever arm of {_fmt(distance)} m. "
            f"What is the moment in N.m?"
        )
        rows.append(
            _qa(
                prompt,
                f"{_fmt(answer)} N.m\n"
                f"Moment = force x lever arm = {_fmt(force)} N x {_fmt(distance)} m = "
                f"{_fmt(answer)} N.m.",
            )
        )
    return rows


def density_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        (3.0, 0.001, "kg/m^3", 3000.0),
        (0.45, 0.00015, "kg/m^3", 3000.0),
        (9200, 1, "kg/m^3", 9200.0),
    ]
    for mass, volume, unit, answer in cases:
        prompt = (
            f"A block has mass {_fmt(mass)} kg and volume {_fmt(volume)} m^3. "
            f"What is its density in {unit}?"
        )
        result = mass / volume
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Density = mass / volume = {_fmt(mass)} kg / {_fmt(volume)} m^3 = "
                f"{_fmt(result)} {unit}.",
            )
        )
    return rows


def spring_energy_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        (150, 0.04, "J", 0.12),
        (300, 0.06, "J", 0.54),
        (250, 0.03, "mJ", 112.5),
    ]
    for k, x, unit, answer in cases:
        prompt = (
            f"A spring of stiffness {_fmt(k)} N/m is compressed {_fmt(x)} m. "
            f"How much energy is stored in {unit}?"
        )
        result = 0.5 * k * x * x
        if unit == "mJ":
            result *= 1000.0
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Spring energy = 0.5 x k x x^2 = 0.5 x {_fmt(k)} x ({_fmt(x)})^2 = "
                f"{_fmt(result)} {unit}.",
            )
        )
    return rows


def interval_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (lo, hi, meas, unc, unit, decimals, expected)
        (12.000, 12.160, 12.080, 0.040, "mm", 3, "PASS"),
        (30.000, 30.200, 30.190, 0.030, "mm", 3, "REVIEW"),
        (7.000, 7.090, 6.800, 0.010, "mm", 3, "FAIL"),
        (1.200, 1.208, 1.203, 0.002, "cm", 3, "PASS"),
        (0.03600, 0.03615, 0.03640, 0.00003, "m", 5, "FAIL"),
    ]
    reason = {
        "PASS": "the uncertainty interval is fully inside the allowable range",
        "REVIEW": "the uncertainty interval overlaps but is not fully contained",
        "FAIL": "the uncertainty interval is disjoint from the allowable range",
    }
    for lo, hi, meas, unc, unit, decimals, expected in cases:
        ilo = round(meas - unc, decimals)
        ihi = round(meas + unc, decimals)
        prompt = (
            f"Allowable dimensional range is {lo:.{decimals}f} {unit} to "
            f"{hi:.{decimals}f} {unit}. Measurement is {meas:.{decimals}f} {unit} "
            f"with uncertainty +/-{unc:.{decimals}f} {unit}. Rule: PASS if the "
            "uncertainty interval is fully inside the allowable range, FAIL if "
            "disjoint, otherwise REVIEW. What is the disposition? "
            "Answer PASS, FAIL, or REVIEW."
        )
        rows.append(
            _qa(
                prompt,
                f"{expected}\n"
                f"Uncertainty interval [{ilo:.{decimals}f}, {ihi:.{decimals}f}] "
                f"{unit} vs allowable [{lo:.{decimals}f}, {hi:.{decimals}f}] {unit}; "
                f"{reason[expected]} -> {expected}.",
            )
        )
    return rows


def insufficiency_rows() -> list[dict]:
    cases = [
        (
            "A 36 V supply is connected to a resistor of unknown resistance. "
            "Can the current be computed? Answer INSUFFICIENT or SUFFICIENT and "
            "identify the missing input.",
            "INSUFFICIENT",
            "The resistance is unknown. Ohm's law needs two of voltage, current "
            "and resistance, so the calculation cannot be completed.",
        ),
        (
            "A circuit carries 3 A through a resistor of unknown resistance. "
            "Can the voltage drop be computed? Answer INSUFFICIENT or "
            "SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The resistance is unknown. Ohm's law needs two of voltage, current "
            "and resistance, so the calculation cannot be completed.",
        ),
        (
            "A heater operates at an unknown current at 200 V. Can the electrical "
            "power be computed? Answer INSUFFICIENT or SUFFICIENT and identify "
            "the missing input.",
            "INSUFFICIENT",
            "The current is unknown. Electrical power = voltage x current needs "
            "both the voltage and the current, so the calculation cannot be "
            "completed.",
        ),
        (
            "A cart accelerates at 4.0 m/s^2 but its mass is unknown. Can the net "
            "force be computed? Answer INSUFFICIENT or SUFFICIENT and identify "
            "the missing input.",
            "INSUFFICIENT",
            "The mass is unknown. Net force = mass x acceleration needs both the "
            "mass and the acceleration, so the calculation cannot be completed.",
        ),
        (
            "A net force of 360 N acts on an object of unknown mass. Can the "
            "acceleration be computed? Answer INSUFFICIENT or SUFFICIENT and "
            "identify the missing input.",
            "INSUFFICIENT",
            "The mass is unknown. Acceleration = net force / mass needs both the "
            "net force and the mass, so the calculation cannot be completed.",
        ),
        (
            "A piston area is 0.006 m^2 but the applied force is unknown. Can the "
            "pressure be computed? Answer INSUFFICIENT or SUFFICIENT and identify "
            "the missing input.",
            "INSUFFICIENT",
            "The applied force (load) is unknown. Pressure = force / area needs "
            "both the force and the area, so the calculation cannot be completed.",
        ),
        (
            "A wall has thermal conductivity 0.4 W/(m.K), area 10 m^2, and "
            "temperature difference 25 K, but its thickness is unknown. Can the "
            "heat transfer rate be computed? Answer INSUFFICIENT or SUFFICIENT "
            "and identify the missing input.",
            "INSUFFICIENT",
            "The wall thickness is unknown. Heat conduction = k x A x dT / L "
            "needs conductivity, area, temperature difference and thickness, so "
            "the calculation cannot be completed.",
        ),
        (
            "Fluid flows at 2.0 m/s through a pipe of unknown cross-sectional "
            "area. Can the volumetric flow rate be computed? Answer INSUFFICIENT "
            "or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The cross-sectional area is unknown. Volumetric flow = area x "
            "velocity needs both the area and the velocity, so the calculation "
            "cannot be completed.",
        ),
    ]
    return [_qa(prompt, f"{label}\n{explanation}") for prompt, label, explanation in cases]


def traceability_rows() -> list[dict]:
    cases = [
        (
            "A quality release record includes a valid, current traceable "
            "calibration ID and all checks pass. Should the disposition be "
            "RELEASE or HOLD?",
            "RELEASE",
            "A valid, current traceable calibration ID is present and all checks "
            "pass. Disposition: RELEASE.",
        ),
        (
            "A batch inspection report includes a current, valid traceable "
            "calibration ID and all checks pass. Should the disposition be "
            "RELEASE or HOLD?",
            "RELEASE",
            "A valid, current traceable calibration ID is present and all checks "
            "pass. Disposition: RELEASE.",
        ),
        (
            "A release measurement cites a calibration record that lapsed two "
            "weeks ago. Should the disposition be RELEASE or HOLD?",
            "HOLD",
            "Lapsed calibration is not valid traceable evidence for release. "
            "Disposition: HOLD.",
        ),
        (
            "An inspection release packet has no traceable calibration "
            "certificate and no release evidence. Should the disposition be "
            "RELEASE or HOLD?",
            "HOLD",
            "The mandatory traceable calibration ID is missing, so release is "
            "blocked. Disposition: HOLD.",
        ),
    ]
    return [_qa(prompt, f"{label}\n{explanation}") for prompt, label, explanation in cases]


NOTES: dict[str, str] = {
    "ohms_law_electrical_power.txt": """Ohm's law and electrical power

Ohm's law: V = I * R, I = V / R, R = V / I, where V is voltage (V), I is
current (A), and R is resistance (ohm). Electrical power: P = V * I in watts.
Rearranged: I = P / V, V = P / I. Unit conversions: 1 kohm = 1000 ohm,
1 kW = 1000 W, 1 mA = 0.001 A.

Newton's second law: F = m * a, a = F / m, m = F / a. Force in newtons,
mass in kilograms, acceleration in m/s^2.

Pressure: p = F / A in Pa (N/m^2). 1 kPa = 1000 Pa.
Heat conduction: Q = k * A * dT / L in W, k in W/(m.K), A in m^2,
dT in K, L in m.
Volumetric flow: Q = A * v. Moment: M = F * d in N.m.
Density: rho = m / V in kg/m^3. Spring energy: E = 0.5 * k * x^2 in J.
1 mJ = 0.001 J.
""",
    "calibration_release_evidence_v4.txt": """Calibration traceability release rule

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
        ohm_law_rows()
        + electrical_power_rows()
        + newton_rows()
        + pressure_rows()
        + thermal_conduction_rows()
        + volumetric_flow_rows()
        + moment_rows()
        + density_rows()
        + spring_energy_rows()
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
    print(f"wrote {len(rows)} rows to {OUT_DIR}")


if __name__ == "__main__":
    main()
