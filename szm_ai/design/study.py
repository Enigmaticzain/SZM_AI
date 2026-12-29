"""Publish a bounded study through the standard deterministic design contract."""
from decimal import localcontext

from ..contracts import Calculation
from .bounded_models import EQUATIONS, MODELS, UNITS_OUT
from .graph import Inconclusive
from .requirements import UNITS
from .search import Domain, display, ranks, score


def report(domain, selection):
    inputs = domain.inputs(selection)
    metrics = domain.evaluate(inputs, selection)
    nominal, rejected, scores = score(domain, metrics, inputs, False)
    bounded, failures, robust = score(domain, metrics, inputs, True) if domain.dev else (nominal, rejected, scores)
    if not failures and rejected:
        raise Inconclusive("A guaranteed design failed nominal validation")
    bad_geometry = "envelope_slack" in metrics and metrics["envelope_slack"].lo < 0
    classification = ("infeasible" if rejected else "conditionally_feasible" if failures else
                      "guaranteed_feasible" if domain.dev else "nominally_feasible")
    entry = dict(parameters={k: display(c.value) for k, c in selection.items()},
                 input_bounds={k: b.record() for k, b in inputs.items()},
                 performance={k: b.record() for k, b in metrics.items()
                              if not bad_geometry or k not in {"mass", "volume", "reduction", "cost"}},
                 nominal={k: float(b.mid) for k, b in metrics.items()},
                 classification=classification, nominal_constraints=nominal, constraints=bounded,
                 nominal_failures=rejected, failures=failures,
                 reason=", ".join(failures) if failures else "All declared limits met",
                 nominal_objectives={k: float(v) for k, v in scores.items()},
                 objectives={k: float(v) for k, v in robust.items()})
    if "clearance" in metrics:
        c = metrics["clearance"]
        entry.update(interference_possible=c.lo < 0, interference_certain=c.hi < 0)
    return entry, {} if rejected else scores, {} if failures else robust


def solve(a):
    with localcontext() as ctx:
        ctx.prec = 96
        return _solve(a)


def _solve(a):
    r = a.req
    domain = Domain(r)
    family = domain.family
    _, assumptions, followup = MODELS[family]
    a.source("szm-ai/bounded-1/"+family, assumptions, followup)
    a.followup.append(followup)
    r.objective = " then ".join(domain.objectives)
    bounded = bool(domain.dev)
    r.uncertainty.append("Independent closed intervals. Unspecified inputs exact. No distribution assumed."
                         if bounded else "Nominal study only. Confirm production tolerances before manufacture.")
    rows, nominal, robust = [], {}, {}
    for i, selection in enumerate(domain.selections()):
        row, scores, safe = report(domain, selection)
        row["index"] = i
        rows.append(row)
        if scores:
            nominal[i] = scores
        if safe:
            robust[i] = safe
    best_nominal, nominal_front = ranks(nominal)
    best, front = ranks(robust) if bounded else (best_nominal, nominal_front)
    for row in rows:
        i = row["index"]
        row["nominal_dominated"] = i not in nominal_front if i in nominal else None
        row["dominated"] = i not in front if i in robust else None
    continuous = domain.continuous
    if continuous:
        a.verify("Analytic nominal window agrees with forward endpoint substitution",
                 domain.empty == (best is None))
    a.verify("Inventory coverage and monotone endpoint reconstruction", len(rows) == domain.count)
    a.verify("Closed extrema enclose each nominal prediction",
             all(lo <= mid <= hi for row in rows for lo, mid, hi in row["performance"].values()))
    # Cross-check ranking without the sweep, including priority order and tie handling.
    checks = [(nominal, best_nominal)]
    if bounded:
        checks.append((robust, best))
    for candidates, winner in checks:
        def preference(index):
            values = candidates[index]
            return tuple(values[k] if k.startswith("min_") else -values[k] for k in domain.objectives)
        a.verify("Lexicographic optimum over feasible inventory",
                 winner == min(candidates, key=preference, default=None))
    if best is not None:
        a.verify("Selected design is nondominated and all constraints pass",
                 best in front and all(c["satisfied"] for c in rows[best]["constraints"]))
    witness = best if best is not None else best_nominal
    selected = rows[witness if witness is not None else 0]
    a.constraints = selected["constraints"]
    a.alternatives = rows
    original = {key: float(value.mid) for key, value in domain.original.items()}
    original_inputs = {k: float(v.mid) for k, v in domain.params.items()}
    for key, val in original.items():
        if key in EQUATIONS[family]:
            a.graph.trace.append(Calculation("original_"+key, EQUATIONS[family][key],
                                             val, UNITS_OUT[key], original_inputs))
    nominal_inputs = {k: b[1] for k, b in selected["input_bounds"].items()}
    for key, value in selected["nominal"].items():
        if key in EQUATIONS[family]:
            a.graph.trace.append(Calculation(key, EQUATIONS[family][key], value, UNITS_OUT[key], nominal_inputs))
    a.predictions = {key: [value, UNITS_OUT[key]] for key, value in selected["nominal"].items()}
    if best is not None:
        for key, val in selected["parameters"].items():
            if key in r.known:
                a.change(key, val)
            else:
                a.proposals.append(dict(parameter=key, original=r.material if key == "material" else None,
                                        proposed=val, unit="choice"))
    study = dict(schema="szm-manufacturing/1.0", original=original, input_units={k: UNITS[k] for k in domain.params},
                 output_units={k: UNITS_OUT[k] for k in EQUATIONS[family].keys() | domain.params.keys()
                               if k in UNITS_OUT}, equations=EQUATIONS[family],
                 provenance={"inventory": "user_supplied", "performance": "derived", "selection": "optimized"},
                 band_order=["minimum", "nominal", "maximum"],
                 deviations={k: list(map(float, pair)) for k, pair in domain.dev.items()},
                 domain="continuous common diameter" if continuous else "supplied Cartesian product",
                 algorithm="monotone inverse and forward substitution" if continuous else "exact enumeration",
                 convergence="completed", evaluated=len(rows), solver_calls=1, priorities=domain.objectives,
                 numerical_policy="96-digit decimal. No feasibility slack. Round-trip the proposed value.",
                 optimality="minimum by monotonicity" if continuous else "lexicographic within supplied rows only",
                 bounded=bounded, continuous=domain.window, best_nominal=best_nominal,
                 best_guaranteed=best if bounded else None, selected=best,
                 nominal_front=sorted(nominal_front), nondominated=sorted(front),
                 classification=selected["classification"] if best is not None else "proven_infeasible",
                 unresolved=[] if bounded else ["Finished tolerances unspecified"],
                 verification_scope="analytical model only")
    if continuous:
        study["unresolved"].append("Available manufacturing inventory unspecified")
        study["best_nominal"] = None  # ideal_minimum is the continuous nominal answer
    if best is not None and len(front) > 1:
        # Show the best competing secondary objective, independent of inventory order.
        secondary = domain.objectives[1] if len(domain.objectives) > 1 else domain.objectives[0]
        other = min(front-{best}, key=lambda i: (
            robust[i][secondary] if secondary.startswith("min_") else -robust[i][secondary], i))
        study["tradeoff"] = dict(alternative=other, selected=best,
                                 delta_from_selected={k: float(v-robust[best][k]) for k, v in robust[other].items()})
    if best is None:
        study["optimality"] = "empty feasible set in declared domain"
    study["objective_units"] = {
        k: ("relative" if k == "max_margin" or (k == "min_change" and family == "dc")
            else "mm" if k == "min_change" else UNITS_OUT[k.split("_", 1)[1]])
        for k in domain.objectives}
    a.extra["study"] = study
    summary = [f"{len(rows)} design(s) checked. Priority order: {r.objective}."]
    if family == "plate":
        summary.append(f"Reference volume {original['volume']:.14g} mm³.")
    if best is not None:
        label = ", ".join(f"{k} = {v} {UNITS.get(k, '')}".strip() for k, v in selected["parameters"].items())
        summary.append(f"{selected['classification'].replace('_', ' ').capitalize()}. {label or 'Fixed inputs'}.")
        if bounded and best != best_nominal and best_nominal is not None:
            summary.append(f"Nominal winner #{best_nominal} fails at a bound: {rows[best_nominal]['reason']}.")
        if "reduction" in selected["performance"]:
            summary.append(f"Minimum reduction {selected['performance']['reduction'][0]:.12g}%.")
        if family == "fit":
            summary.append(f"Radial clearance bounds {selected['performance']['clearance'][::2]} mm.")
        if family == "dc":
            summary.append(f"Power bounds {selected['performance']['power'][::2]} W and "
                           f"energy bounds {selected['performance']['energy'][::2]} Wh.")
        if "tradeoff" in study:
            delta = study["tradeoff"]["delta_from_selected"]
            summary.append(f"Alternative #{other} changes " + ", ".join(
                f"{k} by {v:+.6g} {study['objective_units'][k]}" for k, v in delta.items() if v) + "."
                if any(delta.values()) else f"Alternative #{other} ties on all priorities.")
        summary.append("Revalidate any rounded dimension. Forge approval required.")
        return a.finish(" ".join(summary))
    proof = ("Every supplied combination violates a declared constraint at a realizable endpoint."
             if bounded else "Every supplied combination violates a nominal constraint.")
    window = domain.window
    if window and window["conflict"] > 0:
        proof = (f"Actual diameter must reach {window['required_actual']:.15g} mm. Nominal must be at least "
                 f"{window['nominal_lower']:.15g} mm and at most {window['nominal_upper']:.15g} mm. "
                 f"The intervals miss by {window['conflict']:.12g} mm.")
        if "minimum_cap_increase_mm" in window:
            proof += f" Minimum cap increase {window['minimum_cap_increase_mm']:.12g} mm, unapplied."
    if continuous and not domain.empty:
        raise Inconclusive("No verified feasible witness")
    return a.finish(" ".join(summary+[proof, "Example violation: "+selected["reason"]+"."]), proof=proof)
