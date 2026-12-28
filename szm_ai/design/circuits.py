"""Small independently checkable models with explicit interface units."""
from math import fsum

from .graph import Missing
from .model import close, dec


def fit(a):
    r, g = a.req, a.graph
    r.objective = "Check nominal radial clearance"
    a.source("geometry/coaxial-circles", "Rigid coaxial cylinders, line-to-line fit permitted.",
             "No tolerance stack, alignment, surface or temperature allowance.")
    g.add("diametral", "mm", "D = bore - pin", "bore:mm pin:mm", lambda b, p: b-p)
    g.add("radial_clearance", "mm", "c = D/2", "diametral:mm", lambda d: d/2)
    v = g.run("radial_clearance")
    gap = dec(v["bore"])/2 - dec(v["pin"])/2
    a.verify("Radius difference and pin reconstruction",
             close(v["radial_clearance"], gap) and close(v["diametral"]+v["pin"], v["bore"]))
    limit = dec(v.get("clearance", 0))
    ok = a.constrain("radial_clearance", gap, ">=", limit, "mm")
    if not ok:
        a.alternatives.append(dict(minimum_bore_mm=float(dec(v["pin"])+2*limit),
                                   role="if bore change authorized"))
    return a.finish(f"Radial clearance {gap:g} mm. Required at least {limit:g} mm. " +
                    ("Nominal fit." if ok else "Nominal fit rejected."),
                    proof="The specified bore and pin fix the only possible nominal gap.")


def electrical(a):
    a.req.objective = "Calculate DC power and energy"
    a.source("circuits/DC-work", "Constant DC voltage and current, passive sign convention.",
             "No transients, efficiency model or AC power factor.")
    g = a.graph
    g.add("power", "W", "P = V I", "voltage:V current:A", lambda u, i: u*i)
    g.add("energy", "Wh", "E = P t/3600", "power:W duration:s", lambda p, t: p*t/3600)
    v = g.run("energy")
    charge = dec(v["current"])*dec(v["duration"])
    work = charge*dec(v["voltage"])
    a.verify("Charge × voltage in joules, average watts",
             close(v["energy"]*3600, work) and close(v["power"], work/dec(v["duration"])))
    return a.finish(f"Power {v['power']:.12g} W. Energy {v['energy']:.12g} Wh.")


def shaft(a):
    a.req.objective = "Calculate left and right support reactions"
    if not a.req.labels.get("support"):
        raise Missing("support configuration")
    a.source("https://engineeringstatics.org/Chapter_05.html",
             "Static simple supports, one downward point load, upward reactions positive. Self-weight excluded.",
             "No overhang, distributed load, bearing dynamics or stress analysis.")
    g = a.graph
    a.req.require("span", "load", "offset")
    if g.inputs["offset"].value > g.inputs["span"].value:
        raise ValueError("Point load outside support span")
    g.add("moment", "N.mm", "M = F x", "load:N offset:mm", lambda f, x: f*x)
    g.add("right", "N", "R = M/L", "moment:N.mm span:mm", lambda m, l: m/l)
    g.add("left", "N", "Lᵣ = F - R", "load:N right:N", lambda f, right: f-right)
    v = g.run("left")
    f, x, length = map(dec, [v["load"], v["offset"], v["span"]])
    a.verify("Moment balance about opposite support and vertical force balance",
             close(v["left"]*v["span"], f*(length-x)) and close(v["left"]+v["right"], f)
             and close(v["moment"], f*x))
    return a.finish(f"Upward reactions, left {v['left']:.12g} N and right {v['right']:.12g} N.")


def gears(a):
    r, g = a.req, a.graph
    r.objective = "Calculate speed and direction"
    a.source("kinematics/external-mesh", "Simple external train, one gear per parallel shaft, same viewing side.",
             "Ideal rolling at pitch circles. No compound trains, tooth qualification or load analysis.")
    for key in ("mesh", "count", "direction"):
        if key not in r.labels:
            raise Missing({"mesh": "gear type", "count": "ordered tooth counts",
                           "direction": "input direction (CW or CCW)"}[key])
    count = r.labels["count"]
    prior = "speed"
    for i in range(1, count):
        name = f"mesh{i}"
        g.add(name, "rpm", "ωᵢ = −ωᵢ₋₁ zᵢ₋₁/zᵢ", f"{prior}:rpm z{i-1}:count z{i}:count",
              lambda omega, driver, driven: -omega*driver/driven)
        prior = name
    g.add("output_speed", "rpm", "speed = |ωlast|", f"{prior}:rpm", abs)
    v = g.run("output_speed")
    same = v[prior] > 0
    initial = r.labels["direction"]
    direction = initial if same else {"CW": "CCW", "CCW": "CW"}[initial]
    a.predictions["direction"] = direction
    rate = dec(v["speed"])*dec(v["z0"])
    a.verify("Idler cancellation, equal tooth passage rates and reversal parity",
             all(close(v[f"mesh{i}"]*v[f"z{i}"], (-1)**i*rate) for i in range(1, count))
             and close(v["output_speed"]*v[f"z{count-1}"], rate)
             and (direction == initial) == (count % 2 == 1))
    return a.finish(f"{count-1} external meshes. Output {v['output_speed']:.12g} rpm {direction}.")


def thermal(a):
    r, g = a.req, a.graph
    r.objective = "Calculate series thermal resistance and temperature rise"
    a.source("https://openstax.org/books/university-physics-volume-2/pages/1-6-mechanisms-of-heat-transfer",
             "Steady heat flow through a single series path with constant positive resistances.",
             "Temperature difference only. No parallel heat paths or transient response.")
    if not r.labels.get("count"):
        raise Missing("series resistances")
    stages = [f"r{i}" for i in range(r.labels["count"])]
    g.add("total_resistance", "K/W", "R = Σ Rᵢ", " ".join(f"{k}:K/W" for k in stages), lambda *xs: fsum(xs))
    g.add("rise", "K", "ΔT = P R", "power:W total_resistance:K/W", lambda power, r: power*r)
    v = g.run("rise")
    rise = sum(dec(v["power"])*dec(v[k]) for k in stages)
    a.verify("Sum of individual temperature drops",
             close(v["rise"], rise) and close(v["total_resistance"], sum(dec(v[k]) for k in stages)))
    if "limit" in v:
        a.constrain("rise", rise, "<=", dec(v["limit"]), "K")
    return a.finish(f"Total resistance {v['total_resistance']:.12g} K/W. Rise {rise:g} K.",
                    proof="The given heat flow and series path uniquely determine the rise.")
