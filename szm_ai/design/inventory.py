"""Closed, unit-checked manufacturing vocabulary. No supplier data or user code."""
from dataclasses import dataclass
from decimal import Decimal as D
import re

from ..units import NUMBER_PATTERN, canonical_quantity
from .graph import Conflict, Missing
from .requirements import Q, UNITS

VARIABLES = {
    "plate": {"hole", "depth", "pitch_x", "pitch_y", "material", "process"},
    "fit": {"bore", "pin"},
    "dc": {"voltage", "current", "duration"},
}
UNCERTAIN = {k: v - {"material", "process"} for k, v in VARIABLES.items()}
UNCERTAIN["plate"] = UNCERTAIN["plate"] | {"length", "width", "bolt", "density"}
NAMES = {"hole diameter": "hole", "hole diameters": "hole", "holes": "hole",
         "thickness": "depth", "thicknesses": "depth", "shaft": "pin"}
LIMITS = {
    "plate": {"clearance_max": "mm", "pitch_x_min": "mm", "pitch_x_max": "mm",
              "pitch_y_min": "mm", "pitch_y_max": "mm"},
    "fit": {"clearance_min": "mm", "clearance_max": "mm"},
    "dc": {"power_max": "W", "power_min": "W", "energy_max": "Wh", "energy_min": "Wh"},
}
OBJECTIVES = {
    "plate": {"min_mass", "min_volume", "max_clearance", "min_cost", "min_hole"},
    "fit": {"max_clearance"},
    "dc": {"min_power", "max_energy"},
}
MAX_CANDIDATES = 4096


def name(raw):
    raw = raw.strip().lower()
    return NAMES.get(raw, raw)


def declare(spec, field, key, value):
    group = spec.setdefault(field, {})
    if not isinstance(group, dict):
        raise ValueError(f"Expected a mapping for {field}")
    if key in group:
        raise Conflict(f"Duplicate {field} for {key}")
    group[key] = value


def clause(r, text, correction):
    """Parse optional clauses into the same representation as structured requests."""
    def match(pattern):
        return re.fullmatch(pattern, text, re.I)

    spec = r.study
    if m := match(r"adjust (.+)"):
        if r.adjustable or correction:
            raise Conflict("Specify a single set of authorized variables")
        r.adjustable.update(name(key) for key in m[1].split("|"))
        r.labels["joint"] = True
    elif m := match(r"available (?:nominal )?(?:finished )?(hole diameters|holes|thicknesses|[a-z_]+)\s*:?\s+(.+)"):
        items = [i.strip() for i in m[2].split("|")]
        last = re.fullmatch(Q, items[-1])
        if not last:
            raise Missing("labelled stock sizes")
        declare(spec, "choices", name(m[1]),
                [i+" "+last[2] if re.fullmatch(NUMBER_PATTERN, i) else i for i in items])
    elif m := match(r"apply independent (.+) finished[- ]diameter tolerances to the four modified holes"):
        declare(spec, "tolerances", "hole", m[1])
    elif m := match(r"([a-z_ ]+) tolerance (.+)"):
        declare(spec, "tolerances", name(m[1]), m[2])
    elif m := match(r"(minimum|maximum) (power|energy|radial clearance|pitch_x|pitch_y) (.+)"):
        if text.lower().startswith("minimum radial clearance"):
            return False  # handled by existing requirement parser
        key = m[2].lower().replace("radial ", "")+"_"+m[1][:3].lower()
        declare(spec, "limits", key, m[3])
    elif m := match(r"objectives? (.+)"):
        if "objectives" in spec:
            raise Conflict("Duplicate objectives")
        spec["objectives"] = [i.strip().lower() for i in m[1].split(">")]
    else:
        return False
    if correction:
        raise Conflict("Supply one revised manufacturing specification")
    r.labels["study"] = True
    return True


def quantity(text, unit):
    m = re.fullmatch(Q, text.strip()) if isinstance(text, str) else None
    if not m:
        raise ValueError(f"Expected a labelled quantity in {unit} or compatible units")
    # Wh can have a recurring decimal for a finite joule input. Divide using
    # the same precision and operation as charge × voltage in the forward model.
    if unit == "Wh":
        q = D(str(canonical_quantity(m[1], m[2], "J").value))/3600
    else:
        q = D(str(canonical_quantity(m[1], m[2], unit).value))
    if q and not D("1e-12") <= abs(q) <= D("1e12"):
        raise ValueError("Manufacturing quantity outside numeric domain")
    return q


@dataclass(frozen=True)
class Band:
    """Closed independent bounds in canonical units, including the nominal point."""
    lo: D
    mid: D
    hi: D

    def record(self):
        return [float(self.lo), float(self.mid), float(self.hi)]


def tolerance(value, unit):
    if isinstance(value, str):
        text = value.strip().replace("+/-", "±").replace("−", "-")
        if text.startswith("±"):
            half = quantity(text[1:], unit)
            if half < 0:
                raise ValueError("Negative tolerance")
            return -half, half
        m = re.fullmatch(rf"({NUMBER_PATTERN})\s*/\s*{Q}", text)
        if m:
            value = [m[1]+" "+m[3], m[2]+" "+m[3]]
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Supply ±half-width or signed lower and upper deviations")
    lo, hi = (quantity(v, unit) for v in value)
    if lo > 0 or hi < 0:
        raise Conflict("Signed deviations must enclose zero")
    return lo, hi


@dataclass(frozen=True)
class Choice:
    """One labelled stock value, material or process, with optional supplied price."""
    value: D | str
    density: D | None = None
    price: D | None = None


def price(value):
    if value is None:
        return None
    if type(value) not in (int, float) or not 0 <= value <= 1e12:
        raise ValueError("Expected a nonnegative price in common currency units")
    return D(str(value))


def choices(key, rows):
    if not isinstance(rows, list) or not rows:
        raise Missing("nonempty inventory for "+key)
    if len(rows) > MAX_CANDIDATES:
        from .graph import Inconclusive
        raise Inconclusive("Inventory exceeds the supported search budget")
    result = []
    for row in rows:
        if key not in ("material", "process"):
            result.append(Choice(quantity(row, UNITS[key])))
            continue
        material = key == "material"
        fields = {"name", "density", "cost_per_kg"} if material else {"name", "cost"}
        if (not isinstance(row, dict) or row.keys()-fields or not isinstance(row.get("name"), str)
                or not row["name"].strip() or len(row["name"]) > 100):
            raise ValueError(f"Invalid {key} choice")
        if material and "density" not in row:
            raise Missing("density for "+row["name"])
        density = quantity(row["density"], "kg/m^3") if material else None
        if material and density <= 0:
            raise ValueError("Nonpositive material density")
        result.append(Choice(row["name"], density, price(row.get("cost_per_kg" if material else "cost"))))
    if len({c.value for c in result}) != len(result):
        raise Conflict(f"Duplicate inventory value for {key}")
    return result
