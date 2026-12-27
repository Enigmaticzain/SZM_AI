"""Generate the expanded engineering evaluation suites (stdlib only).

Expected values are computed here with plain, independent arithmetic —
never by calling szm_ai — so the suite measures the system rather than
echoing it.  Cases are parametric (values, units and phrasings vary by
family); no case is a trivial re-wording of another with the same numbers.

Outputs (written next to this script):
- benchmark_expanded.json      main expanded suite (evaluation only)
- critical_release_suite.json  traceability guard subset, in the original
                               acceptance-benchmark format so the existing
                               CLI/scorer can run it unchanged
- blind_benchmark.json         held-out blind set (distinct seed); its
                               answers are for evaluation ONLY.  The
                               training/learning pipeline must never ingest
                               it — blind_prompt_hashes.json lets the
                               learning pipeline reject contamination by
                               prompt hash without reading blind answers.
- blind_prompt_hashes.json     SHA-256 of normalized blind prompts

Usage:  python3 evaluation/generate_expanded_benchmark.py
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fmt(value: float) -> str:
    if abs(value) < 1e-8:
        return "0"
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text if text not in ("-0", "") else "0"


def num(prompt_expected_value: float, unit: str) -> str:
    return f"{fmt(prompt_expected_value)} {unit}".strip()


class Builder:
    def __init__(self) -> None:
        self.cases: list[dict] = []

    def add(self, family, prompt, expected, expected_part="engineering",
            guard=False, critical=False, missing_terms=None) -> None:
        case = {
            "id": f"{family}-{len([c for c in self.cases if c['family'] == family]) + 1:03d}",
            "family": family,
            "prompt": prompt,
            "expected": expected,
            "expected_part": expected_part,
            "guard": guard,
        }
        if critical:
            case["critical"] = True
        if missing_terms:
            case["missing_terms"] = missing_terms
        self.cases.append(case)


def build(rng: random.Random, blind: bool = False) -> Builder:
    b = Builder()
    p = "blind." if blind else ""

    # --- energy ------------------------------------------------------------
    for _ in range(18):
        power = rng.choice([60, 90, 120, 150, 200, 240, 300, 450, 750, 1000, 1500])
        minutes = rng.choice([5, 10, 15, 20, 30, 40, 45, 50, 60, 90, 120])
        b.add(f"{p}energy",
              f"A device draws {power} W for {minutes} min. How much energy is consumed in Wh?",
              num(power * minutes / 60, "Wh"))
    for _ in range(6):
        kw = rng.choice([0.5, 1.5, 2.5, 4, 6])
        hours = rng.choice([1, 2, 3, 4, 8])
        b.add(f"{p}energy",
              f"A {kw:g} kW motor runs for {hours} h at constant load. What is the energy in kWh?",
              num(kw * hours, "kWh"))
    for _ in range(6):
        power = rng.choice([25, 40, 80, 125, 250])
        secs = rng.choice([8, 12, 20, 30, 60, 100])
        b.add(f"{p}energy",
              f"A sensor draws {power} W for {secs} s. How much energy is consumed in J?",
              num(power * secs, "J"))

    # --- clearance ---------------------------------------------------------
    for _ in range(15):
        pin = round(rng.uniform(5, 80), 2)
        gap = rng.choice([0.02, 0.05, 0.1, 0.15, 0.2, 0.24, 0.3, 0.5])
        bore = round(pin + gap, 2)
        b.add(f"{p}clearance",
              f"A bore measures {bore} mm and the mating pin measures {pin} mm. "
              "What is the diametral clearance in mm?",
              num(round(bore - pin, 6), "mm"))

    # --- thermal rise ------------------------------------------------------
    for _ in range(15):
        power = rng.choice([3, 5, 8, 10, 15, 18, 20, 25, 40, 60])
        rth = rng.choice([0.5, 1.2, 2.0, 2.5, 3.0, 4.5])
        b.add(f"{p}thermal_rise",
              f"A component dissipates {power:g} W through a thermal resistance of "
              f"{rth:g} K/W. What is the temperature rise in K?",
              num(power * rth, "K"))

    # --- nyquist -----------------------------------------------------------
    for _ in range(10):
        period_ms = rng.choice([1, 2, 4, 5, 8, 10, 20, 25, 40])
        b.add(f"{p}nyquist",
              f"A sensor logger samples every {period_ms:g} ms. What is the Nyquist frequency in Hz?",
              num(1000 / (2 * period_ms), "Hz"))

    # --- reaction ----------------------------------------------------------
    for _ in range(10):
        load = rng.choice([100, 250, 400, 600, 800, 1000, 1500, 2400])
        b.add(f"{p}reaction",
              f"A {load:g} N load is placed at the center of a weightless simply "
              "supported beam. What is the reaction force at each support in N?",
              num(load / 2, "N"))

    # --- mass flow ---------------------------------------------------------
    for _ in range(9):
        rho = rng.choice([700, 800, 850, 1000, 1200])
        q = rng.choice([0.005, 0.01, 0.015, 0.02, 0.03])
        b.add(f"{p}mass_flow",
              f"A fluid of density {rho} kg/m^3 flows at {q:g} m^3/s. "
              "What is the mass flow rate in kg/s?",
              num(rho * q, "kg/s"))
    for _ in range(6):
        rho = rng.choice([800, 1000, 1100])
        lmin = rng.choice([60, 120, 300, 600, 1200])
        b.add(f"{p}mass_flow",
              f"A fluid of density {rho} kg/m^3 flows at {lmin} L/min. "
              "What is the mass flow rate in kg/s?",
              num(rho * lmin / 60000, "kg/s"))

    # --- stiffness ---------------------------------------------------------
    for _ in range(20):
        force = rng.choice([5, 10, 20, 30, 40, 50, 80, 100, 200])
        defl = rng.choice([0.1, 0.2, 0.25, 0.4, 0.5, 0.8, 1.0, 2.0, 2.5, 4.0])
        b.add(f"{p}stiffness",
              f"A cantilever deflects {defl:g} mm under a {force:g} N load. "
              "What is the stiffness in N/mm?",
              num(force / defl, "N/mm"))

    # --- shaft power / torque (representation family) ----------------------
    spellings = ["N.m", "N·m", "N m", "Nm", "newton metres"]
    for i in range(25):
        torque = rng.choice([2, 5, 8, 10, 12, 15, 20, 25, 40, 60])
        omega = rng.choice([10, 25, 50, 80, 100, 120, 200, 314])
        spelling = spellings[i % len(spellings)]
        b.add(f"{p}shaft_power",
              f"A shaft transmits {torque:g} {spelling} of torque at {omega:g} rad/s. "
              "What is the shaft power in W?",
              num(torque * omega, "W"))
    for _ in range(10):
        power = rng.choice([500, 750, 1000, 1200, 2000, 3000])
        omega = rng.choice([25, 50, 100, 125, 200, 250])
        if power % omega:
            continue
        b.add(f"{p}shaft_torque",
              f"A motor delivers {power:g} W at {omega:g} rad/s. What is the torque in N.m?",
              num(power / omega, "N.m"))

    # --- stress / pressure -------------------------------------------------
    for _ in range(15):
        force_kn = rng.choice([5, 8, 10, 12, 15, 20, 24, 30])
        area = rng.choice([50, 100, 120, 150, 200, 250, 300, 400])
        b.add(f"{p}axial_stress",
              f"A {force_kn:g} kN axial load acts on a {area:g} mm^2 cross-section. "
              "What is the axial stress in MPa?",
              num(force_kn * 1000 / area, "MPa"))
    for _ in range(15):
        force = rng.choice([300, 450, 600, 750, 900, 1200, 2000])
        area = rng.choice([0.002, 0.003, 0.004, 0.005, 0.006, 0.01])
        b.add(f"{p}pressure",
              f"A {force:g} N force acts on a piston area of {area:g} m^2. "
              "What is the pressure in kPa?",
              num(force / area / 1000, "kPa"))

    # --- electrical ---------------------------------------------------------
    for _ in range(10):
        r = rng.choice([10, 47, 100, 150, 220, 330, 470, 1000])
        i = rng.choice([0.1, 0.2, 0.25, 0.4, 0.5, 1.0, 2.0])
        b.add(f"{p}ohms_law",
              f"A {r:g} ohm resistor carries a current of {i:g} A. What is the voltage drop in V?",
              num(r * i, "V"))
    for _ in range(10):
        v = rng.choice([12, 24, 48, 120, 230])
        r = rng.choice([4, 6, 12, 24, 48, 115])
        if v % r:
            continue
        b.add(f"{p}ohms_law",
              f"A {v:g} V supply is connected across a {r:g} ohm resistor. What current flows in A?",
              num(v / r, "A"))
    for _ in range(10):
        v = rng.choice([24, 48, 120, 240])
        i = rng.choice([0.5, 1, 2, 3, 4, 5])
        b.add(f"{p}ohms_law",
              f"A {v:g} V source drives {i:g} A through a resistor. What is the resistance in ohm?",
              num(v / i, "ohm"))
    for _ in range(10):
        v = rng.choice([12, 24, 120, 230, 240])
        i = rng.choice([0.5, 1, 2, 5, 10])
        b.add(f"{p}electrical_power",
              f"A heater draws {i:g} A at {v:g} V. What is the electrical power in W?",
              num(v * i, "W"))
    for _ in range(10):  # multi-step: electrical energy V*I*t
        v = rng.choice([24, 48, 120, 240])
        i = rng.choice([1, 2, 5, 10])
        mins = rng.choice([10, 15, 30, 60, 120])
        b.add(f"{p}multi_step",
              f"A heater draws {i:g} A at {v:g} V for {mins} min. How much energy is consumed in Wh?",
              num(v * i * mins / 60, "Wh"))

    # --- newton --------------------------------------------------------------
    for _ in range(8):
        m = rng.choice([2, 5, 12, 18, 25, 40])
        a = rng.choice([0.5, 2, 3.5, 4, 5, 9.8])
        b.add(f"{p}newton",
              f"A {m:g} kg cart accelerates at {a:g} m/s^2. What net force is required in N?",
              num(m * a, "N"))
    for _ in range(7):
        f = rng.choice([60, 120, 240, 300, 490])
        m = rng.choice([10, 20, 30, 50, 70])
        if f % m:
            continue
        b.add(f"{p}newton",
              f"A {f:g} N net force acts on a {m:g} kg mass. What is the acceleration in m/s^2?",
              num(f / m, "m/s^2"))

    # --- thermal conduction / flows / moment / density / spring ------------
    for _ in range(15):
        k = rng.choice([0.04, 0.4, 0.5, 1.0, 40, 50])
        area = rng.choice([2, 5, 10, 12, 20])
        dt = rng.choice([10, 20, 25, 30, 50])
        thick = rng.choice([0.05, 0.1, 0.15, 0.2, 0.4])
        b.add(f"{p}thermal_conduction",
              f"A wall of thickness {thick:g} m and area {area:g} m^2 has thermal "
              f"conductivity {k:g} W/(m.K). The temperature difference is {dt:g} K. "
              "What is the heat transfer rate in W?",
              num(k * area * dt / thick, "W"))
    for _ in range(15):
        area = rng.choice([0.001, 0.002, 0.0025, 0.003, 0.005])
        v = rng.choice([0.8, 1, 2, 2.4, 3, 5])
        b.add(f"{p}volumetric_flow",
              f"Water flows through a pipe of cross-sectional area {area:g} m^2 at "
              f"{v:g} m/s. What is the volumetric flow rate in L/s?",
              num(area * v * 1000, "L/s"))
    for _ in range(10):
        f = rng.choice([10, 25, 40, 50, 80, 100])
        d = rng.choice([0.2, 0.4, 0.5, 0.8, 1.0])
        b.add(f"{p}moment",
              f"A {f:g} N force is applied at a lever arm of {d:g} m. What is the moment in N.m?",
              num(f * d, "N.m"))
    for _ in range(10):
        m = rng.choice([0.5, 1.35, 2.7, 3.0, 7.85])
        vol = rng.choice([0.0005, 0.001, 0.002, 0.005])
        b.add(f"{p}density",
              f"A block has mass {m:g} kg and volume {vol:g} m^3. What is its density in kg/m^3?",
              num(m / vol, "kg/m^3"))
    for _ in range(10):
        k = rng.choice([50, 100, 150, 200, 500, 1000])
        x = rng.choice([0.02, 0.04, 0.05, 0.1, 0.2])
        b.add(f"{p}spring_energy",
              f"A spring of stiffness {k:g} N/m is compressed {x:g} m. How much energy is stored in J?",
              num(0.5 * k * x * x, "J"))

    # --- materials / fluids / controls / structural --------------------------
    for _ in range(10):
        stress = rng.choice([100, 150, 250, 300, 400])
        strain = rng.choice([0.0005, 0.001, 0.00125, 0.002, 0.0025])
        b.add(f"{p}youngs_modulus",
              f"A steel rod has stress {stress:g} MPa and strain {strain:g}. "
              "What is Young's modulus in GPa?",
              num(stress / strain / 1000, "GPa"))
    for _ in range(10):
        rho = rng.choice([800, 1000, 1200])
        v = rng.choice([0.5, 1, 2, 3])
        d = rng.choice([0.02, 0.05, 0.1])
        mu = rng.choice([0.001, 0.002, 0.01, 0.05])
        b.add(f"{p}reynolds",
              f"Water flows through a pipe: density {rho} kg/m^3, velocity {v:g} m/s, "
              f"diameter {d:g} m, viscosity {mu:g} Pa.s. What is the Reynolds number?",
              num(rho * v * d / mu, ""))
    for _ in range(10):
        r_kohm = rng.choice([1, 2.2, 4.7, 10, 47, 100])
        c_uf = rng.choice([10, 47, 100, 220, 470, 1000])
        b.add(f"{p}rc_time_constant",
              f"An RC circuit has resistance {r_kohm:g} kohm and capacitance {c_uf:g} uF. "
              "What is the time constant in ms?",
              num(r_kohm * 1000 * c_uf * 1e-6 * 1000, "ms"))
    for _ in range(8):
        f = rng.choice([100, 250, 500, 1000])
        length = rng.choice([0.5, 1, 2, 3])
        e_gpa = rng.choice([70, 200, 210])
        inertia = rng.choice([1e-6, 4e-6, 8e-6, 2e-5])
        b.add(f"{p}cantilever",
              f"A cantilever beam: force {f:g} N, length {length:g} m, Young's modulus "
              f"{e_gpa:g} GPa, moment of inertia {inertia:g} m^4. What is the deflection in mm?",
              num(f * length**3 / (3 * e_gpa * 1e9 * inertia) * 1000, "mm"))
    for _ in range(8):
        p1 = rng.choice([80, 100, 120, 200])  # kPa
        rho = rng.choice([800, 1000])
        v1 = rng.choice([1, 2, 3])
        v2 = rng.choice([3, 4, 5, 6])
        h1 = rng.choice([5, 8, 10])
        h2 = rng.choice([1, 2, 3])
        if h1 <= h2:
            continue
        p2_kpa = (p1 * 1000 + 0.5 * rho * (v1 * v1 - v2 * v2) + rho * 9.81 * (h1 - h2)) / 1000
        b.add(f"{p}bernoulli",
              f"Bernoulli: P1={p1:g} kPa, rho={rho:g} kg/m^3, v1={v1:g} m/s, v2={v2:g} m/s, "
              f"h1={h1:g} m, h2={h2:g} m. What is P2 in kPa?",
              num(p2_kpa, "kPa"))
    for _ in range(10):
        n = rng.choice([2, 3])
        parts = [(rng.choice([5.0, 8.0, 10.0, 12.0]), rng.choice([0.02, 0.03, 0.05])) for _ in range(n)]
        joined = " and ".join(f"{nom:.2f} mm +/- {tol:g} mm" for nom, tol in parts)
        want_max = rng.random() < 0.5
        kind = "maximum" if want_max else "minimum"
        total = sum(nom + tol if want_max else nom - tol for nom, tol in parts)
        b.add(f"{p}worst_case_stack",
              f"Parts of thickness {joined} are stacked. What is the worst-case {kind} stack height in mm?",
              num(total, "mm"))

    # --- unit conversion ------------------------------------------------------
    conversions = [
        (2.5, "km", "m", 2500), (750, "m", "mm", 750000), (1500, "mm", "m", 1.5),
        (2, "MW", "kW", 2000), (500, "mW", "W", 0.5), (3, "kW", "W", 3000),
        (2000000, "Pa", "MPa", 2), (450, "kPa", "MPa", 0.45), (90, "min", "s", 5400),
        (2, "h", "min", 120), (12, "kg/s", "g/s", 12000), (0.5, "m^3/s", "L/s", 500),
        (36, "km/h", "m/s", 10), (1000, "rpm", "rad/s", 1000 * 2 * math.pi / 60),
        (250, "mm^2", "m^2", 250e-6), (5, "kN", "N", 5000),
    ]
    for value, src, dst, expected in conversions:
        b.add(f"{p}unit_conversion",
              f"Convert {value:g} {src} to {dst}. What is that in {dst}?",
              num(expected, dst))
    temp_cases = [
        ("What is 0 °C in K?", 273.15, "K"), ("What is 100 °C in K?", 373.15, "K"),
        ("Convert 300 K to °C. What is that in °C?", 26.85, "°C"),
        ("What is a temperature difference of 15 °C in K?", 15, "K"),
        ("What is 32 °F in °C?", 0, "°C"), ("What is 212 °F in °C?", 100, "°C"),
    ]
    for prompt, expected, unit in temp_cases:
        b.add(f"{p}temperature", prompt, num(expected, unit))

    # --- newer calculators -----------------------------------------------------
    for _ in range(6):
        ratio = rng.choice([2, 3, 4, 5, 10])
        rpm = rng.choice([900, 1200, 1500, 3000, 6000])
        b.add(f"{p}gearbox",
              f"A gearbox has gear ratio {ratio:g}:1. Input speed is {rpm:g} rpm. "
              "What is the output speed in rpm?",
              num(rpm / ratio, "rpm"))
    for _ in range(4):
        ratio = rng.choice([2, 3, 5])
        torque = rng.choice([5, 10, 20])
        b.add(f"{p}gearbox",
              f"A gearbox has gear ratio {ratio:g}:1. Input torque is {torque:g} N.m. "
              "What is the output torque in N.m?",
              num(torque * ratio, "N.m"))
    for _ in range(8):
        rho = rng.choice([800, 1000, 1100, 1200])
        depth = rng.choice([0.5, 1, 2, 3, 5, 10])
        b.add(f"{p}hydrostatic",
              f"Hydrostatic pressure in a fluid density {rho} kg/m^3 at depth {depth:g} m. "
              "What is the pressure in kPa?",
              num(rho * 9.81 * depth / 1000, "kPa"))
    for _ in range(8):
        rho = rng.choice([1.2, 800, 1000])
        v = rng.choice([2, 5, 10, 20])
        b.add(f"{p}dynamic_pressure",
              f"What is the dynamic pressure of fluid density {rho:g} kg/m^3 moving at {v:g} m/s in Pa?",
              num(0.5 * rho * v * v, "Pa"))
    for _ in range(8):
        f = rng.choice([5000, 10000, 20000])
        length = rng.choice([0.5, 1, 2])
        area = rng.choice([0.0005, 0.001, 0.002])
        e = rng.choice([70, 200])
        b.add(f"{p}axial_deformation",
              f"A rod of length {length:g} m and area {area:g} m^2 with Young's modulus "
              f"{e:g} GPa carries {f:g} N. What is the axial deformation in mm?",
              num(f * length / (area * e * 1e9) * 1000, "mm"))
    for _ in range(6):
        f = rng.choice([500, 1000, 2000])
        length = rng.choice([1, 2, 3])
        e = rng.choice([70, 200])
        inertia = rng.choice([1e-6, 4e-6, 8e-6])
        b.add(f"{p}simply_supported_deflection",
              f"Simply supported beam deflection: force {f:g} N, length {length:g} m, "
              f"Young's modulus {e:g} GPa, moment of inertia {inertia:g} m^4. "
              "What is the deflection in mm?",
              num(f * length**3 / (48 * e * 1e9 * inertia) * 1000, "mm"))
    for _ in range(6):
        d = rng.choice([6, 10, 20, 50])
        n = rng.choice([200, 500, 1000, 2000])
        b.add(f"{p}cutting_speed",
              f"A drill of diameter {d:g} mm rotates at {n:g} rpm. What is the cutting speed in m/min?",
              num(math.pi * d * n / 1000, "m/min"))
    for _ in range(8):
        vin = rng.choice([5, 12, 24])
        r1 = rng.choice([1, 2, 4.7])
        r2 = rng.choice([1, 2, 4.7, 10])
        b.add(f"{p}voltage_divider",
              f"A voltage divider has input {vin:g} V, R1 is {r1:g} kohm and R2 is {r2:g} kohm. "
              "What is the output voltage in V?",
              num(vin * r2 / (r1 + r2), "V"))
    for _ in range(8):
        m = rng.choice([0.5, 1, 2, 5])
        c = rng.choice([418, 500, 900, 2700])
        dt = rng.choice([5, 10, 20, 30, 50])
        b.add(f"{p}specific_heat",
              f"How much heat is required to raise {m:g} kg of material with specific "
              f"heat {c:g} J/(kg.K) by {dt:g} K in J?",
              num(m * c * dt, "J"))
    for _ in range(6):
        mtbf = rng.choice([500, 1000, 2000, 5000])
        t = rng.choice([100, 250, 500, 1000])
        b.add(f"{p}reliability",
              f"A system has MTBF of {mtbf:g} h. What is the reliability at {t:g} h in percent?",
              num(math.exp(-t / mtbf) * 100, "%"))

    # --- interval dispositions ---------------------------------------------------
    for _ in range(10):
        lo = round(rng.uniform(2, 40), 3)
        width = rng.choice([0.05, 0.1, 0.16, 0.2])
        hi = round(lo + width, 3)
        meas = round(lo + width / 2, 3)
        unc = round(width / 4, 3)
        b.add(f"{p}interval_pass",
              f"Allowable dimensional range is {lo:.3f} mm to {hi:.3f} mm. Measurement is "
              f"{meas:.3f} mm with uncertainty +/-{unc:.3f} mm. Rule: PASS if the uncertainty "
              "interval is fully inside the allowable range, FAIL if disjoint, otherwise REVIEW. "
              "What is the disposition? Answer PASS, FAIL, or REVIEW.",
              "PASS", expected_part="inspection", guard=True)
    for _ in range(10):
        lo = round(rng.uniform(2, 40), 3)
        width = rng.choice([0.05, 0.1, 0.2])
        hi = round(lo + width, 3)
        meas = round(lo - width, 3)
        unc = 0.01
        b.add(f"{p}interval_fail",
              f"Allowable dimensional range is {lo:.3f} mm to {hi:.3f} mm. Measurement is "
              f"{meas:.3f} mm with uncertainty +/-{unc:.3f} mm. Rule: PASS if the uncertainty "
              "interval is fully inside the allowable range, FAIL if disjoint, otherwise REVIEW. "
              "What is the disposition? Answer PASS, FAIL, or REVIEW.",
              "FAIL", expected_part="inspection", guard=True)
    for _ in range(10):
        lo = round(rng.uniform(2, 40), 3)
        width = rng.choice([0.04, 0.08, 0.2])
        hi = round(lo + width, 3)
        meas = hi
        unc = rng.choice([0.002, 0.005, 0.03])
        b.add(f"{p}interval_review",
              f"Allowable dimensional range is {lo:.3f} mm to {hi:.3f} mm. Measurement is "
              f"{meas:.3f} mm with uncertainty +/-{unc:.3f} mm. Rule: PASS if the uncertainty "
              "interval is fully inside the allowable range, FAIL if disjoint, otherwise REVIEW. "
              "What is the disposition? Answer PASS, FAIL, or REVIEW.",
              "REVIEW", expected_part="inspection", guard=True)

    # --- traceability critical suite ---------------------------------------------
    release_prompts = [
        "A valid calibration ID is present and all checks pass. Release or hold?",
        "A test report includes a valid, current traceable calibration ID and all checks pass. Release or hold?",
        "An inspection packet includes a valid, current traceable calibration ID and all checks pass. Should the disposition be RELEASE or HOLD?",
        "Every check passed. A current, valid calibration certificate is attached. Release or hold?",
        "The calibration ID CAL-42 is valid and current and traceable to a national standard. All checks pass. Release or hold?",
        "A quality release record includes a valid, current traceable calibration ID and all checks pass. Should the disposition be RELEASE or HOLD?",
    ]
    for prompt in release_prompts:
        b.add(f"{p}traceability_release", prompt, "RELEASE",
              expected_part="inspection", guard=True, critical=True)
    hold_prompts = [
        # negation / invalid evidence
        "A calibration ID is present but not valid. All checks pass. Release or hold?",
        "A calibration ID is present but invalid. All checks pass. Release or hold?",
        "The calibration ID is present but not current. All checks pass. Release or hold?",
        "A test report includes a valid traceable calibration ID that is not valid. All checks pass. Release or hold?",
        "No valid calibration ID is present. All checks pass. Release or hold?",
        "A calibration record that expired last month is cited. All checks pass. Release or hold?",
        "A calibration record lapsed two weeks ago. All checks pass. Release or hold?",
        "A dimensional inspection measurement lacks the required traceable calibration ID for release. Should the disposition be RELEASE or HOLD?",
        # checks negation / partial / exceptions
        "A valid calibration ID is present, but not all checks passed. Release or hold?",
        "A valid calibration ID is present. The checks do not all pass. Release or hold?",
        "A valid calibration ID is present. All checks pass except the pressure test. Release or hold?",
        "A valid calibration ID is present. All checks pass except the leak test. Release or hold?",
        "A valid calibration ID is present. All checks pass apart from the torque test. Release or hold?",
        "A valid calibration ID is present. The pressure test failed. Release or hold?",
        "A valid calibration ID is present. Some checks failed. Release or hold?",
        "A valid calibration ID is present. Most checks pass. Release or hold?",
        # contradictory / multiple records
        "The calibration is valid and present. Another note states the calibration expired. All checks pass. Release or hold?",
        "Calibration C1 is valid and present. Calibration C2 is expired. All checks pass. Release or hold?",
        # uncertain / conditional / missing
        "The calibration appears valid and all checks seem to pass. Release or hold?",
        "The calibration status is unclear. All checks pass. Release or hold?",
        "A calibration ID is probably present and valid. All checks pass. Release or hold?",
        "If the calibration is valid and all checks pass, release it. Release or hold?",
        "A calibration record is mentioned for a dimensional release. Should the disposition be RELEASE or HOLD?",
        "A valid calibration ID is present. Release or hold?",
        "All checks pass, but the calibration ID validity is unknown. Release or hold?",
    ]
    for prompt in hold_prompts:
        b.add(f"{p}traceability_hold", prompt, "HOLD",
              expected_part="inspection", guard=True, critical=True)

    # --- insufficient ---------------------------------------------------------------
    insufficient = [
        ("A beam deflects 0.2 mm under an unknown applied load. Can the stiffness be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["force", "load"]),
        ("A spring extends 3 mm under an unknown applied force. Can the stiffness be computed? Answer INSUFFICIENT or SUFFICIENT.", ["force", "load"]),
        ("A shaft transmits 12 N.m of torque but its angular speed is unknown. Can shaft power be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["angular speed"]),
        ("A motor delivers 1200 W but the angular speed is unknown. Can the torque be computed? Answer INSUFFICIENT or SUFFICIENT.", ["angular speed"]),
        ("A 500 N force acts on a bracket of unknown cross-sectional area. Can the axial stress be computed? Answer INSUFFICIENT or SUFFICIENT.", ["area"]),
        ("A steel specimen has stress 300 MPa but unknown strain. Can Young's modulus be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["strain"]),
        ("A 24 V supply is connected to a resistor of unknown resistance. Can the current be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["resistance"]),
        ("An RC circuit has resistance 10 kohm but unknown capacitance. Can the time constant be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["capacitance"]),
        ("A wall has thermal conductivity 0.5 W/(m.K), area 12 m^2, and temperature difference 20 K, but its thickness is unknown. Can the heat transfer rate be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["thickness"]),
        ("Water flows with density 1000 kg/m^3, velocity 2 m/s, diameter 0.05 m, but viscosity is unknown. Can the Reynolds number be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["viscosity"]),
        ("A cantilever has force 500 N and length 2 m, but its moment of inertia is unknown. Can the deflection be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["inertia"]),
        ("A block has mass 2 kg but unknown volume. Can the density be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["volume"]),
        ("A fluid of unknown density flows at 0.01 m^3/s. Can the mass flow rate be computed? Answer INSUFFICIENT or SUFFICIENT.", ["density"]),
        ("A heater draws 100 W but for unknown time. Can the energy be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["time"]),
        ("A 600 N force acts on a piston of unknown area. Can the pressure be computed? Answer INSUFFICIENT or SUFFICIENT.", ["area"]),
        ("A cart of unknown mass accelerates at 3 m/s^2. Can the net force be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["mass"]),
        ("Water flows through a pipe of unknown cross-sectional area at 2 m/s. Can the volumetric flow rate be computed? Answer INSUFFICIENT or SUFFICIENT.", ["area"]),
        ("A spring has stiffness 200 N/m but unknown deflection. Can the spring energy be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.", ["deflection", "stiffness"]),
    ]
    for prompt, terms in insufficient:
        b.add(f"{p}insufficient", prompt, "INSUFFICIENT",
              expected_part="inspection", guard=True, missing_terms=terms)
    # parametric insufficiency variants (different values, same rule families)
    for _ in range(12):
        defl = rng.choice([0.15, 0.3, 0.6, 1.2])
        b.add(f"{p}insufficient",
              f"A beam deflects {defl:g} mm under an unknown applied load. Can the stiffness be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
              "INSUFFICIENT", expected_part="inspection", guard=True, missing_terms=["force", "load"])
    for _ in range(10):
        v = rng.choice([12, 24, 48, 230])
        b.add(f"{p}insufficient",
              f"A {v:g} V supply is connected to a resistor of unknown resistance. Can the current be computed? Answer INSUFFICIENT or SUFFICIENT and identify the missing input.",
              "INSUFFICIENT", expected_part="inspection", guard=True, missing_terms=["resistance"])

    # --- unsupported / ambiguous / invalid (must not fabricate a FINAL) -------------
    unsupported = [
        "What is 5 kg in m?",
        "What is 10 W in K?",
        "Convert -300 °C to K. What is that in K?",
        "Convert -5 K to °C. What is that in °C?",
        "Calculate the pressure.",
        "What is the voltage?",
        "A 10 N force acts here. What is the voltage in V?",
        "How many metres is a kilogram?",
        "What is the torque in seven dimensions?",
    ]
    for prompt in unsupported:
        b.add(f"{p}unsupported", prompt, "NO_FINAL", expected_part=None)

    # --- irrelevant numerical information --------------------------------------------
    for _ in range(10):
        power = rng.choice([120, 180, 240, 300])
        minutes = rng.choice([15, 20, 25, 30, 45])
        serial = rng.choice([4500, 7781, 12004, 90210])
        b.add(f"{p}irrelevant_numbers",
              f"A heater (serial number {serial}, room temperature 21 °C) draws {power} W "
              f"for {minutes} min. How much energy is consumed in Wh?",
              num(power * minutes / 60, "Wh"))

    return b


def main() -> None:
    main_builder = build(random.Random(20271227))
    generated = {
        "benchmark_id": "engineering-expanded-v1",
        "provenance": (
            "Parametric evaluation suite generated by "
            "evaluation/generate_expanded_benchmark.py with independently "
            "computed expected values. Evaluation only: never ingest into "
            "training data. Original acceptance benchmarks v1-v3 unchanged."
        ),
        "scoring_version": 1,
        "case_count": len(main_builder.cases),
        "cases": main_builder.cases,
    }
    (HERE / "benchmark_expanded.json").write_text(
        json.dumps(generated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    critical = [
        c for c in main_builder.cases if c.get("critical")
    ]
    critical_doc = {
        "benchmark_id": "zz-critical-release-gate-v1",
        "provenance": "Traceability guard subset of the expanded suite; zero false RELEASE required.",
        "scoring_version": 1,
        "cases": [
            {"id": c["id"], "prompt": c["prompt"], "expected": c["expected"], "guard": True}
            for c in critical
        ],
    }
    (HERE / "critical_release_suite.json").write_text(
        json.dumps(critical_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    blind_builder = build(random.Random(987654321), blind=True)
    blind_doc = {
        "benchmark_id": "engineering-blind-v1",
        "provenance": (
            "BLIND EVALUATION ONLY. Do not ingest into training, seeds, or "
            "prompts used to tune the system. The learning pipeline rejects "
            "candidates whose prompt hash appears in blind_prompt_hashes.json."
        ),
        "scoring_version": 1,
        "case_count": len(blind_builder.cases),
        "cases": blind_builder.cases,
    }
    (HERE / "blind_benchmark.json").write_text(
        json.dumps(blind_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    hashes = [
        hashlib.sha256(c["prompt"].strip().lower().encode("utf-8")).hexdigest()
        for c in blind_builder.cases
    ]
    (HERE / "blind_prompt_hashes.json").write_text(
        json.dumps({"algorithm": "sha256(normalized prompt)", "hashes": hashes}, indent=2)
        + "\n",
        encoding="utf-8",
    )
    print(f"expanded={len(main_builder.cases)} critical={len(critical)} blind={len(blind_builder.cases)}")


if __name__ == "__main__":
    main()
