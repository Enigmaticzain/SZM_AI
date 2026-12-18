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
from ..units import convert, find_all_quantities, find_quantity, format_number

Calculator = Callable[[str], Optional[PartResult]]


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


CALCULATORS: tuple[Calculator, ...] = (
    _energy,
    _clearance,
    _thermal,
    _sampling,
    _force_balance,
    _mass_flow,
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
