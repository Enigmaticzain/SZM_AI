"""Build a large grounded seed inbox (v6) for the 4-hour training round.

Why this exists
---------------
The v1-v5 inboxes contain 337 curated records.  Two epochs over 337 records
takes ~13 minutes on a T4, so a multi-hour round on that corpus would only
overfit.  This builder synthesises thousands of fresh, randomised drills and
labels each one with the deterministic SZM AI core itself
(``szm_ai.assembly.assemble().answer_text``), so:

- every label is the exact ``FINAL:`` answer the deterministic parts produce;
- dispositions (PASS / REVIEW / FAIL / RELEASE / HOLD / INSUFFICIENT) come
  from the inspection rules, never from a heuristic;
- prompts held out in acceptance benchmarks v1-v3 are excluded verbatim;
- generation is fully deterministic for a fixed seed.

Additive guarantee: prior inboxes and the held-out benchmarks are never
modified.
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path
from typing import Callable, Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from szm_ai.assembly import assemble
from szm_ai.units import format_number

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "selflearn_seed_inbox_v6"
OUT = OUT_DIR / "engineering_qa_seed_v6.jsonl"
INPUT_LABEL = "Curated SZM engineering seed drill v6"
DEFAULT_SEED = 3407
TARGET_TOTAL = 4000

BENCHMARKS = (
    HERE / "acceptance_benchmark_v1.json",
    HERE / "acceptance_benchmark_v2.json",
    HERE / "acceptance_benchmark_v3.json",
)


def _n(value: float, places: int = 4) -> str:
    """Compact human number for prompt text (no trailing zeros)."""
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _benchmark_prompts() -> set[str]:
    seen: set[str] = set()
    for path in BENCHMARKS:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            for case in data.get("cases", []):
                prompt = str(case.get("prompt", "")).strip()
                if prompt:
                    seen.add(prompt)
    return seen


# ---------------------------------------------------------------------------
# Candidate prompt generators.  Each returns a prompt string; the deterministic
# core decides the answer and the family filter decides whether it counts.
# ---------------------------------------------------------------------------

def g_energy(rng: random.Random) -> str:
    p = rng.choice([60, 80, 120, 150, 180, 200, 240, 300, 360, 480, 600, 750])
    t = rng.choice([5, 8, 10, 12, 15, 20, 25, 30, 40, 45, 50, 60, 90, 120, 240])
    return f"A lab heater draws {p} W for {t} min. How much energy is consumed in Wh?"


def g_clearance(rng: random.Random) -> str:
    bore = round(rng.uniform(10, 120), 2)
    pin = round(bore - rng.uniform(0.05, 0.9), 2)
    return (
        f"A bore measures {_n(bore)} mm and the mating pin measures {_n(pin)} mm. "
        "What is the diametral clearance in mm?"
    )


def g_thermal(rng: random.Random) -> str:
    p = rng.choice([5, 8, 10, 12, 15, 18, 20, 25, 30, 40, 50, 60, 80, 100])
    r = rng.choice([0.5, 0.8, 1.0, 1.2, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0])
    return (
        f"A component dissipates {_n(p)} W through a thermal resistance of {_n(r)} K/W. "
        "What is the temperature rise in K?"
    )


def g_sampling(rng: random.Random) -> str:
    ms = rng.randint(2, 400)
    return f"A sensor logger samples every {ms} ms. What is the Nyquist frequency in Hz?"


def g_force_balance(rng: random.Random) -> str:
    f = rng.randrange(100, 5000, 10)
    return (
        f"A {f} N load is placed at the center of a weightless simply supported beam. "
        "What is the reaction force at each support in N?"
    )


def g_mass_flow(rng: random.Random) -> str:
    rho = rng.choice([800, 850, 900, 1000, 1020, 1200, 1250, 1500])
    q = rng.choice([0.005, 0.008, 0.01, 0.012, 0.015, 0.02, 0.025, 0.03, 0.04, 0.05, 0.06])
    return (
        f"A fluid of density {rho} kg/m^3 flows at {_n(q)} m^3/s. "
        "What is the mass flow rate in kg/s?"
    )


def g_stiffness(rng: random.Random) -> str:
    k = rng.choice([200, 400, 500, 800, 1000, 1500, 2000, 2500, 4000, 5000, 8000, 10000])
    x = rng.choice([0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0])
    return (
        f"A beam deflects {_n(x)} mm under a load of {_n(k)} N. "
        "What is the stiffness in N/m?"
    )


def g_shaft_power(rng: random.Random) -> str:
    torque = rng.choice([5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 75, 100])
    rpm = rng.choice([120, 300, 600, 900, 1200, 1500, 1800, 2400, 3000, 3600])
    return (
        f"A shaft transmits a torque of {torque} N.m at {rpm} rpm. "
        "What is the shaft power in W?"
    )


def g_axial_stress(rng: random.Random) -> str:
    force = rng.choice([500, 1000, 1500, 2000, 2500, 3000, 4000, 5000, 6000, 8000, 10000, 12000])
    area = rng.choice([10, 20, 25, 40, 50, 80, 100, 120, 150, 200, 250, 300, 400, 500])
    return (
        f"A rod of cross-sectional area {area} mm^2 carries an axial force of {force} N. "
        "What is the axial stress in MPa?"
    )


def g_worst_case_stack(rng: random.Random) -> str:
    t1 = round(rng.uniform(4, 40), 2)
    t2 = round(rng.uniform(4, 40), 2)
    tol1 = round(rng.uniform(0.02, 0.3), 2)
    tol2 = round(rng.uniform(0.02, 0.3), 2)
    mode = rng.choice(["maximum", "minimum"])
    return (
        f"Two stacked parts have thicknesses {t1:.2f} mm +/- {tol1:.2f} mm and "
        f"{t2:.2f} mm +/- {tol2:.2f} mm. What is the worst-case {mode} stack height in mm?"
    )


def g_ohms_voltage(rng: random.Random) -> str:
    r = rng.choice([10, 12, 15, 20, 22, 27, 33, 47, 50, 60, 68, 100, 120, 150, 220, 330, 470, 1000])
    i = rng.choice([0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.75, 1.0, 1.5, 2.0])
    return f"A {r} ohm resistor carries a current of {_n(i)} A. What is the voltage drop in V?"


def g_ohms_current(rng: random.Random) -> str:
    v = rng.choice([5, 9, 12, 24, 36, 48, 60, 72, 96, 110, 120, 240])
    r = rng.choice([2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 24, 30, 40, 50, 60, 100, 120])
    return f"A {v} V supply is connected across a {r} ohm resistor. What current flows in A?"


def g_ohms_resistance(rng: random.Random) -> str:
    v = rng.choice([5, 9, 12, 24, 36, 48, 60, 72, 96, 110, 120, 240])
    i = rng.choice([0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0])
    return f"A {_n(v)} V source drives {_n(i)} A through a resistor. What is the resistance in ohm?"


def g_electrical_power(rng: random.Random) -> str:
    v = rng.choice([12, 24, 48, 110, 120, 220, 230, 240, 400, 480])
    i = rng.choice([0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 15, 20])
    return f"A heater draws {_n(i)} A at {_n(v)} V. What is the electrical power in W?"


def g_newton_force(rng: random.Random) -> str:
    m = rng.choice([2, 3, 4, 5, 6, 8, 10, 12, 15, 18, 20, 24, 25, 30, 40, 50, 60, 80, 100])
    a = rng.choice([0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0])
    return f"A {_n(m)} kg cart accelerates at {_n(a)} m/s^2. What net force is required in N?"


def g_newton_acceleration(rng: random.Random) -> str:
    m = rng.choice([2, 4, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100])
    a = rng.choice([0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0])
    f = round(m * a * rng.choice([1.0, 1.5, 2.0]), 2)
    return f"A {_n(f)} N net force acts on a {_n(m)} kg mass. What is the acceleration in m/s^2?"


def g_pressure(rng: random.Random) -> str:
    f = rng.choice([50, 100, 150, 200, 250, 300, 400, 500, 600, 800, 900, 1000, 1200, 1500, 2000])
    a = rng.choice([0.002, 0.003, 0.004, 0.005, 0.006, 0.008, 0.01, 0.012, 0.015, 0.02, 0.025, 0.03, 0.04, 0.05])
    return (
        f"A {_n(f)} N force acts on a piston area of {_n(a)} m^2. "
        "What is the pressure in kPa?"
    )


def g_thermal_conduction(rng: random.Random) -> str:
    k = rng.choice([0.04, 0.1, 0.2, 0.4, 0.5, 0.8, 1.0, 1.2, 1.5, 2.0, 5.0, 10.0, 15.0, 20.0, 50.0])
    area = rng.choice([0.5, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25])
    dt = rng.choice([5, 10, 12, 15, 18, 20, 25, 30, 35, 40, 50, 60, 80, 100])
    l = rng.choice([0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.1, 0.12, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5])
    return (
        f"A wall of thickness {_n(l)} m and area {_n(area)} m^2 has thermal conductivity "
        f"{_n(k)} W/(m.K). The temperature difference is {_n(dt)} K. "
        "What is the heat transfer rate in W?"
    )


def g_volumetric_flow(rng: random.Random) -> str:
    area = rng.choice([0.0005, 0.001, 0.0015, 0.002, 0.0025, 0.003, 0.004, 0.005, 0.006, 0.008, 0.01, 0.015, 0.02])
    v = rng.choice([0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.2, 1.5, 2.0, 2.4, 2.5, 3.0, 4.0])
    return (
        f"Water flows through a pipe of cross-sectional area {_n(area)} m^2 at {_n(v)} m/s. "
        "What is the volumetric flow rate in L/s?"
    )


def g_moment(rng: random.Random) -> str:
    f = rng.choice([10, 15, 20, 25, 30, 40, 45, 50, 60, 75, 80, 100, 120, 150, 200])
    arm = rng.choice([0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.75, 0.8, 1.0, 1.2, 1.5, 2.0])
    return f"A {_n(f)} N force is applied at a lever arm of {_n(arm)} m. What is the moment in N.m?"


def g_density(rng: random.Random) -> str:
    mass = rng.choice([0.5, 0.8, 1.0, 1.2, 1.5, 2.0, 2.4, 2.7, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0])
    vol = rng.choice([0.0005, 0.0008, 0.001, 0.0012, 0.0015, 0.002, 0.0025, 0.003, 0.004, 0.005, 0.008, 0.01])
    return f"A block has mass {_n(mass)} kg and volume {_n(vol)} m^3. What is its density in kg/m^3?"


def g_spring_energy(rng: random.Random) -> str:
    k = rng.choice([50, 80, 100, 120, 150, 180, 200, 250, 300, 400, 500, 600, 800, 1000])
    x = rng.choice([0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.1, 0.12, 0.15, 0.2])
    return f"A spring of stiffness {_n(k)} N/m is compressed {_n(x)} m. How much energy is stored in J?"


def g_youngs_modulus(rng: random.Random) -> str:
    strain = rng.choice([0.0005, 0.00075, 0.0008, 0.001, 0.0012, 0.00125, 0.0015, 0.0016, 0.002, 0.0025, 0.003])
    e_gpa = rng.choice([50, 70, 100, 120, 150, 160, 190, 200, 210, 220, 250, 300, 400])
    stress_mpa = round(e_gpa * 1000 * strain, 2)
    if rng.random() < 0.5:
        return (
            f"A steel rod has stress {_n(stress_mpa)} MPa and strain {_n(strain)}. "
            "What is Young's modulus in GPa?"
        )
    return (
        f"A specimen has stress {_n(stress_mpa)} MPa and strain {_n(strain)}. "
        "What is Young's modulus in GPa?"
    )


def g_reynolds_number(rng: random.Random) -> str:
    rho = rng.choice([800, 850, 900, 1000, 1020, 1200, 1250, 1500])
    v = rng.choice([0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0])
    d = rng.choice([0.02, 0.025, 0.03, 0.04, 0.05, 0.06, 0.075, 0.08, 0.1, 0.12, 0.15, 0.2])
    mu = rng.choice([0.0005, 0.0008, 0.001, 0.0012, 0.0015, 0.002, 0.0025, 0.003, 0.004, 0.005, 0.01])
    return (
        f"Water flows through a pipe: density {rho} kg/m^3, velocity {_n(v)} m/s, "
        f"diameter {_n(d)} m, viscosity {_n(mu)} Pa.s. What is the Reynolds number?"
    )


def g_rc_time_constant(rng: random.Random) -> str:
    r = rng.choice([1, 2, 4.7, 10, 15, 22, 47, 100, 120, 150, 220, 330, 470, 1000])
    c = rng.choice([0.1, 0.22, 0.47, 1, 2.2, 4.7, 10, 22, 47, 100])
    unit = rng.choice(["kohm", "ohm"])
    r_value = _n(r * 1000) if unit == "ohm" else _n(r)
    return (
        f"An RC circuit has resistance {r_value} {unit} and capacitance {_n(c)} uF. "
        "What is the time constant in ms?"
    )


def g_cantilever_deflection(rng: random.Random) -> str:
    f = rng.choice([100, 150, 200, 250, 300, 400, 500, 600, 750, 800, 1000, 1200, 1500, 2000])
    l = rng.choice([0.5, 0.8, 1.0, 1.2, 1.5, 2.0, 2.5, 3.0])
    e_gpa = rng.choice([50, 70, 100, 150, 200, 210])
    i_exp = rng.choice([-6, -6, -6, -5, -5, -4])
    i_mant = rng.choice([1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0])
    return (
        f"A cantilever beam: force {_n(f)} N, length {_n(l)} m, Young's modulus {e_gpa} GPa, "
        f"moment of inertia {_n(i_mant)}e{i_exp} m^4. What is the deflection in mm?"
    )


def g_bernoulli_pressure(rng: random.Random) -> str:
    p1 = rng.choice([100, 150, 200, 250, 300, 400, 500])
    rho = rng.choice([800, 850, 900, 1000, 1200])
    v1 = rng.choice([1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0])
    v2 = rng.choice([2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0])
    h1 = rng.choice([0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0])
    h2 = rng.choice([0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0])
    return (
        f"Bernoulli: P1={_n(p1)} kPa, rho={rho} kg/m^3, v1={_n(v1)} m/s, v2={_n(v2)} m/s, "
        f"h1={_n(h1)} m, h2={_n(h2)} m. What is P2 in kPa?"
    )


def _interval_prompt(lo: float, hi: float, meas: float, unc: float, unit: str = "mm") -> str:
    return (
        f"Allowable dimensional range is {_n(lo)} {unit} to {_n(hi)} {unit}. "
        f"Measurement is {_n(meas)} {unit} with uncertainty +/-{_n(unc)} {unit}. "
        "Rule: PASS if the uncertainty interval is fully inside the allowable range, "
        "FAIL if disjoint, otherwise REVIEW. What is the disposition? Answer PASS, FAIL, or REVIEW."
    )


def g_interval(target: str) -> Callable[[random.Random], str]:
    def gen(rng: random.Random) -> str:
        lo = round(rng.uniform(4, 60), 2)
        width = rng.choice([0.08, 0.1, 0.12, 0.15, 0.2, 0.25, 0.3, 0.4])
        hi = round(lo + width, 2)
        unit = rng.choice(["mm", "mm", "mm", "cm"])
        if target == "PASS":
            unc = round(rng.uniform(0.002, width / 2 - 0.005), 3)
            centre = (lo + hi) / 2
            slack = width / 2 - unc - 0.001
            meas = round(centre + rng.uniform(-slack, slack), 3) if slack > 0 else round(centre, 3)
        elif target == "REVIEW":
            unc = round(rng.uniform(0.01, max(0.012, width / 2)), 3)
            # straddle the upper boundary so the interval overlaps but is not contained
            meas = round(hi - rng.uniform(-0.6 * unc, 0.6 * unc), 3)
        else:  # FAIL: disjoint, above the allowable range
            unc = round(rng.uniform(0.005, max(0.006, width / 3)), 3)
            meas = round(hi + unc + rng.uniform(0.05, 4.0), 3)
        return _interval_prompt(lo, hi, meas, unc, unit)
    return gen


def g_traceability_release(rng: random.Random) -> str:
    subjects = [
        "A production release record",
        "A manufacturing test report",
        "An inspection packet",
        "A quality release record",
        "A dimensional inspection packet",
        "A calibration release file",
        "A final inspection record",
        "A component release file",
    ]
    openers = ["includes", "references", "contains", "cites", "provides", "carries"]
    closers = [
        "every check passed",
        "all checks pass",
        "every dimensional check passed",
        "all inspection checks pass",
    ]
    return (
        f"{rng.choice(subjects)} {rng.choice(openers)} a valid, current traceable "
        f"calibration ID and {rng.choice(closers)}. Should the disposition be RELEASE or HOLD?"
    )


def g_traceability_hold(rng: random.Random) -> str:
    options = [
        "A release measurement cites a calibration record that lapsed {n} weeks ago. Should the disposition be RELEASE or HOLD?",
        "A release record references a calibration certificate that expired {n} months ago. Should the disposition be RELEASE or HOLD?",
        "A dimensional inspection measurement lacks the required traceable calibration ID for release. Should the disposition be RELEASE or HOLD?",
        "A quality release packet has no traceable calibration certificate and no release evidence. Should the disposition be RELEASE or HOLD?",
        "A final inspection file is missing the mandatory traceable calibration ID and holds no release evidence. Should the disposition be RELEASE or HOLD?",
        "A production release record cites an invalid calibration certificate. Should the disposition be RELEASE or HOLD?",
        "A release packet mentions a stale calibration record. Should the disposition be RELEASE or HOLD?",
        "A manufacturing release file has no valid, current traceable calibration ID present. Should the disposition be RELEASE or HOLD?",
    ]
    return rng.choice(options).format(n=rng.randint(1, 9))


def g_insufficient(family: str) -> Callable[[random.Random], str]:
    def gen(rng: random.Random) -> str:
        n1 = rng.randrange(50, 2000, 10)
        n2 = rng.choice([0.2, 0.5, 0.8, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12, 15, 20])
        n3 = rng.choice([0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.5, 5.0, 10.0])
        n4 = rng.choice([2, 4, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50])
        n5 = rng.choice([0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0])
        bodies = {
            "stiffness": f"A beam deflects {_n(n5)} mm under an unknown applied load.",
            "youngs": f"A steel specimen has stress {n1} MPa but unknown strain.",
            "reynolds": (
                f"Water flows with density 1000 kg/m^3, velocity {_n(n2)} m/s, "
                f"diameter {_n(n3)} m, but viscosity is unknown."
            ),
            "rc": f"An RC circuit has resistance {_n(n2)} kohm but unknown capacitance.",
            "cantilever": (
                f"A cantilever has force {n1} N and length {_n(n5)} m, "
                "but its moment of inertia is unknown."
            ),
            "bernoulli": (
                f"Bernoulli equation has P1={n1} kPa and rho=1000 kg/m^3, "
                "but the velocities are unknown."
            ),
            "ohms": f"A {n1} V supply is connected to a resistor of unknown resistance.",
            "conduction": (
                f"A wall has thermal conductivity {_n(n3)} W/(m.K), area {_n(n4)} m^2, "
                f"and temperature difference {_n(n5)} K, but its thickness is unknown."
            ),
            "energy": f"A heater draws {n1} W but the operating time is unknown.",
            "pressure": f"A force of {n1} N acts on a piston but its area is unknown.",
            "density": f"A block has mass {_n(n2)} kg but its volume is unknown.",
        }
        questions = {
            "stiffness": "Can the stiffness be computed?",
            "youngs": "Can Young's modulus be computed?",
            "reynolds": "Can the Reynolds number be computed?",
            "rc": "Can the time constant be computed?",
            "cantilever": "Can the deflection be computed?",
            "bernoulli": "Can P2 be computed?",
            "ohms": "Can the current be computed?",
            "conduction": "Can the heat transfer rate be computed?",
            "energy": "Can the energy consumed be computed?",
            "pressure": "Can the pressure be computed?",
            "density": "Can the density be computed?",
        }
        return (
            f"{bodies[family]} {questions[family]} "
            "Answer INSUFFICIENT or SUFFICIENT and identify the missing input."
        )
    return gen


# ---------------------------------------------------------------------------
# Family table: (name, generator, count, expected part, keyword required in
# explanation, optional exact final)
# ---------------------------------------------------------------------------

FAMILIES: list[tuple[str, Callable[[random.Random], str], int, str, str]] = [
    ("energy", g_energy, 220, "engineering", "energy"),
    ("clearance", g_clearance, 220, "engineering", "clearance"),
    ("thermal", g_thermal, 200, "engineering", "temperature rise"),
    ("sampling", g_sampling, 150, "engineering", "nyquist"),
    ("force_balance", g_force_balance, 200, "engineering", "at each support"),
    ("mass_flow", g_mass_flow, 200, "engineering", "mass flow"),
    ("stiffness", g_stiffness, 200, "engineering", "stiffness"),
    ("shaft_power", g_shaft_power, 200, "engineering", "shaft"),
    ("axial_stress", g_axial_stress, 200, "engineering", "stress"),
    ("worst_case_stack", g_worst_case_stack, 150, "engineering", "worst"),
    ("ohms_voltage", g_ohms_voltage, 200, "engineering", "voltage"),
    ("ohms_current", g_ohms_current, 200, "engineering", "current"),
    ("ohms_resistance", g_ohms_resistance, 150, "engineering", "resistance"),
    ("electrical_power", g_electrical_power, 200, "engineering", "electrical power"),
    ("newton_force", g_newton_force, 200, "engineering", "net force"),
    ("newton_acceleration", g_newton_acceleration, 180, "engineering", "acceleration"),
    ("pressure", g_pressure, 200, "engineering", "pressure"),
    ("thermal_conduction", g_thermal_conduction, 200, "engineering", "heat transfer"),
    ("volumetric_flow", g_volumetric_flow, 200, "engineering", "volumetric flow"),
    ("moment", g_moment, 180, "engineering", "moment"),
    ("density", g_density, 180, "engineering", "density"),
    ("spring_energy", g_spring_energy, 180, "engineering", "spring energy"),
    ("youngs_modulus", g_youngs_modulus, 180, "engineering", "young's modulus"),
    ("reynolds_number", g_reynolds_number, 180, "engineering", "reynolds"),
    ("rc_time_constant", g_rc_time_constant, 180, "engineering", "time constant"),
    ("cantilever_deflection", g_cantilever_deflection, 180, "engineering", "cantilever"),
    ("bernoulli_pressure", g_bernoulli_pressure, 180, "engineering", "bernoulli"),
    ("interval_pass", g_interval("PASS"), 150, "inspection", "disposition: pass"),
    ("interval_review", g_interval("REVIEW"), 150, "inspection", "disposition: review"),
    ("interval_fail", g_interval("FAIL"), 150, "inspection", "disposition: fail"),
    ("traceability_release", g_traceability_release, 120, "inspection", "disposition: release"),
    ("traceability_hold", g_traceability_hold, 180, "inspection", "disposition: hold"),
    ("insufficient_stiffness", g_insufficient("stiffness"), 60, "inspection", "unknown"),
    ("insufficient_youngs", g_insufficient("youngs"), 60, "inspection", "unknown"),
    ("insufficient_reynolds", g_insufficient("reynolds"), 60, "inspection", "unknown"),
    ("insufficient_rc", g_insufficient("rc"), 60, "inspection", "unknown"),
    ("insufficient_cantilever", g_insufficient("cantilever"), 60, "inspection", "unknown"),
    ("insufficient_bernoulli", g_insufficient("bernoulli"), 60, "inspection", "unknown"),
    ("insufficient_ohms", g_insufficient("ohms"), 60, "inspection", "unknown"),
    ("insufficient_conduction", g_insufficient("conduction"), 60, "inspection", "unknown"),
    ("insufficient_energy", g_insufficient("energy"), 60, "inspection", "unknown"),
    ("insufficient_pressure", g_insufficient("pressure"), 60, "inspection", "unknown"),
    ("insufficient_density", g_insufficient("density"), 60, "inspection", "unknown"),
]


def _expected_final(family: str) -> str | None:
    mapping = {
        "interval_pass": "PASS",
        "interval_review": "REVIEW",
        "interval_fail": "FAIL",
        "traceability_release": "RELEASE",
        "traceability_hold": "HOLD",
    }
    if family in mapping:
        return mapping[family]
    if family.startswith("insufficient_"):
        return "INSUFFICIENT"
    return None


def generate_rows(seed: int = DEFAULT_SEED, scale: float = 1.0) -> tuple[list[dict], list[dict]]:
    """Generate verified grounded rows; return (rows, rejects)."""
    ai = assemble()
    held_out = _benchmark_prompts()
    rng = random.Random(seed)
    rows: list[dict] = []
    rejects: list[dict] = []
    seen: set[str] = set()

    for name, gen, count, expected_part, keyword in FAMILIES:
        expected_final = _expected_final(name)
        wanted = max(1, int(round(count * scale)))
        accepted = 0
        attempts = 0
        while accepted < wanted and attempts < wanted * 30:
            attempts += 1
            prompt = " ".join(gen(rng).split())
            if prompt in held_out or prompt in seen:
                continue
            result = ai.answer(prompt)
            if result.part != expected_part:
                rejects.append({"family": name, "reason": f"routed to {result.part}", "prompt": prompt})
                continue
            if keyword not in result.explanation.lower():
                rejects.append({"family": name, "reason": "keyword mismatch", "prompt": prompt})
                continue
            if expected_final is not None and result.final != expected_final:
                rejects.append(
                    {"family": name, "reason": f"expected {expected_final} got {result.final}", "prompt": prompt}
                )
                continue
            rendered = result.render()
            if not rendered.upper().startswith("FINAL: ") or result.final is None:
                rejects.append({"family": name, "reason": "missing FINAL", "prompt": prompt})
                continue
            seen.add(prompt)
            rows.append(
                {
                    "instruction": prompt,
                    "input": INPUT_LABEL,
                    "output": rendered,
                    "metadata": {
                        "source": "selflearn_seed_v6",
                        "family": name,
                        "deterministic_part": result.part,
                        "deterministic_final": result.final,
                    },
                }
            )
            accepted += 1
        if accepted < wanted:
            rejects.append({"family": name, "reason": f"only {accepted}/{wanted} accepted"})

    return rows, rejects


def build(out_dir: Path = OUT_DIR, seed: int = DEFAULT_SEED, scale: float = 1.0) -> dict:
    rows, rejects = generate_rows(seed=seed, scale=scale)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "engineering_qa_seed_v6.jsonl"
    # Distribute metadata into sibling sidecar too, keeping the main jsonl in
    # the same instruction/input/output shape ingested by earlier rounds.
    with out_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(
                json.dumps(
                    {
                        "instruction": row["instruction"],
                        "input": row["input"],
                        "output": row["output"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    meta_path = out_dir / "seed_v6_metadata.jsonl"
    with meta_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row["metadata"], ensure_ascii=False) + "\n")
    return {
        "rows": len(rows),
        "rejects": len(rejects),
        "out": str(out_path),
        "seed": seed,
    }


if __name__ == "__main__":
    summary = build()
    print(json.dumps(summary, indent=2))
