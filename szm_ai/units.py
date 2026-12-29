"""Small, dependency-free unit and quantity kernel.

This deliberately does not try to be a general units library.  It covers the
engineering dimensions SZM AI currently reasons about and keeps every
conversion explicit and testable.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Iterable, Optional

NUMBER_PATTERN = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"

_TRANSLATION = str.maketrans(
    {
        "²": "^2",
        "³": "^3",
        "·": "*",
        "×": "x",
        "−": "-",
        " ": " ",
    }
)

# canonical unit -> (dimension, factor to the dimension's base unit)
_UNIT_DEFS: dict[str, tuple[str, float]] = {
    # Distinct SI prefixes must be resolved before word/alias case folding.
    "MV": ("voltage", 1e6),
    "MA": ("current", 1e6),
    "MN": ("force", 1e6),
    "MJ": ("energy", 1e6),
    "MWh": ("energy", 3.6e9),
    "mPa": ("stress", 1e-3),
    "mHz": ("frequency", 1e-3),
    "mohm": ("resistance", 1e-3),
    # length
    "in": ("length", 0.0254),
    "ft": ("length", 0.3048),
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
    # thermal.  NOTE: "K" here is a temperature *difference* (delta), the
    # linear quantity calculators use (a 20 C difference equals a 20 K
    # difference).  Absolute temperatures need the affine helpers
    # convert_absolute_temperature(), never these linear factors: 20 °C
    # absolute is 293.15 K, which no linear factor can express.
    "K/W": ("thermal_resistance", 1.0),
    "K": ("temperature_delta", 1.0),
    "W/(m.K)": ("thermal_conductivity", 1.0),
    "J/(kg.K)": ("specific_heat", 1.0),
    "kJ/(kg.K)": ("specific_heat", 1e3),
    "W/m^2": ("heat_flux", 1.0),
    "kW/m^2": ("heat_flux", 1e3),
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
    "m/min": ("velocity", 1.0 / 60.0),
    "km/h": ("velocity", 1000.0 / 3600.0),
    # volume
    "mm^3": ("volume", 1e-9),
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
    "inch": "in",
    "inches": "in",
    "feet": "ft",
    "foot": "ft",
    "mm": "mm",
    "millimeter": "mm",
    "millimetres": "mm",
    "millimetre": "mm",
    "millimeters": "mm",
    "cm": "cm",
    "centimeter": "cm",
    "centimetre": "cm",
    "centimeters": "cm",
    "centimetres": "cm",
    "m": "m",
    "metre": "m",
    "metres": "m",
    "meter": "m",
    "meters": "m",
    "km": "km",
    "kilometer": "km",
    "kilometre": "km",
    "kilometers": "km",
    "kilometres": "km",
    "ms": "ms",
    "millisecond": "ms",
    "milliseconds": "ms",
    "s": "s",
    "sec": "s",
    "secs": "s",
    "second": "s",
    "seconds": "s",
    "min": "min",
    "minute": "min",
    "minutes": "min",
    "h": "h",
    "hr": "h",
    "hour": "h",
    "hours": "h",
    "watt": "W",
    "watts": "W",
    "kilowatt": "kW",
    "kilowatts": "kW",
    "megawatt": "MW",
    "megawatts": "MW",
    "volt": "V",
    "volts": "V",
    "ampere": "A",
    "amperes": "A",
    "amps": "A",
    "newton": "N",
    "newtons": "N",
    "kilonewton": "kN",
    "kilonewtons": "kN",
    "pascal": "Pa",
    "pascals": "Pa",
    "kilopascal": "kPa",
    "kilopascals": "kPa",
    "megapascal": "MPa",
    "megapascals": "MPa",
    "joule": "J",
    "joules": "J",
    "kilogram": "kg",
    "kilograms": "kg",
    "gram": "g",
    "grams": "g",
    "litre": "L",
    "litres": "L",
    "liter": "L",
    "liters": "L",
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
    "percent": "%",
    "%": "%",
    "m^3/h": "m^3/h",
    "m3/h": "m^3/h",
    "n.m": "N.m",
    "n*m": "N.m",
    # Space-separated and word spellings of torque.  Previously "10 N m"
    # routed to no calculator while "10 N·m" worked, because no alias
    # contained the space form.  "nm" maps to torque only as the
    # case-insensitive fallback; exact-case "Nm" is preserved in
    # normalize_unit(), and SZM has no nanometre unit to confuse it with
    # (converting "nm" to a length raises a dimension error either way).
    "n m": "N.m",
    "nm": "N.m",
    "newton metre": "N.m",
    "newton metres": "N.m",
    "newton-metre": "N.m",
    "newton-metres": "N.m",
    "newton meter": "N.m",
    "newton meters": "N.m",
    "newton-meter": "N.m",
    "newton-meters": "N.m",
    "newtonmetre": "N.m",
    "newtonmetres": "N.m",
    "newtonmeter": "N.m",
    "newtonmeters": "N.m",
    "n.mm": "N.mm",
    "n*mm": "N.mm",
    "n mm": "N.mm",
    "newton millimetre": "N.mm",
    "newton millimetres": "N.mm",
    "j/(kg.k)": "J/(kg.K)",
    "j/kg.k": "J/(kg.K)",
    "kj/(kg.k)": "kJ/(kg.K)",
    "kj/kg.k": "kJ/(kg.K)",
    "w/m^2": "W/m^2",
    "w/m2": "W/m^2",
    "kw/m^2": "kW/m^2",
    "pa s": "Pa.s",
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


_EXACT_CASE_UNITS: dict[str, str] = {
    "mΩ": "mohm",
    "Nm": "N.m",
    "Nmm": "N.mm",
}


def normalize_unit(unit: str) -> str:
    """Return the canonical spelling of a supported unit."""
    raw = normalize_expression(unit).strip()
    cleaned = raw.replace(" ", "")
    # Preserve exact case for units whose symbols differ only by case (mW/MW,
    # kPa/MPa, Nm, etc.) before falling back to the case-insensitive alias table.
    if cleaned in _UNIT_DEFS:
        return cleaned
    if cleaned in _EXACT_CASE_UNITS:
        return _EXACT_CASE_UNITS[cleaned]
    # Try the spaceless form ("N m" -> "Nm", "kg / m^3" -> "kg/m^3") and the
    # single-spaced lowercase form ("newton metres") against the alias table.
    for key in (cleaned.lower(), " ".join(raw.split()).lower()):
        if key in _ALIASES:
            return _ALIASES[key]
    raise ValueError(f"Unsupported unit: {unit!r}")


def dimension(unit: str) -> str:
    return _UNIT_DEFS[normalize_unit(unit)][0]


def canonical_quantity(value: str, unit: str, target: str) -> "Quantity":
    """Use decimal scaling before rounding labelled design inputs to float."""
    source, dest = normalize_unit(unit), normalize_unit(target)
    if dimension(source) != dimension(dest):
        raise ValueError(f"Expected {dimension(dest)}, received {unit}")
    number = Decimal(value)
    if not number.is_finite() or abs(number.adjusted()) > 30:
        raise ValueError("Input outside numeric range")
    # Check the supplied significand *before* context rounding. Otherwise a
    # microscopic interference can round to an apparently exact line fit.
    with localcontext() as ctx:
        ctx.prec = 60
        if len("".join(map(str, number.as_tuple().digits)).rstrip("0")) > 16:
            raise ValueError("Excess precision for nominal design quantity")
        scaled = number * Decimal(str(_UNIT_DEFS[source][1])) / Decimal(str(_UNIT_DEFS[dest][1]))
        if source != "rad/s" and Decimal(str(float(scaled))) != scaled:
            raise ValueError("Nominal quantity loses precision after conversion")
    return Quantity(float(scaled), dest)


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


# Absolute temperature is affine (offset 273.15), unlike a temperature
# difference which converts linearly (1 K difference == 1 °C difference).
# These helpers keep the two concepts separate so "20 °C" (absolute) can
# never be silently treated as a 20 K difference or vice versa.
_ABSOLUTE_ZERO: dict[str, float] = {"K": 0.0, "°C": -273.15, "°F": -459.67}
_ABSOLUTE_ALIASES = {"k": "K", "kelvin": "K", "°c": "°C", "degc": "°C", "celsius": "°C",
                     "°f": "°F", "degf": "°F", "fahrenheit": "°F"}


def _absolute_unit(unit: str) -> str:
    key = normalize_expression(unit).strip().lower()
    if key in _ABSOLUTE_ALIASES:
        return _ABSOLUTE_ALIASES[key]
    raise ValueError(f"Unsupported absolute temperature unit: {unit!r}")


def convert_absolute_temperature(value: float, from_unit: str, to_unit: str) -> float:
    """Convert an absolute temperature (°C / K / °F), enforcing absolute zero."""
    source = _absolute_unit(from_unit)
    target = _absolute_unit(to_unit)
    v = float(value)
    if v < _ABSOLUTE_ZERO[source]:
        raise ValueError(f"Temperature below absolute zero: {value} {from_unit}")
    if source == target:
        return v
    kelvin = {"K": v, "°C": v + 273.15, "°F": (v - 32.0) * 5.0 / 9.0 + 273.15}[source]
    if target == "K":
        return kelvin
    if target == "°C":
        return kelvin - 273.15
    return (kelvin - 273.15) * 9.0 / 5.0 + 32.0


def convert_temperature_difference(value: float, from_unit: str, to_unit: str) -> float:
    """Convert a temperature *difference* linearly (K and °C differences match)."""
    source_key = normalize_expression(from_unit).strip().lower()
    target_key = normalize_expression(to_unit).strip().lower()
    factors = {"k": 1.0, "°c": 1.0, "degc": 1.0, "celsius": 1.0,
               "°f": 5.0 / 9.0, "degf": 5.0 / 9.0, "fahrenheit": 5.0 / 9.0}
    if source_key not in factors or target_key not in factors:
        raise ValueError(
            f"Unsupported temperature-difference units: {from_unit!r} -> {to_unit!r}"
        )
    return float(value) * factors[source_key] / factors[target_key]


def supported_units() -> tuple[str, ...]:
    """Canonical units available for linear (same-dimension) conversion."""
    return tuple(_UNIT_DEFS)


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


def _flexible_unit_pattern(alias: str) -> str:
    """Regex for one unit alias tolerating equivalent notation.

    Separators between unit parts are flexible: "N m", "N·m" (already
    translated to "N*m"), "N.m", "Nm" and "newton metres" all match torque;
    "kg / m^3" matches density; "Pa s" matches viscosity.  This is the fix
    for the observed weakness where "10 N m" matched no calculator while
    "10 N·m" did.
    """
    out: list[str] = []
    for ch in alias:
        if ch == " ":
            out.append(r"\s+")
        elif ch == ".":
            out.append(r"(?:\.|\s+)?")
        elif ch == "*":
            out.append(r"(?:\*|\s+)?")
        elif ch == "/":
            out.append(r"\s*/\s*")
        elif ch == "^":
            out.append(r"\^")
        else:
            out.append(re.escape(ch))
    return "".join(out)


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
    pattern = "|".join(
        _flexible_unit_pattern(alias) for alias in sorted(aliases, key=len, reverse=True)
    )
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
