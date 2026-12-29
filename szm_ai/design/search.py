"""Deterministic search over a finite inventory or one analytic diameter interval."""
from dataclasses import dataclass
from decimal import Decimal as D
from itertools import product
from math import inf, nextafter, prod

from .bounded_models import MODELS, UNITS_OUT, dc, diameter_window, fit, plate, point, slack
from .graph import Conflict, Inconclusive, Missing
from .inventory import (LIMITS, MAX_CANDIDATES, OBJECTIVES, UNCERTAIN, VARIABLES,
                        Band, Choice, choices, price, quantity, tolerance)
from .requirements import UNITS


def display(value):
    return float(value) if isinstance(value, D) else value


@dataclass(frozen=True)
class Constraint:
    key: str
    op: str
    bound: D

    def check(self, metric, bounded):
        value = metric.mid
        if bounded:
            value = metric.lo if self.op == ">=" else metric.hi
        margin = value-self.bound if self.op == ">=" else self.bound-value
        if self.key in {"mass", "reduction"} and margin and abs(margin) < max(
                abs(self.bound), abs(value), D(1))*D("1e-65"):
            raise Inconclusive("Mass constraint too close to numerical resolution")
        row = dict(parameter=self.key, operator=self.op, bound=float(self.bound),
                   actual=float(value), unit=UNITS_OUT[self.key], margin=float(margin),
                   satisfied=margin >= 0)
        # Relative slack with a one-canonical-unit denominator for zero bounds.
        return row, margin/(abs(self.bound) or 1)


def make_constraints(r, v, limits):
    bounds = {}
    def add(key, side, val):
        pair = bounds.setdefault(key, {})
        if side in pair:
            val = (min if side == "max" else max)(val, pair[side])
        pair[side] = val

    if r.family == "plate":
        if "hole" in r.adjustable:
            add("hole", "min", v["hole"])
        add("envelope_slack", "min", D(0))
        for name, key, side in [("min_diameter", "hole", "min"), ("cap", "hole", "max"),
                                ("floor", "depth", "min"), ("max_thickness", "depth", "max"),
                                ("weight_limit", "mass", "max"), ("target", "reduction", "min")]:
            if name in v:
                add(key, side, v[name])
    if "bolt" in v or r.family == "fit":
        if "clearance_min" in limits and "clearance" in v and limits["clearance_min"] != v["clearance"]:
            raise Conflict("Conflicting radial clearance limits")
        add("clearance", "min", limits.get("clearance_min", v.get("clearance", D(0))))
    for name, val in limits.items():
        key, side = name.rsplit("_", 1)
        add(key, side, val)
    for key, pair in bounds.items():
        if pair.get("min", -inf) > pair.get("max", inf):
            raise Conflict(f"Empty {key} range")
    return [Constraint(k, ">=" if side == "min" else "<=", b)
            for k, pair in bounds.items() for side, b in pair.items()]


class Domain:
    def __init__(self, r):
        spec, family = r.study, r.family
        if family not in MODELS or spec.keys()-{"choices", "tolerances", "limits", "objectives", "cost_per_kg", "provenance"}:
            raise ValueError("Unsupported manufacturing fields or model")
        for group, allowed in [("choices", VARIABLES[family]), ("tolerances", UNCERTAIN[family]),
                               ("limits", LIMITS[family])]:
            data = spec.get(group, {})
            if not isinstance(data, dict) or data.keys()-allowed:
                raise ValueError(f"Unknown {family} {group} or invalid structure")
        if r.adjustable - VARIABLES[family]:
            raise ValueError("Unsupported adjustable variables")
        r.require(*MODELS[family][0].split())
        provenance = spec.get("provenance", {})
        if not isinstance(provenance, dict) or provenance.keys()-r.known.keys():
            raise ValueError("Provenance requires known parameters")
        for key, record in provenance.items():
            if (not isinstance(record, dict) or record.keys() != {"kind", "reference"}
                    or record["kind"] not in ("measured", "assumed", "estimated", "verified_source", "user_supplied")
                    or not isinstance(record["reference"], str) or not record["reference"].strip()):
                raise ValueError("Expected origin and a nonempty source reference")
            r.origins[key].update(provenance=record["kind"], declared_reference=record["reference"])
        self.family = family
        self.variables = sorted(r.adjustable)
        self.v = v = {k: D(str(q.value)) for k, q in r.known.items()}
        limits = {k: quantity(val, LIMITS[family][k]) for k, val in spec.get("limits", {}).items()}
        self.dev = {k: tolerance(val, UNITS[k]) for k, val in spec.get("tolerances", {}).items()}
        r.require(*self.dev)
        raw = spec.get("choices", {})
        if raw.keys()-r.adjustable:
            raise Conflict("Inventory supplied for a variable without adjustment permission")
        if "choices" in spec and not raw:
            raise Missing("manufacturing choices")
        self.stock = {k: choices(k, rows) for k, rows in raw.items()}
        self.continuous = r.adjustable == {"hole"} and not raw
        if not self.continuous and r.adjustable-raw.keys():
            raise Missing(*("inventory for "+key for key in sorted(r.adjustable-raw.keys())))
        default = ["min_hole"] if r.adjustable == {"hole"} else ["min_change"]
        self.objectives = o = spec.get("objectives", default)
        if (not isinstance(o, list) or not o or not all(isinstance(x, str) for x in o)
                or len(set(o)) != len(o) or set(o)-OBJECTIVES[family]-{"min_change", "max_margin"}):
            raise ValueError("Unsupported or duplicate objective")
        if self.continuous and o not in (["min_hole"], ["min_change"]):
            raise ValueError("Continuous diameter supports minimum enlargement only")
        self.rate = price(spec.get("cost_per_kg"))
        if "cost_per_kg" in spec and (family != "plate" or "material" in raw or self.rate is None):
            raise ValueError("Use one supplied price per material, or one fixed plate price")
        if family == "plate":
            if r.labels.get("task") != "reduce mass" or "changed_hole" in v:
                raise ValueError("Manufacturing plate studies require a common-hole mass objective")
            r.require("target")
            if not r.adjustable:
                raise Missing("permitted change")
            if "hole" in self.variables:
                r.require("cap")
            if "clearance" in v or "clearance_max" in limits or "max_clearance" in o:
                r.require("bolt")
            if ("material" in raw or "weight_limit" in v or self.rate is not None or
                    set(o) & {"min_mass", "min_cost"}):
                r.require("density")
            if "min_cost" in o:
                if self.rate is None and "material" not in raw:
                    raise Missing("supplied material cost per kg")
                if any(c.price is None for k in ("material", "process") for c in self.stock.get(k, [])):
                    raise Missing("prices for all material and process alternatives")
        self.rules = make_constraints(r, v, limits)
        if "max_margin" in o and not self.rules:
            raise Missing("constraint for maximum margin")
        self.params = {k: point(v[k]) for k in UNCERTAIN[family] if k in v}
        if family == "plate" and slack(self.params).mid < 0:
            raise ValueError("Reference holes overlap or break out")
        self.original = self.evaluate(self.params, {}, baseline=True)
        self.reference = {**self.params, **self.original}
        self.window = None
        self.empty = False
        if (r.adjustable == {"hole"} and not self.dev.keys()-{"hole"}
                and not limits.keys()-{"clearance_max"} and not v.keys() & {"floor", "max_thickness"}):
            self.lower, self.upper, self.window = diameter_window(v, self.dev.get("hole", (D(0), D(0))), limits)
            if self.continuous:
                self.empty = self.lower > self.upper
                # The best endpoint serves as a witness on infeasibility. Recheck in forward arithmetic.
                size = self.upper if self.empty else self.lower
                trial = float(size)
                if D(str(trial)) < size and not self.empty:
                    trial = nextafter(trial, inf)
                if trial <= 0 or (not self.empty and D(str(trial)) > self.upper):
                    raise Inconclusive("No certifiable representable nominal witness")
                self.stock["hole"] = [Choice(D(str(trial)))]
        elif self.continuous:
            raise ValueError("Supply stock sizes for coupled dimensional bounds")
        self.count = prod(len(rows) for rows in self.stock.values())
        if self.count > MAX_CANDIDATES:
            raise Inconclusive(f"Domain has {self.count} candidates, limit {MAX_CANDIDATES}. No optimum certified.")
        r.ranges.update({k: [display(c.value) for c in rows] for k, rows in self.stock.items()})
        if self.continuous:
            r.ranges["hole"] = [float(v["hole"]), float(v["cap"]), "mm"]

    def evaluate(self, inputs, selection, baseline=False):
        if self.family == "fit":
            return fit(inputs)
        if self.family == "dc":
            return dc(inputs)
        rate = selection["material"].price if "material" in selection else self.rate
        fee = selection["process"].price if "process" in selection else D(0)
        if fee is None:
            rate = None
        reference = None if baseline else self.reference
        return plate(inputs, reference, rate, fee)

    def inputs(self, selection):
        params = self.params.copy()
        for k, c in selection.items():
            if k == "material":
                params["density"] = point(c.density)
            elif k != "process":
                params[k] = point(c.value)
        for k, (lo, hi) in self.dev.items():
            mid = params[k].mid
            params[k] = Band(mid+lo, mid, mid+hi)
        for k, b in params.items():
            if b.lo < 0 or (not b.lo and self.family != "dc"):
                raise ValueError(f"Out-of-domain {k} at lower limit")
        return params

    def selections(self):
        for row in product(*(self.stock[k] for k in self.variables)):
            yield dict(zip(self.variables, row, strict=True))


def score(domain, metrics, params, bounded):
    constraints, margins = [], []
    for rule in domain.rules:
        if rule.key in metrics:
            row, margin = rule.check(metrics[rule.key], bounded)
            constraints.append(row)
            margins.append(margin)
    failed = [f"{c['parameter']} {c['operator']} {c['bound']} {c['unit']}" for c in constraints if not c["satisfied"]]
    if not failed and len(constraints) != len(domain.rules):
        raise Inconclusive("Missing constraint result")
    scores = {}
    for objective in domain.objectives:
        if objective == "min_change":
            # Length changes add in mm. Heterogeneous DC changes are dimensionless.
            scores[objective] = sum((abs(params[k].mid-domain.v[k]) /
                                     ((abs(domain.v[k]) or 1) if domain.family == "dc" else 1)
                                     for k in domain.variables if k in params), D(0))
        elif objective == "min_hole":
            scores[objective] = params["hole"].mid
        elif objective == "max_margin":
            scores[objective] = min(margins)
        else:
            direction, key = objective.split("_")
            if key not in metrics or (bounded and key in {"cost", "volume", "mass"}
                                      and metrics["envelope_slack"].lo < 0):
                continue  # undefined after breakout
            value = metrics[key]
            scores[objective] = (value.mid if not bounded else value.lo if direction == "max" else value.hi)
    return constraints, failed, scores


def ranks(rows):
    """Lexicographic sweep. A later point cannot dominate an earlier point."""
    frontier = []
    rows_seen = set()
    best = None
    def key(pair):
        return tuple(-v if k.startswith("max_") else v for k, v in pair[1].items())
    tested = 0
    for i, scores in sorted(rows.items(), key=key):
        values = key((i, scores))
        if best is None:
            best = i
        if values in rows_seen:
            continue
        for prior in frontier:
            tested += 1
            if tested > 1_000_000:
                raise Inconclusive("Pareto comparison budget exceeded")
            if all(a <= b for a, b in zip(prior, values)):
                break
        else:
            frontier.append(values)
        rows_seen.add(values)
    good = set(frontier)
    return best, {i for i, scores in rows.items() if key((i, scores)) in good}
