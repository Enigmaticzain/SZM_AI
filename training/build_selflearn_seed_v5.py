"""Build an additive curated seed inbox (v5) for self-learning.

This writes a fifth inbox directory and never modifies v1-v4 seeds, nor the
held-out acceptance benchmarks v1, v2, v3 (whose prompts are never ingested
into training data). Drills use fresh numbers and phrasing distinct from the
benchmarks.

Focus:

- Drills for every new v5 deterministic calculator:
  Young's modulus, Reynolds number, RC time constant, cantilever deflection,
  Bernoulli pressure.
- Missing-input drills covering every new calculator family.
- Interval PASS / REVIEW / FAIL boundary drills with fresh numbers.
- Traceability RELEASE / HOLD drills.

Every row is verified against the deterministic SZM AI parts by
``training/tests/test_seed_v5.py``, so a seed drill can never teach a wrong
disposition or calculation.

Additive guarantee: prior inboxes and the held-out acceptance benchmarks are
never modified.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in __import__("sys").path:
    __import__("sys").path.insert(0, str(REPO_ROOT))

from szm_ai.units import format_number

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "selflearn_seed_inbox_v5"
OUT = OUT_DIR / "engineering_qa_seed_v5.jsonl"
INPUT_LABEL = "Curated SZM engineering seed drill v5"


def _fmt(value: float) -> str:
    return format_number(value)


def _qa(instruction: str, output: str) -> dict:
    return {"instruction": instruction, "input": INPUT_LABEL, "output": output}


def youngs_modulus_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (stress, stress_unit, strain, unit, answer)
        (250, "MPa", 0.00125, "GPa", 200.0),
        (150, "MPa", 0.00075, "GPa", 200.0),
        (400, "MPa", 0.002, "GPa", 200.0),
        (70, "GPa", 0.0014, "GPa", 50.0),
        (210, "GPa", 0.00105, "GPa", 200.0),
    ]
    for stress, stress_unit, strain, unit, answer in cases:
        prompt = (
            f"A specimen has stress {_fmt(stress)} {stress_unit} and strain {_fmt(strain)}. "
            f"What is Young's modulus in {unit}?"
        )
        result = stress * (1e6 if stress_unit == "MPa" else 1e9 if stress_unit == "GPa" else 1e3 if stress_unit == "kPa" else 1.0) / strain
        if unit == "GPa":
            result /= 1e9
        elif unit == "MPa":
            result /= 1e6
        elif unit == "kPa":
            result /= 1e3
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Young's modulus = stress / strain = {_fmt(stress)} {stress_unit} / "
                f"{_fmt(strain)} = {_fmt(result)} {unit}.",
            )
        )
    return rows


def reynolds_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (density, velocity, diameter, viscosity, answer)
        (1000, 2, 0.05, 0.001, 100000.0),
        (800, 1.5, 0.1, 0.002, 60000.0),
        (1200, 3, 0.02, 0.0015, 48000.0),
        (950, 2.5, 0.08, 0.001, 190000.0),
        (1000, 0.5, 0.3, 0.001, 150000.0),
    ]
    for rho, v, d, mu, answer in cases:
        prompt = (
            f"Fluid with density {_fmt(rho)} kg/m^3 flows at {_fmt(v)} m/s through a pipe "
            f"of diameter {_fmt(d)} m with viscosity {_fmt(mu)} Pa.s. "
            f"What is the Reynolds number?"
        )
        result = rho * v * d / mu
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)}\n"
                f"Reynolds number = rho x v x D / mu = {_fmt(rho)} x {_fmt(v)} x {_fmt(d)} / "
                f"{_fmt(mu)} = {_fmt(result)}.",
            )
        )
    return rows


def rc_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (resistance, resistance_unit, capacitance, capacitance_unit, unit, answer)
        (15, "kohm", 220, "uF", "ms", 3300.0),
        (2.2, "kohm", 470, "uF", "ms", 1034.0),
        (100, "ohm", 10, "uF", "ms", 1.0),
        (3.3, "kohm", 330, "uF", "ms", 1089.0),
        (47, "ohm", 1000, "uF", "ms", 47.0),
    ]
    for r_val, r_unit, c_val, c_unit, unit, answer in cases:
        prompt = (
            f"An RC circuit has resistance {_fmt(r_val)} {r_unit} and capacitance "
            f"{_fmt(c_val)} {c_unit}. What is the time constant in {unit}?"
        )
        result = r_val * (1000.0 if r_unit == "kohm" else 1.0) * c_val * (1e-6 if c_unit == "uF" else 1e-3 if c_unit == "mF" else 1.0)
        if unit == "ms":
            result *= 1000.0
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"RC time constant = R x C = {_fmt(r_val)} {r_unit} x {_fmt(c_val)} {c_unit} = "
                f"{_fmt(result)} {unit}.",
            )
        )
    return rows


def cantilever_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (force, length, youngs, youngs_unit, inertia, inertia_unit, unit, answer)
        (500, 2, 200, "GPa", 4e-6, "m^4", "mm", 1.666667),
        (300, 1.5, 70, "GPa", 2e-6, "m^4", "mm", 3.446429),
        (800, 1, 210, "GPa", 5e-6, "m^4", "mm", 0.507937),
        (200, 3, 100, "GPa", 1e-5, "m^4", "mm", 0.162),
    ]
    for force, length, youngs, y_unit, inertia, i_unit, unit, answer in cases:
        prompt = (
            f"A cantilever beam: force {_fmt(force)} N, length {_fmt(length)} m, "
            f"Young's modulus {_fmt(youngs)} {y_unit}, moment of inertia {_fmt(inertia)} {i_unit}. "
            f"What is the deflection in {unit}?"
        )
        e_val = youngs * (1e9 if y_unit == "GPa" else 1e6 if y_unit == "MPa" else 1.0)
        i_val = inertia * (1e-12 if i_unit == "mm^4" else 1e-8 if i_unit == "cm^4" else 1.0)
        result = force * length**3 / (3.0 * e_val * i_val)
        if unit == "mm":
            result *= 1000.0
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Cantilever deflection = F x L^3 / (3 x E x I) = {_fmt(result)} {unit}.",
            )
        )
    return rows


def bernoulli_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (p1, p1_unit, rho, v1, v2, h1, h2, unit, answer)
        (150, "kPa", 950, 2, 4, 5, 3, "kPa", 156.855),
        (200, "kPa", 1000, 5, 3, 10, 10, "kPa", 208.0),
        (120, "kPa", 1050, 1.5, 3.5, 6, 4, "kPa", 114.4575),
    ]
    for p1, p1_unit, rho, v1, v2, h1, h2, unit, answer in cases:
        prompt = (
            f"Bernoulli: P1={_fmt(p1)} {p1_unit}, rho={_fmt(rho)} kg/m^3, v1={_fmt(v1)} m/s, "
            f"v2={_fmt(v2)} m/s, h1={_fmt(h1)} m, h2={_fmt(h2)} m. What is P2 in {unit}?"
        )
        g = 9.81
        p1_val = p1 * (1000.0 if p1_unit == "kPa" else 1e5 if p1_unit == "bar" else 1.0)
        result = (
            p1_val
            + 0.5 * rho * (v1 * v1 - v2 * v2)
            + rho * g * (h1 - h2)
        )
        if unit == "kPa":
            result /= 1000.0
        elif unit == "bar":
            result /= 1e5
        rows.append(
            _qa(
                prompt,
                f"{_fmt(result)} {unit}\n"
                f"Bernoulli pressure P2 = P1 + 0.5 x rho x (v1^2 - v2^2) + rho x g x (h1 - h2) "
                f"= {_fmt(result)} {unit}.",
            )
        )
    return rows


def interval_rows() -> list[dict]:
    rows: list[dict] = []
    cases = [
        # (lo, hi, meas, unc, unit, decimals, expected)
        (18.000, 18.240, 18.120, 0.060, "mm", 3, "PASS"),
        (45.000, 45.360, 45.350, 0.040, "mm", 3, "REVIEW"),
        (3.000, 3.060, 2.800, 0.010, "mm", 3, "FAIL"),
        (2.000, 2.016, 2.008, 0.004, "cm", 3, "PASS"),
        (0.05400, 0.05420, 0.05435, 0.00002, "m", 5, "FAIL"),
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
            "A specimen has stress 150 MPa but unknown strain. Can Young's modulus "
            "be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The strain is unknown. Young's modulus = stress / strain needs both the "
            "stress and the strain, so the calculation cannot be completed.",
        ),
        (
            "Fluid with density 800 kg/m^3 flows at 1.5 m/s through a pipe of "
            "diameter 0.1 m, but viscosity is unknown. Can the Reynolds number be "
            "computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The dynamic viscosity is unknown. Reynolds number = rho x v x D / mu "
            "needs density, velocity, diameter and viscosity, so the calculation "
            "cannot be completed.",
        ),
        (
            "An RC circuit has resistance 1 kohm but unknown capacitance. Can the "
            "time constant be computed? Answer INSUFFICIENT or SUFFICIENT and "
            "identify the missing input.",
            "INSUFFICIENT",
            "The capacitance is unknown. RC time constant = R x C needs both "
            "resistance and capacitance, so the calculation cannot be completed.",
        ),
        (
            "A cantilever beam has force 300 N and length 1.5 m, but its moment of "
            "inertia is unknown. Can the deflection be computed? Answer INSUFFICIENT "
            "or SUFFICIENT and identify the missing input.",
            "INSUFFICIENT",
            "The moment of inertia is unknown. Cantilever deflection = F x L^3 / "
            "(3 x E x I) needs force, length, Young's modulus and moment of inertia, "
            "so the calculation cannot be completed.",
        ),
        (
            "Bernoulli equation has P1=150 kPa and rho=950 kg/m^3, but the velocities "
            "are unknown. Can P2 be computed? Answer INSUFFICIENT or SUFFICIENT and "
            "identify the missing input.",
            "INSUFFICIENT",
            "The flow velocities are unknown. Bernoulli equation needs pressure, "
            "density, velocities and heights, so the calculation cannot be completed.",
        ),
    ]
    return [_qa(prompt, f"{label}\n{explanation}") for prompt, label, explanation in cases]


def traceability_rows() -> list[dict]:
    cases = [
        (
            "A production release record includes a valid, current traceable "
            "calibration ID and every check passed. Should the disposition be "
            "RELEASE or HOLD?",
            "RELEASE",
            "A valid, current traceable calibration ID is present and all checks "
            "pass. Disposition: RELEASE.",
        ),
        (
            "A manufacturing test report references a current, valid traceable "
            "calibration ID and every check passed. Should the disposition be "
            "RELEASE or HOLD?",
            "RELEASE",
            "A valid, current traceable calibration ID is present and all checks "
            "pass. Disposition: RELEASE.",
        ),
        (
            "A release measurement cites a calibration record that lapsed three "
            "weeks ago. Should the disposition be RELEASE or HOLD?",
            "HOLD",
            "Lapsed calibration is not valid traceable evidence for release. "
            "Disposition: HOLD.",
        ),
        (
            "A quality release packet has no traceable calibration certificate and "
            "no release evidence. Should the disposition be RELEASE or HOLD?",
            "HOLD",
            "The mandatory traceable calibration ID is missing, so release is "
            "blocked. Disposition: HOLD.",
        ),
    ]
    return [_qa(prompt, f"{label}\n{explanation}") for prompt, label, explanation in cases]


def build_rows() -> list[dict]:
    return (
        youngs_modulus_rows()
        + reynolds_rows()
        + rc_rows()
        + cantilever_rows()
        + bernoulli_rows()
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
