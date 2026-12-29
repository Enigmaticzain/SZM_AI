"""Extrema for independent rectangular input sets. All comparisons use decimal values."""
from decimal import Decimal as D

from .graph import Inconclusive
from .inventory import Band
from .plate import PI, solid

UNITS_OUT = {"volume": "mm^3", "mass": "kg", "reduction": "%", "clearance": "mm",
             "diametral": "mm", "power": "W", "energy": "Wh", "cost": "currency units",
             "envelope_slack": "mm", "hole": "mm", "depth": "mm", "pitch_x": "mm", "pitch_y": "mm"}
EQUATIONS = {
    "plate": {"volume": "V = (LW − πd²)t", "mass": "m = ρV / 10⁹",
              "reduction": "100(1 − m/m₀)", "clearance": "c = (d − bolt)/2",
              "envelope_slack": "min(x, y, L−x, W−y) − d",
              "cost": "m × supplied rate + supplied process cost"},
    "fit": {"diametral": "bore − pin", "clearance": "(bore − pin)/2"},
    "dc": {"power": "P = VI", "energy": "E = VIt / 3600"},
}
MODELS = {
    "plate": ("length width depth hole pitch_x pitch_y", "Centered rectangle, four normal through-holes. "
              "Coaxial bolts follow the pattern. Reference inputs exact. Tangency allowed.",
              "Verify edge ligaments, alignment, process capability, loads, strength, stiffness and fatigue."),
    "fit": ("bore pin", "Rigid coaxial cylinders. Signed radial limits. Line fit allowed by default.",
            "Verify form, alignment, temperature, lubrication and functional fit."),
    "dc": ("voltage current duration", "Constant nonnegative DC voltage and current over the stated time.",
           "Verify operating transients, heating, instrumentation and actual load."),
}


def point(value):
    return Band(value, value, value)


def gap(bore, pin):
    return Band(bore.lo-pin.hi, bore.mid-pin.mid, bore.hi-pin.lo)


def endpoints(b):
    return b.lo, b.mid, b.hi


def fit(inputs):
    delta = gap(inputs["bore"], inputs["pin"])
    radial = Band(*(x/2 for x in endpoints(delta)))
    if radial.lo != inputs["bore"].lo/2-inputs["pin"].hi/2 or radial.hi != inputs["bore"].hi/2-inputs["pin"].lo/2:
        raise Inconclusive("Radius reconstruction failed")
    return {"clearance": radial, "diametral": delta}


def dc(inputs):
    triples = list(zip(*(endpoints(inputs[k]) for k in ("voltage", "current", "duration"))))
    power = Band(*(v*i for v, i, _ in triples))
    energy = Band(*(p*t/3600 for p, (_, _, t) in zip(endpoints(power), triples)))
    for (v, i, t), p, e in zip(triples, endpoints(power), endpoints(energy)):
        work = (i*t)*v
        if p*t != work or e != work/3600:
            raise Inconclusive("Charge and work reconstruction failed")
    return {"power": power, "energy": energy}


def volumes(inputs):
    # All four holes may reach the same extreme independently. No statistical assumptions.
    lengths, widths, depths, holes = (endpoints(inputs[k]) for k in ("length", "width", "depth", "hole"))
    values = []
    for l, w, t, d in zip(lengths, widths, depths, reversed(holes)):
        v = (l*w-PI*d*d)*t
        if abs(v-solid(l, w, t, d)) > abs(v)*D("1e-68"):
            raise Inconclusive("Four-cylinder substitution failed")
        values.append(v)
    return Band(*values)


def slack(inputs):
    x, y, l, w, d = (inputs[k] for k in ("pitch_x", "pitch_y", "length", "width", "hole"))
    low = min(x.lo, y.lo, l.lo-x.hi, w.lo-y.hi)-d.hi
    mid = min(x.mid, y.mid, l.mid-x.mid, w.mid-y.mid)-d.mid
    # Maximize min(pitch, length-pitch) by clamping the midpoint to the pitch range.
    def best(size, pitch):
        center = min(pitch.hi, max(pitch.lo, size.hi/2))
        return min(center, size.hi-center)
    return Band(low, mid, min(best(l, x), best(w, y))-d.lo)


def plate(inputs, reference, rate=None, fee=None):
    m = {k: inputs[k] for k in ("hole", "depth", "pitch_x", "pitch_y")}
    m["envelope_slack"] = slack(inputs)
    if "bolt" in inputs:
        m["clearance"] = Band(*(x/2 for x in endpoints(gap(inputs["hole"], inputs["bolt"]))))
    # If the cylinder model breaks down, retain geometry evidence only for invalid extrema.
    if m["envelope_slack"].mid < 0:
        return m
    if m["envelope_slack"].lo < 0:
        inputs = {k: point(v.mid) for k, v in inputs.items()}
    m["volume"] = volumes(inputs)
    if "density" in inputs:
        m["mass"] = Band(*(v*r/D("1e9") for v, r in zip(endpoints(m["volume"]), endpoints(inputs["density"]))))
        if rate is not None:
            m["cost"] = Band(*(x*rate+(fee or 0) for x in endpoints(m["mass"])))
    if reference:
        key = "mass" if "mass" in m else "volume"
        base = reference[key].mid
        remaining = endpoints(m[key])
        # Cancel identical cross sections before comparing thickness or material at equality.
        if all(inputs[k] == reference[k] for k in ("hole", "length", "width")):
            base = reference["depth"].mid*reference.get("density", point(D(1))).mid
            remaining = tuple(t*rho for t, rho in zip(endpoints(inputs["depth"]),
                                                       endpoints(inputs.get("density", point(D(1))))))
        m["reduction"] = Band(*((base-v)*100/base for v in reversed(remaining)))
    return m


def diameter_window(v, dev, limits):
    """Analytic nominal interval for the fixed-material one-variable problem."""
    l, w, d, t = (v[k] for k in ("length", "width", "hole", "depth"))
    x, y = v["pitch_x"], v["pitch_y"]
    area = l*w-PI*d*d
    target = area*(100-v["target"])/100
    if "weight_limit" in v:
        target = min(target, v["weight_limit"]*D("1e9")/(v["density"]*t))
    required = max(d, v.get("min_diameter", 0), v.get("bolt", 0)+2*v.get("clearance", 0),
                   ((l*w-target)/PI).sqrt() if target < area else d)
    geometric = min(x, y, l-x, w-y)
    if "clearance_max" in limits:
        geometric = min(geometric, v["bolt"]+2*limits["clearance_max"])
    upper = min(v["cap"], geometric)
    lo, hi = dev
    lower_nominal, upper_nominal = required-lo, upper-hi
    deficit = max(D(0), lower_nominal-upper_nominal)
    data = dict(unit="mm", required_actual=float(required), maximum_actual=float(upper),
                ideal_minimum=float(required) if required <= upper else None,
                nominal_lower=float(lower_nominal), nominal_upper=float(upper_nominal),
                full_width=float(hi-lo), conflict=float(deficit),
                derivation="d_nom + lower deviation ≥ required actual. d_nom + upper deviation ≤ ceiling.",
                relaxation_applied=False)
    if deficit and required+hi-lo <= geometric:
        data["minimum_cap_increase_mm"] = float(deficit)
        data["relaxed_cap_mm"] = float(required+hi-lo)
    if deficit and required <= upper:
        data["maximum_full_width_mm"] = float(upper-required)
        data["maximum_symmetric_half_width_mm"] = float((upper-required)/2)
    return lower_nominal, upper_nominal, data
