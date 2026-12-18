"""Small, dependency-free unit and quantity kernel.

This deliberately does not try to be a general units library.  It covers the
engineering dimensions SZM AI currently reasons about and keeps every
conversion explicit and testable.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable, Optional

NUMBER_PATTERN = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"

_TRANSLATION = str.maketrans(
    {
        "²": "^2",
        "³": "^3",
        "·": "*",
        "×": "x",
        "−": "-",
    }
)

# canonical unit -> (dimension, factor to the dimension's base unit)
_UNIT_DEFS: dict[str, tuple[str, float]] = {
    # length
    "mm": ("length", 1e-3),
    "cm": ("length", 1e-2),
    "m": ("length", 1.0),
    "km": ("length", 1e3),
    # time
    "ms": ("time", 1e-3),
    "s": ("time", 1.0),
    "min": ("time", 60.0),
    "h": ("time", 3600.0),
    # power
    "mW": ("power", 1e-3),
    "W": ("power", 1.0),
    "kW": ("power", 1e3),
    "MW": ("power", 1e6),
    # energy
    "mJ": ("energy", 1e-3),
    "mWh": ("energy", 3.6),
    "J": ("energy", 1.0),
    "kJ": ("energy", 1e3),
    "Wh": ("energy", 3600.0),
    "kWh": ("energy", 3.6e6),
    # force
    "mN": ("force", 1e-3),
    "N": ("force", 1.0),
    "kN": ("force", 1e3),
    # mass
    "g": ("mass", 1e-3),
    "kg": ("mass", 1.0),
    # frequency
    "Hz": ("frequency", 1.0),
    "kHz": ("frequency", 1e3),
    "MHz": ("frequency", 1e6),
    # density / flow
    "kg/m^3": ("density", 1.0),
    "g/cm^3": ("density", 1e3),
    "m^3/s": ("flow", 1.0),
    "m^3/h": ("flow", 1.0 / 3600.0),
    "L/s": ("flow", 1e-3),
    "L/min": ("flow", 1.0 / 60000.0),
    # mass flow
    "g/s": ("mass_flow", 1e-3),
    "kg/s": ("mass_flow", 1.0),
    "kg/h": ("mass_flow", 1.0 / 3600.0),
    # thermal
    "K/W": ("thermal_resistance", 1.0),
    "K": ("temperature_delta", 1.0),
    "W/(m.K)": ("thermal_conductivity", 1.0),
    # electrical
    "mV": ("voltage", 1e-3),
    "V": ("voltage", 1.0),
    "kV": ("voltage", 1e3),
    "mA": ("current", 1e-3),
    "A": ("current", 1.0),
    "kA": ("current", 1e3),
    "ohm": ("resistance", 1.0),
    "kohm": ("resistance", 1e3),
    "Mohm": ("resistance", 1e6),
    # velocity
    "mm/s": ("velocity", 1e-3),
    "cm/s": ("velocity", 1e-2),
    "m/s": ("velocity", 1.0),
    # volume
    "mL": ("volume", 1e-6),
    "L": ("volume", 1e-3),
    "cm^3": ("volume", 1e-6),
    "m^3": ("volume", 1.0),
    # pressure (same dimension as stress, base Pa)
    "bar": ("stress", 1e5),
    "psi": ("stress", 6894.757293168),
    # dynamic viscosity
    "Pa.s": ("dynamic_viscosity", 1.0),
    "Pa*s": ("dynamic_viscosity", 1.0),
    # capacitance
    "mF": ("capacitance", 1e-3),
    "uF": ("capacitance", 1e-6),
    "F": ("capacitance", 1.0),
    # inductance
    "mH": ("inductance", 1e-3),
    "H": ("inductance", 1.0),
    # moment of inertia (area)
    "m^4": ("moment_of_inertia", 1.0),
    "cm^4": ("moment_of_inertia", 1e-8),
    "mm^4": ("moment_of_inertia", 1e-12),
    # strain (dimensionless; % = 0.01)
    "%": ("strain", 0.01),
    # torque / angular speed
    "N.m": ("torque", 1.0),
    "N.mm": ("torque", 1e-3),
    "rad/s": ("angular_speed", 1.0),
    "rpm": ("angular_speed", 2.0 * math.pi / 60.0),
    # acceleration
    "m/s^2": ("acceleration", 1.0),
    # stiffness
    "N/m": ("stiffness", 1.0),
    "N/mm": ("stiffness", 1e3),
    # area
    "mm^2": ("area", 1e-6),
    "cm^2": ("area", 1e-4),
    "m^2": ("area", 1.0),
    # stress / pressure (base unit Pa)
    "Pa": ("stress", 1.0),
    "kPa": ("stress", 1e3),
    "MPa": ("stress", 1e6),
    "GPa": ("stress", 1e9),
    "N/mm^2": ("stress", 1e6),
}

_ALIASES: dict[str, str] = {
    "mm": "mm",
    "millimeter": "mm",
    "millimetre": "mm",
    "cm": "cm",
    "m": "m",
    "km": "km",
    "ms": "ms",
    "s": "s",
    "sec": "s",
    "min": "min",
    "h": "h",
    "hr": "h",
    "w": "W",
    "kw": "kW",
    "mw": "mW",
    "j": "J",
    "kj": "kJ",
    "wh": "Wh",
    "kwh": "kWh",
    "mwh": "mWh",
    "mj": "mJ",
    "n": "N",
    "kn": "kN",
    "mn": "mN",
    "kg": "kg",
    "g": "g",
    "hz": "Hz",
    "khz": "kHz",
    "mhz": "MHz",
    "kg/m^3": "kg/m^3",
    "kg/m3": "kg/m^3",
    "g/cm^3": "g/cm^3",
    "g/cm3": "g/cm^3",
    "m^3/s": "m^3/s",
    "m3/s": "m^3/s",
    "l/s": "L/s",
    "l/min": "L/min",
    "g/s": "g/s",
    "kg/s": "kg/s",
    "kg/h": "kg/h",
    "k/w": "K/W",
    "k": "K",
    "°c": "K",
    "degc": "K",
    "w/(m.k)": "W/(m.K)",
    "w/m.k": "W/(m.K)",
    "w/mk": "W/(m.K)",
    "w/(m*k)": "W/(m.K)",
    "w/m*k": "W/(m.K)",
    "mv": "mV",
    "v": "V",
    "kv": "kV",
    "ma": "mA",
    "a": "A",
    "ka": "kA",
    "ohm": "ohm",
    "ohms": "ohm",
    "kohm": "kohm",
    "kohms": "kohm",
    "mohm": "Mohm",
    "mohms": "Mohm",
    "ω": "ohm",
    "kω": "kohm",
    "mω": "Mohm",
    "mm/s": "mm/s",
    "cm/s": "cm/s",
    "m/s": "m/s",
    "ml": "mL",
    "l": "L",
    "cm^3": "cm^3",
    "cm3": "cm^3",
    "m^3": "m^3",
    "m3": "m^3",
    "bar": "bar",
    "psi": "psi",
    "pa.s": "Pa.s",
    "pa*s": "Pa.s",
    "pas": "Pa.s",
    "mf": "mF",
    "uf": "uF",
    "f": "F",
    "mh": "mH",
    "h": "H",
    "m^4": "m^4",
    "m4": "m^4",
    "cm^4": "cm^4",
    "cm4": "cm^4",
    "mm^4": "mm^4",
    "mm4": "mm^4",
    "%": "%",
    "m^3/h": "m^3/h",
    "m3/h": "m^3/h",
    "n.m": "N.m",
    "n*m": "N.m",
    "n.mm": "N.mm",
    "n*mm": "N.mm",
    "rad/s": "rad/s",
    "rpm": "rpm",
    "m/s^2": "m/s^2",
    "m/s2": "m/s^2",
    "n/mm": "N/mm",
    "n/m": "N/m",
    "mm^2": "mm^2",
    "mm2": "mm^2",
    "cm^2": "cm^2",
    "cm2": "cm^2",
    "m^2": "m^2",
    "m2": "m^2",
    "pa": "Pa",
    "kpa": "kPa",
    "mpa": "MPa",
    "gpa": "GPa",
    "n/mm^2": "N/mm^2",
    "n/mm2": "N/mm^2",
}


def normalize_expression(text: str) -> str:
    """Normalize typographic symbols used in engineering notes."""
    return str(text).translate(_TRANSLATION)


def normalize_unit(unit: str) -> str:
    """Return the canonical spelling of a supported unit."""
    cleaned = normalize_expression(unit).strip().replace(" ", "")
    key = cleaned.lower()
    # Preserve exact case for units whose symbols differ only by case (mW/MW,
    # kPa/MPa, etc.) before falling back to the case-insensitive alias table.
    if cleaned in _UNIT_DEFS:
        return cleaned
    if key in _ALIASES:
        return _ALIASES[key]
    raise ValueError(f"Unsupported unit: {unit!r}")


def convert(value: float, from_unit: str, to_unit: str) -> float:
    """Convert a value between units of the same dimension."""
    source = normalize_unit(from_unit)
    target = normalize_unit(to_unit)
    if source == target:
        return float(value)
    if source not in _UNIT_DEFS or target not in _UNIT_DEFS:
        raise ValueError(f"Unsupported conversion: {from_unit!r} -> {to_unit!r}")
    source_dim, source_factor = _UNIT_DEFS[source]
    target_dim, target_factor = _UNIT_DEFS[target]
    if source_dim != target_dim:
        raise ValueError(f"Incompatible dimensions: {source} ({source_dim}) -> {target} ({target_dim})")
    return float(value) * source_factor / target_factor


@dataclass(frozen=True)
class Quantity:
    value: float
    unit: str

    def to(self, unit: str) -> "Quantity":
        return Quantity(convert(self.value, self.unit, unit), normalize_unit(unit))


def _aliases_for(units: Iterable[str]) -> dict[str, str]:
    canonical_units = {normalize_unit(unit) for unit in units}
    aliases: dict[str, str] = {}
    for alias, canonical in _ALIASES.items():
        if canonical in canonical_units:
            aliases[alias] = canonical
    for canonical in canonical_units:
        aliases[canonical.lower()] = canonical
    return aliases


def find_all_quantities(
    text: str,
    units: Iterable[str],
    *,
    canonical: Optional[str] = None,
    limit: Optional[int] = None,
) -> list[Quantity]:
    """Find numbers immediately followed by one of the supplied units."""
    normalized = normalize_expression(text)
    canonical_units = {normalize_unit(unit) for unit in units}
    aliases = _aliases_for(units)
    if not aliases:
        return []
    pattern = "|".join(re.escape(alias) for alias in sorted(aliases, key=len, reverse=True))
    regex = re.compile(
        rf"(?P<value>{NUMBER_PATTERN})\s*(?P<unit>{pattern})(?![A-Za-z0-9/^])",
        re.IGNORECASE,
    )
    results: list[Quantity] = []
    for match in regex.finditer(normalized):
        raw_unit = match.group("unit")
        try:
            unit = normalize_unit(raw_unit)
        except ValueError:
            unit = aliases.get(raw_unit.lower())
        if unit is None or unit not in canonical_units:
            continue
        value = float(match.group("value"))
        if canonical is not None:
            try:
                value = convert(value, unit, canonical)
            except ValueError:
                continue
            unit = normalize_unit(canonical)
        results.append(Quantity(value, unit))
        if limit is not None and len(results) >= limit:
            break
    return results


def find_quantity(
    text: str,
    units: Iterable[str],
    *,
    canonical: Optional[str] = None,
) -> Optional[Quantity]:
    """Return the first matching quantity, or ``None``."""
    matches = find_all_quantities(text, units, canonical=canonical, limit=1)
    return matches[0] if matches else None


def format_number(value: float, decimals: int = 6) -> str:
    """Format a number without trailing zeros or scientific notation."""
    value = float(value)
    if abs(value) < 10 ** (-(decimals + 2)):
        return "0"
    text = f"{value:.{decimals}f}".rstrip("0").rstrip(".")
    return text or "0"
