"""Continuous, one-parameter optimization of a rectangular four-hole plate."""
from decimal import Decimal
from math import pi, sqrt, nextafter, inf

from .requirements import UNITS
from .model import close, dec
from .graph import Conflict, Missing, Inconclusive

PI = Decimal("3.1415926535897932384626433832795028841971693993751058209749445923078164062862089986280348253421170679")


def solid(length, width, thickness, diameter):
    """Independent forward check: subtract the four individual cylinder volumes."""
    l, w, t, d = map(dec, (length, width, thickness, diameter))
    return l*w*t - sum(PI*(d/2)**2*t for _ in range(4))


def plate(a):
    r, g = a.req, a.graph
    task = r.labels.get("task")
    if not task:
        raise Missing("plate objective")
    r.objective = task
    a.source("geometry/rectangular-prism-minus-four-cylinders",
             "Uniform unchanged material, rectangular solid, four normal through-holes. "
             "Assume a centered rectangular pattern and coaxial shanks.",
             "Nominal geometry only. Strength and stiffness remain unevaluated.")
    a.followup += ["Check edge distances, tolerances and manufacturing limits.",
                   "Obtain loads, supports and material data for strength and stiffness analysis."]
    r.require("length", "width", "depth", "pitch_x", "pitch_y", "hole")
    if task == "check nominal fit" or "clearance" in r.known:
        r.require("bolt")
    if task == "calculate mass in kg" or "weight_limit" in r.known:
        r.require("density")
    if "changed_hole" in r.known and "hole" in r.forbidden:
        raise Conflict("One hole cannot change while holes are fixed.")
    if "changed_hole" in r.known and task != "check nominal fit":
        raise ValueError("Unequal hole geometry supports only the nominal fit check.")
    if task != "reduce mass" and (r.adjustable or any(
            k in r.known for k in ("cap", "floor", "min_diameter", "max_thickness"))):
        raise ValueError("Design bounds require a mass reduction objective.")
    if task != "reduce mass" and "weight_limit" in r.known and task != "calculate mass in kg":
        raise ValueError("Mass limit needs a mass objective.")
    v = {k: q.value for k, q in r.known.items()}
    l, w, t, d = [v[k] for k in ("length", "width", "depth", "hole")]
    x, y = v["pitch_x"], v["pitch_y"]
    envelope = min(x, y, float(dec(l)-dec(x)), float(dec(w)-dec(y)))
    if max(d, v.get("changed_hole", d)) > envelope:
        raise ValueError("Hole overlap or breakout invalidates the four-cylinder model.")
    g.add("area", "mm^2", "A = L W - π d²", "length:mm width:mm hole:mm",
          lambda l, w, d: l*w - pi*d*d)
    g.add("original_volume", "mm^3", "V₀ = A t", "area:mm^2 depth:mm", lambda area, t: area*t)
    base = solid(l, w, t, d)
    goals = ["original_volume"]
    if "bolt" in v:
        g.add("original_clearance", "mm", "c₀ = (d - b)/2", "hole:mm bolt:mm", lambda d, b: (d-b)/2)
        goals.append("original_clearance")
    if task == "check nominal fit":
        name = "changed_hole" if "changed_hole" in v else "hole"
        g.add("radial_clearance", "mm", "c = (d' - b)/2", f"{name}:mm bolt:mm", lambda d, b: (d-b)/2)
        goals.append("radial_clearance")
    if "density" in v:
        g.add("mass", "kg", "m₀ = ρ V₀ 10⁻⁹", "density:kg/m^3 original_volume:mm^3", lambda p, v: p*v*1e-9)
        goals.append("mass")
    if task == "reduce mass":
        r.require("target")
        if not r.adjustable:
            raise Missing("permitted change (hole diameter or thickness)")
        if "hole" in r.adjustable:
            if "cap" not in v:
                raise Missing("maximum hole diameter")
            optimize_holes(a, goals, v, envelope)
        else:
            optimize_depth(a, goals, v)

    out = g.run(*goals)
    a.verify("Independent block minus four cylinder volumes",
             close(out["original_volume"], base) and close(out["area"], base/dec(t)))
    if "bolt" in v:
        a.verify("Reconstruct nominal hole", close(2*out["original_clearance"]+v["bolt"], d))
    if "mass" in out:
        a.verify("Density in kg/m³ from mass and volume", close(out["mass"]*1e9/float(base), v["density"]))
    if task == "reduce mass":
        return check_design(a, v, out, base, envelope)

    lines = [f"Original net volume {float(base):.12g} mm³."]
    if "mass" in out:
        lines.append(f"Original mass {out['mass']:.12g} kg.")
        if "weight_limit" in v:
            a.constrain("mass", base*dec(v["density"])/10**9, "<=", dec(v["weight_limit"]), "kg")
    if "bolt" in v:
        worst = min(d, v.get("changed_hole", d))
        gap = (dec(worst)-dec(v["bolt"]))/2
        if task == "check nominal fit":
            a.verify("All shanks, including the changed hole",
                     close(min(out["original_clearance"], out["radial_clearance"]), gap)
                     and close(v["bolt"] + 2*out["radial_clearance"], v.get("changed_hole", d)))
        ok = a.constrain("minimum radial clearance", gap, ">=", dec(v.get("clearance", 0)), "mm")
        lines.append(f"Minimum radial clearance {gap:g} mm. " +
                     ("Nominal fit." if ok else "Nominal fit rejected."))
    return a.finish(" ".join(lines), proof="The evaluated dimensions and bolt envelopes are fixed.")


def choose_size(required, upper, length, width, depth, hole, target, **options):
    """Round the analytic lower bound toward feasibility, clipped to the endpoint."""
    # High precision avoids cancellation in small changes. Independently checked
    # below by subtracting four individual cylinders and testing the resulting mass.
    l, w, t, d = map(dec, (length, width, depth, hole))
    area = l*w-PI*d*d
    allowed_area = area*(100-dec(target))/100
    if "weight_limit" in options:
        allowed_area = min(allowed_area, dec(options["weight_limit"])*10**9/(dec(options["density"])*t))
    gap = dec(options.get("bolt", 0)) + 2*dec(options.get("clearance", 0))
    lower = max(d, dec(options.get("min_diameter", 0)), gap)
    size = max(required, float(lower), float(((l*w-allowed_area)/PI).sqrt()))
    for _ in range(8):
        if size >= upper:
            return upper
        if dec(size) >= lower and l*w-PI*dec(size)**2 <= allowed_area:
            return size
        size = nextafter(size, inf)
    raise Inconclusive("Unable to certify a representable diameter.")


def choose_depth(depth, target, length, width, hole, **options):
    """Largest thickness respecting *all* upper bounds, or the limiting endpoint."""
    bound = min(dec(depth)*(100-dec(target))/100, dec(options.get("max_thickness", depth)))
    if "weight_limit" in options:
        area = dec(length)*dec(width) - PI*dec(hole)**2
        bound = min(bound, dec(options["weight_limit"])*10**9/(dec(options["density"])*area))
    value = float(bound)
    if dec(value) > bound:
        value = nextafter(value, -inf)
    return max(options.get("floor", 0), value)


def add_choice(g, name, formula, inputs, optional, choose):
    """Make every supplied constraint a real graph edge, including optional limits."""
    names = [key for key in optional if key in g.inputs]
    units = " ".join(f"{key}:{UNITS[key]}" for key in names)
    count = len(inputs.split())

    def calculate(*args):
        return choose(*args[:count], **dict(zip(names, args[count:], strict=True)))

    g.add(name, "mm", formula, inputs + " " + units, calculate)


def optimize_holes(a, goals, v, envelope):
    r, g = a.req, a.graph
    low = max(v["hole"], v.get("min_diameter", 0))
    high = min(envelope, v["cap"])
    if low > v["cap"]:
        raise Conflict("Minimum diameter or original hole exceeds the enlargement cap.")
    if low > high:
        raise ValueError("Diameter range outside the non-overlap model.")
    r.ranges["hole"] = [low, high, "mm"]
    r.objective = "Minimize common enlargement subject to mass and clearance limits"
    g.add("upper", "mm", "u = min(cap, x, y, L−x, W−y)",
          "cap:mm pitch_x:mm pitch_y:mm length:mm width:mm",
          lambda cap, x, y, l, w: min(cap, x, y, float(dec(l)-dec(x)), float(dec(w)-dec(y))))
    g.add("max_volume_reduction", "mm^3", "ΔVmax = π t (u-d)(u+d)", "depth:mm upper:mm hole:mm",
          lambda t, u, d: pi*t*(u-d)*(u+d))
    g.add("max_reduction", "%", "100 ΔVmax / V₀", "max_volume_reduction:mm^3 original_volume:mm^3",
          lambda dv, volume: 100*dv/volume)
    g.add("required_diameter", "mm", "d* = √(d² + A p/(100π))", "hole:mm area:mm^2 target:%",
          lambda d, area, p: sqrt(d*d+area*p/(100*pi)))
    add_choice(g, "diameter", "d' = min(u, max(d*, dmin, bolt + 2c, mass bound))",
               "required_diameter:mm upper:mm length:mm width:mm depth:mm hole:mm target:%",
               ("min_diameter", "bolt", "clearance", "density", "weight_limit"), choose_size)
    goals.append("max_reduction")
    g.add("remaining", "mm^3", "V' = (L W - π d'²)t", "length:mm width:mm diameter:mm depth:mm",
          lambda l, w, d, t: (l*w-pi*d*d)*t)
    if "bolt" in v:
        g.add("radial_clearance", "mm", "c' = (d' - b)/2", "diameter:mm bolt:mm", lambda d, b: (d-b)/2)
        goals.append("radial_clearance")
    add_reduction(g, goals)


def optimize_depth(a, goals, v):
    t = v["depth"]
    floor, cap = v.get("floor", 0), min(t, v.get("max_thickness", t))
    if floor > cap:
        raise Conflict("Empty thickness range.")
    if not floor and (v["target"] >= 100 or v.get("weight_limit") == 0):
        raise ValueError("The positive-thickness model excludes zero or negative thickness.")
    a.req.ranges["depth"] = [floor, cap, "mm"]
    a.req.objective = "Maximize remaining thickness subject to mass limits"
    g = a.graph
    add_choice(g, "thickness", "t' = max(tmin, min(t(1-p/100), tmax, mass bound))",
               "depth:mm target:% length:mm width:mm hole:mm",
               ("floor", "max_thickness", "weight_limit", "density"), choose_depth)
    g.add("remaining", "mm^3", "V' = A t'", "area:mm^2 thickness:mm", lambda area, t: area*t)
    add_reduction(g, goals)


def add_reduction(g, goals):
    g.add("reduction", "%", "100 (V₀ - V') / V₀", "original_volume:mm^3 remaining:mm^3",
          lambda v0, v1: 100*(v0-v1)/v0)
    goals.append("reduction")
    if "density" in g.inputs:
        g.add("remaining_mass", "kg", "m' = ρ V' 10⁻⁹", "density:kg/m^3 remaining:mm^3", lambda p, v: p*v*1e-9)
        goals.append("remaining_mass")


def check_design(a, v, out, base, envelope):
    d, t = out.get("diameter", v["hole"]), out.get("thickness", v["depth"])
    final = solid(v["length"], v["width"], t, d)
    reduction = (base-final)*100/base
    if "thickness" in out:
        reduction = (dec(v["depth"])-dec(t))*100/dec(v["depth"])
    a.verify("Forward substitution of proposed dimensions and mass ratio",
             close(out["remaining"], final) and close(out["reduction"], reduction))
    if "diameter" in out:
        high = a.req.ranges["hole"][1]
        solid_at_cap = solid(v["length"], v["width"], v["depth"], high)
        a.verify("Endpoint and inverse by forward volume balance",
                 out["upper"] == high and close(out["max_volume_reduction"], base-solid_at_cap)
                 and close(out["max_reduction"], (base-solid_at_cap)*100/base)
                 and close(solid(v["length"], v["width"], t, out["required_diameter"]),
                           base*(100-dec(v["target"]))/100))
    for name, value in (("hole", d), ("depth", t)):
        if name in a.req.adjustable:
            lo, hi, unit = a.req.ranges[name]
            a.constrain(name, value, ">=", lo, unit)
            a.constrain(name, value, "<=", hi, unit)
            a.change(name, value)
        else:
            a.constrain(name, value, "=", v[name], "mm")
            low, high = ("floor", "max_thickness") if name == "depth" else ("min_diameter", "cap")
            if low in v and high in v and v[low] > v[high]:
                raise Conflict("Contradictory fixed dimension limits")
            for key, op in ((low, ">="), (high, "<=")):
                if key in v:
                    a.constrain("fixed "+name, value, op, v[key], "mm")
    if "bolt" in v:
        gap = (dec(d)-dec(v["bolt"]))/2
        a.constrain("radial clearance", gap, ">=", dec(v.get("clearance", 0)), "mm")
        a.verify("Final fit", close(out.get("radial_clearance", out["original_clearance"]), gap))
    if "density" in v:
        mass = final*dec(v["density"])/10**9
        a.verify("Final density-volume product", close(out["remaining_mass"], mass))
        if "weight_limit" in v:
            a.constrain("remaining_mass", mass, "<=", dec(v["weight_limit"]), "kg")
    met = a.constrain("reduction", reduction, ">=", dec(v["target"]), "%")
    lines = [f"Original net volume {float(base):.13g} mm³."]
    if "diameter" in out:
        cap = a.req.ranges["hole"][1]
        factor = dec(v["depth"])*(dec(cap)**2-dec(v["hole"])**2)
        lines.append(f"With fixed thickness and material, removed volume increases with d². "
                     f"At {cap:g} mm the bound is πt(u²−d²) = {float(factor):.12g}π mm³ "
                     f"≈ {out['max_volume_reduction']:.12g} mm³ "
                     f"or {out['max_reduction']:.12g}%.")
        a.alternatives.append(dict(diameter_mm=cap, reduction_percent=out["max_reduction"],
                                   role="upper bound, not an approved change"))
        if not met and out["required_diameter"] <= envelope:
            lines.append(f"The {v['target']:g}% target alone requires at least "
                         f"{out['required_diameter']:.12g} mm, beyond the {cap:g} mm cap.")
            a.alternatives.append(dict(minimum_cap_mm=out["required_diameter"],
                                       role="continuous relaxation for reduction alone"))
        lines.append(f"Evaluated common diameter {d!r} mm.")
    else:
        lines.append(f"Fixed hole area and material give m'/m = t'/t. Evaluated thickness {t!r} mm.")
        if not met and v["target"] < 100:
            a.alternatives.append(dict(maximum_floor_mm=v["depth"]*(1-v["target"]/100),
                                       role="continuous relaxation for reduction alone"))
    lines.append(f"Reduction {float(reduction):.12g}% against {v['target']:g}% required.")
    violations = [c["parameter"] for c in a.constraints if not c["satisfied"]]
    if violations:
        # A violated candidate is proof only at the best endpoint for that constraint.
        fixed_failure = any(k.startswith("fixed ") for k in violations)
        if fixed_failure:
            return a.finish(" ".join(lines + ["Fixed dimension violates its declared limit."]),
                            proof="Changing the authorized variable cannot alter the fixed dimension.")
        if "diameter" in out and d != cap:
            raise Inconclusive("Failed candidate away from diameter bound.")
        if "thickness" in out and any(k != "radial clearance" for k in violations):
            if t != v.get("floor"):
                raise Inconclusive("Failed candidate away from thickness bound.")
        lines.append("No permitted value satisfies " + ", ".join(violations) + ".")
    else:
        # Check local optimality with a forward evaluation in the improving direction.
        # The feasible set is an interval by monotonicity. A single improving
        # feasible neighbour therefore disproves optimality at this resolution.
        var = next(iter(a.req.adjustable))
        lo, hi, _ = a.req.ranges[var]
        value = d if var == "hole" else t
        step = value*1e-10
        trial = max(lo, value-step) if var == "hole" else min(hi, value+step)
        td, tt = (trial, t) if var == "hole" else (d, trial)
        trial_volume = solid(v["length"], v["width"], tt, td)
        would_pass = (trial_volume*100 <= base*(100-dec(v["target"]))
                      and dec(td) >= dec(v.get("bolt", 0)) + 2*dec(v.get("clearance", 0))
                      and ("weight_limit" not in v or
                           trial_volume*dec(v["density"]) <= dec(v["weight_limit"])*10**9))
        a.verify("No improving feasible neighbour at relative step 1e-10", trial == value or not would_pass)
    proof = ("Every permitted hole is at most the evaluated diameter. Removed volume and "
             "radial clearance are nondecreasing in each diameter." if "diameter" in out else
             "At fixed area and density mass increases with thickness. Clearance is independent "
             "of thickness. A violated mass limit was checked at minimum thickness.")
    return a.finish(" ".join(lines), proof=proof)
