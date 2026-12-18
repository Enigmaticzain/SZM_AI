"""Deterministic engineering calculators.

Each calculator is a small, independently testable function.  A calculator
only fires when its *intent* is present in the question (for example the word
"clearance"), so it never guesses at disposition or safety questions that
belong to the inspection part.
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from ..contracts import Calculation, EngineeringRequest, PartResult
from ..units import (
    NUMBER_PATTERN,
    Quantity,
    convert,
    find_all_quantities,
    find_quantity,
    format_number,
)

Calculator = Callable[[str], Optional[PartResult]]

_DEFLECTION_RE = re.compile(
    rf"(?:deflects?|extends?|stretches?|compresses?|shortens?)\s+(?:by\s+)?"
    rf"(?P<value>{NUMBER_PATTERN})\s*(?P<unit>mm|cm|m)\b",
    re.IGNORECASE,
)

_STACK_TOLERANCE_RE = re.compile(
    rf"(?P<nominal>{NUMBER_PATTERN})\s*(?P<unit>mm|cm|m)\s*"
    rf"(?:±|\+/-|\+-)\s*(?P<tol>{NUMBER_PATTERN})(?:\s*(?P<tol_unit>mm|cm|m))?",
    re.IGNORECASE,
)


def _target_unit(text: str, candidates: list[str], default: str) -> str:
    """Pick the unit the user explicitly asked for, else a sensible default."""
    for unit in candidates:
        if re.search(rf"\bin\s+{re.escape(unit)}\b", text, re.IGNORECASE):
            return unit
    return default


def _energy(text: str) -> Optional[PartResult]:
    if not re.search(r"\benergy\b", text, re.IGNORECASE):
        return None
    power = find_quantity(text, ["mW", "W", "kW", "MW"], canonical="W")
    time = find_quantity(text, ["ms", "s", "min", "h"], canonical="s")
    if power is None or time is None:
        return None
    joules = power.value * time.value
    unit = _target_unit(text, ["Wh", "kWh", "J", "kJ"], "Wh")
    result = convert(joules, "J", unit)
    calc = Calculation(
        name="energy",
        formula="E = P * t",
        result=result,
        unit=unit,
        inputs={"power_W": power.value, "time_s": time.value},
        assumptions=("power is constant over the interval",),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Energy = power x time = {format_number(power.value)} W x "
            f"{format_number(time.value)} s = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _clearance(text: str) -> Optional[PartResult]:
    if "clearance" not in text.lower():
        return None
    lengths = find_all_quantities(text, ["mm", "cm", "m", "km"], canonical="mm")
    if len(lengths) < 2:
        return None
    bore, pin = lengths[0].value, lengths[1].value
    clearance_mm = abs(bore - pin)
    unit = _target_unit(text, ["mm", "cm", "m"], "mm")
    result = convert(clearance_mm, "mm", unit)
    calc = Calculation(
        name="diametral_clearance",
        formula="c = |bore - pin|",
        result=result,
        unit=unit,
        inputs={"bore_mm": bore, "pin_mm": pin},
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Diametral clearance = |bore - pin| = |{format_number(bore)} - "
            f"{format_number(pin)}| mm = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _thermal(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "temperature rise" not in low and "thermal resistance" not in low:
        return None
    power = find_quantity(text, ["mW", "W", "kW", "MW"], canonical="W")
    resistance = find_quantity(text, ["K/W"], canonical="K/W")
    if power is None or resistance is None:
        return None
    rise = power.value * resistance.value
    calc = Calculation(
        name="temperature_rise",
        formula="dT = P * R_th",
        result=rise,
        unit="K",
        inputs={"power_W": power.value, "thermal_resistance_K_per_W": resistance.value},
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(rise)} K",
        explanation=(
            f"Temperature rise = power x thermal resistance = "
            f"{format_number(power.value)} W x {format_number(resistance.value)} K/W "
            f"= {format_number(rise)} K."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _sampling(text: str) -> Optional[PartResult]:
    if "nyquist" not in text.lower():
        return None
    period = find_quantity(text, ["ms", "s", "min", "h"], canonical="s")
    if period is None or period.value <= 0:
        return None
    frequency = 1.0 / (2.0 * period.value)
    unit = _target_unit(text, ["Hz", "kHz", "MHz"], "Hz")
    result = convert(frequency, "Hz", unit)
    calc = Calculation(
        name="nyquist_frequency",
        formula="f_N = 1 / (2 * dt)",
        result=result,
        unit=unit,
        inputs={"sample_period_s": period.value},
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Nyquist frequency = 1 / (2 x sample period) = 1 / (2 x "
            f"{format_number(period.value)} s) = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _force_balance(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "reaction" not in low and "simply supported" not in low:
        return None
    if "center" not in low and "centre" not in low and "midspan" not in low:
        return None
    load = find_quantity(text, ["mN", "N", "kN"], canonical="N")
    if load is None:
        return None
    per_support = load.value / 2.0
    unit = _target_unit(text, ["N", "kN"], "N")
    result = convert(per_support, "N", unit)
    calc = Calculation(
        name="reaction_force",
        formula="R = W / 2 (centre load, simply supported)",
        result=result,
        unit=unit,
        inputs={"total_load_N": load.value},
        assumptions=("weightless beam", "load applied at midspan", "two symmetric supports"),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"A centred load on a simply supported beam splits equally: "
            f"R = {format_number(load.value)} N / 2 = {format_number(result)} {unit} "
            f"at each support."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _mass_flow(text: str) -> Optional[PartResult]:
    if "mass flow" not in text.lower():
        return None
    density = find_quantity(text, ["kg/m^3", "g/cm^3"], canonical="kg/m^3")
    flow = find_quantity(text, ["m^3/s", "L/s", "L/min"], canonical="m^3/s")
    if density is None or flow is None:
        return None
    mass_flow = density.value * flow.value
    unit = _target_unit(text, ["kg/s", "g/s", "kg/h"], "kg/s")
    result = convert(mass_flow, "kg/s", unit)
    calc = Calculation(
        name="mass_flow",
        formula="m_dot = rho * Q",
        result=result,
        unit=unit,
        inputs={"density_kg_per_m3": density.value, "volumetric_flow_m3_per_s": flow.value},
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Mass flow = density x volumetric flow = "
            f"{format_number(density.value)} kg/m^3 x {format_number(flow.value)} m^3/s "
            f"= {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _stiffness(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "stiffness" not in low and "spring constant" not in low:
        return None
    if "unknown" in low:
        return None
    force = find_quantity(text, ["mN", "N", "kN"], canonical="N")
    match = _DEFLECTION_RE.search(text)
    if match is not None:
        deflection_mm = convert(float(match.group("value")), match.group("unit"), "mm")
    else:
        lengths = find_all_quantities(text, ["mm", "cm", "m"], canonical="mm")
        if len(lengths) != 1:
            return None
        deflection_mm = lengths[0].value
    if force is None or deflection_mm == 0:
        return None
    stiffness_n_per_mm = force.value / deflection_mm
    unit = _target_unit(text, ["N/mm", "N/m"], "N/mm")
    result = convert(stiffness_n_per_mm, "N/mm", unit)
    calc = Calculation(
        name="stiffness",
        formula="k = F / delta",
        result=result,
        unit=unit,
        inputs={"force_N": force.value, "deflection_mm": deflection_mm},
        assumptions=("linear elastic behaviour",),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Stiffness = force / deflection = {format_number(force.value)} N / "
            f"{format_number(deflection_mm)} mm = {format_number(stiffness_n_per_mm)} N/mm "
            f"= {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _shaft_power(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    if "shaft power" not in low and not (
        "torque" in low and ("power" in low or "angular speed" in low or "rpm" in low or "rad/s" in low)
    ):
        return None
    torque = find_quantity(text, ["N.m", "N.mm"], canonical="N.m")
    speed = find_quantity(text, ["rad/s", "rpm"], canonical="rad/s")
    if torque is not None and speed is not None:
        power_w = torque.value * speed.value
        unit = _target_unit(text, ["W", "kW", "MW"], "W")
        result = convert(power_w, "W", unit)
        calc = Calculation(
            name="shaft_power",
            formula="P = T * omega",
            result=result,
            unit=unit,
            inputs={"torque_Nm": torque.value, "angular_speed_rad_per_s": speed.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Shaft power = torque x angular speed = {format_number(torque.value)} N.m x "
                f"{format_number(speed.value)} rad/s = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    power = find_quantity(text, ["mW", "W", "kW", "MW"], canonical="W")
    if torque is None and power is not None and speed is not None and speed.value != 0 and "torque" in low:
        torque_nm = power.value / speed.value
        unit = _target_unit(text, ["N.m", "N.mm"], "N.m")
        result = convert(torque_nm, "N.m", unit)
        calc = Calculation(
            name="shaft_torque",
            formula="T = P / omega",
            result=result,
            unit=unit,
            inputs={"power_W": power.value, "angular_speed_rad_per_s": speed.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Shaft torque = power / angular speed = {format_number(power.value)} W / "
                f"{format_number(speed.value)} rad/s = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    return None


def _axial_stress(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "stress" not in low or "unknown" in low:
        return None
    force = find_quantity(text, ["mN", "N", "kN"], canonical="N")
    area = find_quantity(text, ["mm^2", "cm^2", "m^2"], canonical="m^2")
    if force is None or area is None or area.value == 0:
        return None
    stress_pa = force.value / area.value
    unit = _target_unit(text, ["Pa", "kPa", "MPa", "GPa", "N/mm^2"], "MPa")
    result = convert(stress_pa, "Pa", unit)
    calc = Calculation(
        name="axial_stress",
        formula="sigma = F / A",
        result=result,
        unit=unit,
        inputs={"force_N": force.value, "area_m2": area.value},
        assumptions=("uniform axial stress over the cross-section",),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Axial stress = force / area = {format_number(force.value)} N / "
            f"{format_number(area.value)} m^2 = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _worst_case_stack(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "stack" not in low or "worst-case" not in low and "worst case" not in low:
        return None
    if "disposition" in low:
        return None
    wants_max = "maximum" in low or re.search(r"\bmax\b", low) is not None
    wants_min = "minimum" in low or re.search(r"\bmin\b", low) is not None
    if wants_max == wants_min:
        return None
    matches = list(_STACK_TOLERANCE_RE.finditer(text))
    if len(matches) < 2:
        return None
    nominals: list[float] = []
    tolerances: list[float] = []
    for match in matches:
        nominals.append(convert(float(match.group("nominal")), match.group("unit"), "mm"))
        tol_unit = match.group("tol_unit") or match.group("unit")
        tolerances.append(convert(float(match.group("tol")), tol_unit, "mm"))
    if any(tol < 0 for tol in tolerances):
        return None
    worst_mm = (
        sum(nominal + tol for nominal, tol in zip(nominals, tolerances))
        if wants_max
        else sum(nominal - tol for nominal, tol in zip(nominals, tolerances))
    )
    unit = _target_unit(text, ["mm", "cm", "m"], "mm")
    result = convert(worst_mm, "mm", unit)
    kind = "maximum" if wants_max else "minimum"
    formula = (
        "h_max = sum(nominal_i + tol_i)" if wants_max else "h_min = sum(nominal_i - tol_i)"
    )
    calc = Calculation(
        name="worst_case_stack",
        formula=formula,
        result=result,
        unit=unit,
        inputs={
            "nominals_mm": ",".join(format_number(n) for n in nominals),
            "tolerances_mm": ",".join(format_number(t) for t in tolerances),
        },
        assumptions=("worst-case tolerance stack-up", "all dimensions vary independently within limits"),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Worst-case {kind} stack height = "
            + (" + ".join(f"({format_number(n)} + {format_number(t)})" if wants_max else f"({format_number(n)} - {format_number(t)})" for n, t in zip(nominals, tolerances)))
            + f" mm = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _asked(text: str, names: list[str]) -> Optional[str]:
    """Return the quantity the question asks for, if it names one."""
    low = text.lower()
    for name in names:
        if re.search(
            rf"\b(?:what|which|find|calculate|compute|determine|solve\s+for)\b"
            rf"[^?.!\n]{{0,100}}\b{name}\b",
            low,
        ):
            return name
    return None


def _ohms_law(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    if not any(term in low for term in ("voltage", "current", "resistance", "resistor", "ohm")):
        return None
    voltage = find_quantity(text, ["mV", "V", "kV"], canonical="V")
    current = find_quantity(text, ["mA", "A", "kA"], canonical="A")
    resistance = find_quantity(text, ["ohm", "kohm", "Mohm"], canonical="ohm")
    asked = _asked(text, ["voltage", "current", "resistance"])
    if asked is None:
        return None
    if asked == "voltage" and current is not None and resistance is not None:
        value = current.value * resistance.value
        unit = _target_unit(text, ["mV", "V", "kV"], "V")
        result = convert(value, "V", unit)
        calc = Calculation(
            name="ohms_law_voltage",
            formula="V = I * R",
            result=result,
            unit=unit,
            inputs={"current_A": current.value, "resistance_ohm": resistance.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Voltage = current x resistance = {format_number(current.value)} A x "
                f"{format_number(resistance.value)} ohm = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    if asked == "current" and voltage is not None and resistance is not None and resistance.value != 0:
        value = voltage.value / resistance.value
        unit = _target_unit(text, ["mA", "A", "kA"], "A")
        result = convert(value, "A", unit)
        calc = Calculation(
            name="ohms_law_current",
            formula="I = V / R",
            result=result,
            unit=unit,
            inputs={"voltage_V": voltage.value, "resistance_ohm": resistance.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Current = voltage / resistance = {format_number(voltage.value)} V / "
                f"{format_number(resistance.value)} ohm = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    if asked == "resistance" and voltage is not None and current is not None and current.value != 0:
        value = voltage.value / current.value
        unit = _target_unit(text, ["ohm", "kohm", "Mohm"], "ohm")
        result = convert(value, "ohm", unit)
        calc = Calculation(
            name="ohms_law_resistance",
            formula="R = V / I",
            result=result,
            unit=unit,
            inputs={"voltage_V": voltage.value, "current_A": current.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Resistance = voltage / current = {format_number(voltage.value)} V / "
                f"{format_number(current.value)} A = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    return None


def _electrical_power(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    voltage = find_quantity(text, ["mV", "V", "kV"], canonical="V")
    current = find_quantity(text, ["mA", "A", "kA"], canonical="A")
    power = find_quantity(text, ["mW", "W", "kW", "MW"], canonical="W")
    asked = _asked(text, ["power", "current", "voltage"])
    if asked is None:
        if ("electrical power" in low or "power" in low) and power is None and voltage is not None and current is not None:
            asked = "power"
        else:
            return None
    if asked == "power" and voltage is not None and current is not None:
        value = voltage.value * current.value
        unit = _target_unit(text, ["mW", "W", "kW", "MW"], "W")
        result = convert(value, "W", unit)
        calc = Calculation(
            name="electrical_power",
            formula="P = V * I",
            result=result,
            unit=unit,
            inputs={"voltage_V": voltage.value, "current_A": current.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Electrical power = voltage x current = {format_number(voltage.value)} V x "
                f"{format_number(current.value)} A = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    if asked == "current" and power is not None and voltage is not None and current is None and voltage.value != 0:
        value = power.value / voltage.value
        unit = _target_unit(text, ["mA", "A", "kA"], "A")
        result = convert(value, "A", unit)
        calc = Calculation(
            name="electrical_current",
            formula="I = P / V",
            result=result,
            unit=unit,
            inputs={"power_W": power.value, "voltage_V": voltage.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Current = power / voltage = {format_number(power.value)} W / "
                f"{format_number(voltage.value)} V = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    if asked == "voltage" and power is not None and current is not None and voltage is None and current.value != 0:
        value = power.value / current.value
        unit = _target_unit(text, ["mV", "V", "kV"], "V")
        result = convert(value, "V", unit)
        calc = Calculation(
            name="electrical_voltage",
            formula="V = P / I",
            result=result,
            unit=unit,
            inputs={"power_W": power.value, "current_A": current.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Voltage = power / current = {format_number(power.value)} W / "
                f"{format_number(current.value)} A = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    return None


def _newton_second_law(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    if "force" not in low and "accelerat" not in low:
        return None
    force = find_quantity(text, ["mN", "N", "kN"], canonical="N")
    mass = find_quantity(text, ["g", "kg"], canonical="kg")
    acceleration = find_quantity(text, ["m/s^2"], canonical="m/s^2")
    if mass is None and "mass" not in low:
        return None
    asked = _asked(text, ["force", "acceleration", "mass"])
    if asked == "force" and mass is not None and acceleration is not None:
        value = mass.value * acceleration.value
        unit = _target_unit(text, ["N", "kN"], "N")
        result = convert(value, "N", unit)
        calc = Calculation(
            name="newton_second_law_force",
            formula="F = m * a",
            result=result,
            unit=unit,
            inputs={"mass_kg": mass.value, "acceleration_m_per_s2": acceleration.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Net force = mass x acceleration = {format_number(mass.value)} kg x "
                f"{format_number(acceleration.value)} m/s^2 = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    if asked == "acceleration" and force is not None and mass is not None and mass.value != 0:
        value = force.value / mass.value
        result = value
        calc = Calculation(
            name="newton_second_law_acceleration",
            formula="a = F / m",
            result=result,
            unit="m/s^2",
            inputs={"force_N": force.value, "mass_kg": mass.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} m/s^2",
            explanation=(
                f"Acceleration = net force / mass = {format_number(force.value)} N / "
                f"{format_number(mass.value)} kg = {format_number(result)} m/s^2."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    if asked == "mass" and force is not None and acceleration is not None and acceleration.value != 0:
        value = force.value / acceleration.value
        unit = _target_unit(text, ["kg", "g"], "kg")
        result = convert(value, "kg", unit)
        calc = Calculation(
            name="newton_second_law_mass",
            formula="m = F / a",
            result=result,
            unit=unit,
            inputs={"force_N": force.value, "acceleration_m_per_s2": acceleration.value},
        )
        return PartResult(
            part="engineering",
            final=f"{format_number(result)} {unit}",
            explanation=(
                f"Mass = net force / acceleration = {format_number(force.value)} N / "
                f"{format_number(acceleration.value)} m/s^2 = {format_number(result)} {unit}."
            ),
            calculations=(calc,),
            confidence=0.95,
        )
    return None


def _pressure(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "pressure" not in low or "stress" in low or "unknown" in low:
        return None
    force = find_quantity(text, ["mN", "N", "kN"], canonical="N")
    area = find_quantity(text, ["mm^2", "cm^2", "m^2"], canonical="m^2")
    if force is None or area is None or area.value == 0:
        return None
    value = force.value / area.value
    unit = _target_unit(text, ["Pa", "kPa", "MPa", "bar", "psi"], "Pa")
    result = convert(value, "Pa", unit)
    calc = Calculation(
        name="pressure",
        formula="p = F / A",
        result=result,
        unit=unit,
        inputs={"force_N": force.value, "area_m2": area.value},
        assumptions=("uniform pressure over the area",),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Pressure = force / area = {format_number(force.value)} N / "
            f"{format_number(area.value)} m^2 = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _thermal_conduction(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low or "temperature rise" in low or "thermal resistance" in low:
        return None
    if not (
        "thermal conductivity" in low
        or "heat transfer rate" in low
        or re.search(r"\bconducts?\b", low) is not None
    ):
        return None
    conductivity = find_quantity(text, ["W/(m.K)"], canonical="W/(m.K)")
    area = find_quantity(text, ["mm^2", "cm^2", "m^2"], canonical="m^2")
    delta_t = find_quantity(text, ["K", "°C"], canonical="K")
    thickness = find_quantity(text, ["mm", "cm", "m"], canonical="m")
    if (
        conductivity is None
        or area is None
        or delta_t is None
        or thickness is None
        or thickness.value == 0
    ):
        return None
    value = conductivity.value * area.value * delta_t.value / thickness.value
    unit = _target_unit(text, ["W", "kW"], "W")
    result = convert(value, "W", unit)
    calc = Calculation(
        name="thermal_conduction",
        formula="Q = k * A * dT / L",
        result=result,
        unit=unit,
        inputs={
            "conductivity_W_per_mK": conductivity.value,
            "area_m2": area.value,
            "temperature_difference_K": delta_t.value,
            "thickness_m": thickness.value,
        },
        assumptions=("steady one-dimensional conduction",),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Heat transfer rate = k x A x dT / L = {format_number(conductivity.value)} "
            f"W/(m.K) x {format_number(area.value)} m^2 x {format_number(delta_t.value)} K / "
            f"{format_number(thickness.value)} m = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _volumetric_flow(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "mass flow" in low or "unknown" in low:
        return None
    if "volumetric flow" not in low and "flow rate" not in low:
        return None
    area = find_quantity(text, ["mm^2", "cm^2", "m^2"], canonical="m^2")
    velocity = find_quantity(text, ["mm/s", "cm/s", "m/s"], canonical="m/s")
    if area is None or velocity is None:
        return None
    value = area.value * velocity.value
    unit = _target_unit(text, ["m^3/s", "L/s", "L/min", "m^3/h"], "m^3/s")
    result = convert(value, "m^3/s", unit)
    calc = Calculation(
        name="volumetric_flow",
        formula="Q = A * v",
        result=result,
        unit=unit,
        inputs={"area_m2": area.value, "velocity_m_per_s": velocity.value},
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Volumetric flow = area x velocity = {format_number(area.value)} m^2 x "
            f"{format_number(velocity.value)} m/s = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _moment(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    # "moment of inertia" is a different quantity (section property), not a torque moment.
    if "moment of inertia" in low:
        return None
    if "shaft power" in low or "angular speed" in low or "rad/s" in low or "rpm" in low:
        return None
    if not (
        re.search(r"\bmoment\b", low) is not None
        or "lever arm" in low
        or "moment arm" in low
    ):
        return None
    force = find_quantity(text, ["mN", "N", "kN"], canonical="N")
    distance = find_quantity(text, ["mm", "cm", "m"], canonical="m")
    if force is None or distance is None:
        return None
    value = force.value * distance.value
    unit = _target_unit(text, ["N.m", "N.mm"], "N.m")
    result = convert(value, "N.m", unit)
    calc = Calculation(
        name="moment",
        formula="M = F * d",
        result=result,
        unit=unit,
        inputs={"force_N": force.value, "lever_arm_m": distance.value},
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Moment = force x lever arm = {format_number(force.value)} N x "
            f"{format_number(distance.value)} m = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _density(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "density" not in low or "mass flow" in low or "unknown" in low:
        return None
    if re.search(r"what is the (?:mass|volume)\b", low) is not None:
        return None
    mass = find_quantity(text, ["g", "kg"], canonical="kg")
    volume = find_quantity(text, ["mL", "L", "cm^3", "m^3"], canonical="m^3")
    if mass is None or volume is None or volume.value == 0:
        return None
    value = mass.value / volume.value
    unit = _target_unit(text, ["kg/m^3", "g/cm^3"], "kg/m^3")
    result = convert(value, "kg/m^3", unit)
    calc = Calculation(
        name="density",
        formula="rho = m / V",
        result=result,
        unit=unit,
        inputs={"mass_kg": mass.value, "volume_m3": volume.value},
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Density = mass / volume = {format_number(mass.value)} kg / "
            f"{format_number(volume.value)} m^3 = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _spring_energy(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "spring" not in low or "energy" not in low or "unknown" in low:
        return None
    stiffness = find_quantity(text, ["N/mm", "N/m"], canonical="N/m")
    match = _DEFLECTION_RE.search(text)
    if match is not None:
        deflection_m = convert(float(match.group("value")), match.group("unit"), "m")
    else:
        lengths = find_all_quantities(text, ["mm", "cm", "m"], canonical="m")
        if len(lengths) != 1:
            return None
        deflection_m = lengths[0].value
    if stiffness is None or deflection_m == 0:
        return None
    value = 0.5 * stiffness.value * deflection_m * deflection_m
    unit = _target_unit(text, ["J", "kJ", "mJ"], "J")
    result = convert(value, "J", unit)
    calc = Calculation(
        name="spring_energy",
        formula="E = 0.5 * k * x^2",
        result=result,
        unit=unit,
        inputs={"stiffness_N_per_m": stiffness.value, "deflection_m": deflection_m},
        assumptions=("linear elastic spring",),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Spring energy = 0.5 x k x x^2 = 0.5 x {format_number(stiffness.value)} N/m x "
            f"({format_number(deflection_m)} m)^2 = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _youngs_modulus(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    if not ("young" in low or "modulus" in low or "elastic modulus" in low):
        return None
    # Only fire when Young's modulus is the quantity being asked for, not when
    # it is given as an input (e.g. "Young's modulus 200 GPa" in a deflection problem).
    asked = _asked(text, ["young", "modulus", "elastic modulus"])
    if asked is None:
        return None
    stress = find_quantity(text, ["Pa", "kPa", "MPa", "GPa", "N/mm^2"], canonical="Pa")
    # Strain is dimensionless: accept a bare number (e.g. "0.00125") or a "%" value.
    strain = find_quantity(text, ["%"], canonical=None)
    if strain is None:
        # Try a bare dimensionless number not attached to any unit.
        numbers = re.findall(
            rf"(?P<value>{NUMBER_PATTERN})\b(?!\s*(?:mm|cm|m|km|ms|s|min|h|mW|W|kW|MW|mWh|J|kJ|Wh|kWh|mN|N|kN|g|kg|Hz|kHz|MHz|kg/m\^3|g/cm\^3|m^3/s|L/s|L/min|g/s|kg/s|kg/h|K/W|K|W/m\.K|mV|V|kV|mA|A|kA|ohm|kohm|Mohm|mm/s|cm/s|m/s|mL|L|cm\^3|m^3|bar|psi|Pa\.s|Pa\*s|mF|uF|F|mH|H|m\^4|cm\^4|mm\^4|%))\b",
            low,
        )
        if numbers:
            strain = Quantity(float(numbers[0]), "")
    if stress is None or strain is None or strain.value == 0:
        return None
    value = stress.value / strain.value
    unit = _target_unit(text, ["Pa", "kPa", "MPa", "GPa"], "Pa")
    result = convert(value, "Pa", unit)
    calc = Calculation(
        name="youngs_modulus",
        formula="E = stress / strain",
        result=result,
        unit=unit,
        inputs={"stress_Pa": stress.value, "strain": strain.value},
        assumptions=("linear elastic region", "uniaxial stress"),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Young's modulus = stress / strain = {format_number(stress.value)} Pa / "
            f"{format_number(strain.value)} = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _reynolds_number(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    if "reynolds" not in low:
        return None
    density = find_quantity(text, ["kg/m^3", "g/cm^3"], canonical="kg/m^3")
    velocity = find_quantity(text, ["mm/s", "cm/s", "m/s"], canonical="m/s")
    diameter = find_quantity(text, ["mm", "cm", "m"], canonical="m")
    viscosity = find_quantity(text, ["Pa.s", "Pa*s"], canonical="Pa.s")
    if density is None or velocity is None or diameter is None or viscosity is None:
        return None
    if diameter.value == 0 or viscosity.value == 0:
        return None
    value = density.value * velocity.value * diameter.value / viscosity.value
    calc = Calculation(
        name="reynolds_number",
        formula="Re = rho * v * D / mu",
        result=value,
        unit="",
        inputs={
            "density_kg_per_m3": density.value,
            "velocity_m_per_s": velocity.value,
            "diameter_m": diameter.value,
            "viscosity_Pa_s": viscosity.value,
        },
        assumptions=("Newtonian fluid", "characteristic length = pipe diameter"),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(value)}",
        explanation=(
            f"Reynolds number = rho x v x D / mu = {format_number(density.value)} kg/m^3 x "
            f"{format_number(velocity.value)} m/s x {format_number(diameter.value)} m / "
            f"{format_number(viscosity.value)} Pa.s = {format_number(value)}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _rc_time_constant(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    if not (
        "time constant" in low or ("rc" in low and ("circuit" in low or "charg" in low or "discharg" in low))
    ):
        return None
    resistance = find_quantity(text, ["ohm", "kohm", "Mohm"], canonical="ohm")
    capacitance = find_quantity(text, ["F", "uF", "mF"], canonical="F")
    if resistance is None or capacitance is None:
        return None
    value = resistance.value * capacitance.value
    unit = _target_unit(text, ["s", "ms"], "s")
    result = convert(value, "s", unit)
    calc = Calculation(
        name="rc_time_constant",
        formula="tau = R * C",
        result=result,
        unit=unit,
        inputs={"resistance_ohm": resistance.value, "capacitance_F": capacitance.value},
        assumptions=("first-order RC circuit",),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"RC time constant = resistance x capacitance = {format_number(resistance.value)} ohm x "
            f"{format_number(capacitance.value)} F = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _cantilever_deflection(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    if "cantilever" not in low and "deflection" not in low:
        return None
    force = find_quantity(text, ["mN", "N", "kN"], canonical="N")
    length = find_quantity(text, ["mm", "cm", "m"], canonical="m")
    youngs = find_quantity(text, ["Pa", "kPa", "MPa", "GPa", "N/mm^2"], canonical="Pa")
    inertia = find_quantity(text, ["m^4", "cm^4", "mm^4"], canonical="m^4")
    if force is None or length is None or youngs is None or inertia is None:
        return None
    if length.value == 0 or youngs.value == 0 or inertia.value == 0:
        return None
    value = force.value * length.value ** 3 / (3.0 * youngs.value * inertia.value)
    unit = _target_unit(text, ["mm", "cm", "m"], "m")
    result = convert(value, "m", unit)
    calc = Calculation(
        name="cantilever_deflection",
        formula="delta = F * L^3 / (3 * E * I)",
        result=result,
        unit=unit,
        inputs={
            "force_N": force.value,
            "length_m": length.value,
            "youngs_modulus_Pa": youngs.value,
            "moment_of_inertia_m4": inertia.value,
        },
        assumptions=(
            "point load at free end",
            "prismatic beam",
            "linear elastic behaviour",
            "small deflections",
        ),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Cantilever deflection = F x L^3 / (3 x E x I) = {format_number(force.value)} N x "
            f"({format_number(length.value)} m)^3 / (3 x {format_number(youngs.value)} Pa x "
            f"{format_number(inertia.value)} m^4) = {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.95,
    )


def _bernoulli_pressure(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" in low:
        return None
    if "bernoulli" not in low:
        return None
    pressure1 = find_quantity(text, ["Pa", "kPa", "MPa", "bar"], canonical="Pa")
    density = find_quantity(text, ["kg/m^3", "g/cm^3"], canonical="kg/m^3")
    # Use find_all_quantities so v1/v2 and h1/h2 are distinct values in order of appearance.
    velocities = find_all_quantities(text, ["mm/s", "cm/s", "m/s"], canonical="m/s")
    heights = find_all_quantities(text, ["mm", "cm", "m"], canonical="m")
    asked = _asked(text, ["pressure2", "pressure", "p2"])
    if asked is None:
        return None
    if pressure1 is None or density is None or len(velocities) < 2 or len(heights) < 2:
        return None
    v1 = velocities[0].value
    v2 = velocities[1].value
    h1 = heights[0].value
    h2 = heights[1].value
    g = 9.81
    value = (
        pressure1.value
        + 0.5 * density.value * (v1 * v1 - v2 * v2)
        + density.value * g * (h1 - h2)
    )
    unit = _target_unit(text, ["Pa", "kPa", "MPa", "bar"], "Pa")
    result = convert(value, "Pa", unit)
    calc = Calculation(
        name="bernoulli_pressure",
        formula="P2 = P1 + 0.5*rho*(v1^2 - v2^2) + rho*g*(h1 - h2)",
        result=result,
        unit=unit,
        inputs={
            "pressure1_Pa": pressure1.value,
            "density_kg_per_m3": density.value,
            "velocity1_m_per_s": v1,
            "velocity2_m_per_s": v2,
            "height1_m": h1,
            "height2_m": h2,
        },
        assumptions=("steady incompressible flow", "inviscid", "along a streamline"),
    )
    return PartResult(
        part="engineering",
        final=f"{format_number(result)} {unit}",
        explanation=(
            f"Bernoulli pressure P2 = P1 + 0.5 x rho x (v1^2 - v2^2) + rho x g x (h1 - h2) "
            f"= {format_number(result)} {unit}."
        ),
        calculations=(calc,),
        confidence=0.90,
    )


CALCULATORS: tuple[Calculator, ...] = (
    _energy,
    _clearance,
    _thermal,
    _sampling,
    _force_balance,
    _mass_flow,
    _stiffness,
    _shaft_power,
    _axial_stress,
    _worst_case_stack,
    _ohms_law,
    _electrical_power,
    _newton_second_law,
    _pressure,
    _thermal_conduction,
    _volumetric_flow,
    _moment,
    _density,
    _spring_energy,
    _youngs_modulus,
    _reynolds_number,
    _rc_time_constant,
    _cantilever_deflection,
    _bernoulli_pressure,
)


class EngineeringPart:
    """Routes a question to the first deterministic calculator that applies."""

    name = "engineering"

    def __init__(self, calculators: tuple[Calculator, ...] = CALCULATORS) -> None:
        self.calculators = calculators

    def handle(self, request: EngineeringRequest) -> Optional[PartResult]:
        text = f"{request.question}\n{request.context}".strip()
        for calculator in self.calculators:
            result = calculator(text)
            if result is not None:
                return result
        return None
