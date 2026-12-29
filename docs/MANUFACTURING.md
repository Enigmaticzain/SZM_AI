# Choosing manufactured dimensions

The engineering assistant can choose finished sizes, evaluate independent
dimensional bounds and explain why a smaller stock size fails. The same
interface checks a shaft fit and a constant DC load. All inventories in this
guide are synthetic. No supplier or standards claim is attached to them.

## Try the plate

Run from the repository root with Python 3.11 or newer. The deterministic
path needs only the standard library. No training, network or service is needed.

```bash
python3 -m szm_ai --json "Plate 100 x 60 x 10 mm. Pattern 80 x 40 mm. Four 9 mm holes. Bolts 8 mm. Reduce mass by 1%. Only enlarge holes to at most 10 mm. Available hole diameters 9.95 | 9.96 | 9.97 | 9.98 | 10 mm. Hole tolerance ±0.01 mm."
python3 -m forge_integration.manufacturing_demo
python3 -m forge_integration.manufacturing_demo --json
```

The CLI, desktop question field and reference client enter through
`SzmAI → InspectionPart → EngineeringPart → design.analyze`. Inspection keeps
priority. A recognized design refusal ends deterministic routing. The original
one-variable and nominal graphs remain available. A study adds the typed
[choice grammar](../szm_ai/design/inventory.py), [physical bounds](../szm_ai/design/bounded_models.py),
[search](../szm_ai/design/search.py) and [decision record](../szm_ai/design/study.py).
The [prior guide](DESIGN_REASONING.md) describes #3. Its case letters refer to
a different demonstration.

### Reference challenge A–D

For an exact centered plate the volume is `(LW − πd²)t`. Each of the four
cylinders has area `π(d/2)²`. Here the reference is
`60000 − 810π = 57455.3099505923 mm³`. At fixed density and thickness,
requiring at least 1% less mass means `V ≤ 0.99 V₀`. The smallest actual
diameter from this constraint is `sqrt((LW − 0.99 V₀/t)/π)`, about
9.964366170059561 mm. This is case A. The 8 mm envelope fits and the
geometric ceiling is 20 mm. The supplied 10 mm ceiling binds first.

Case B chooses 9.97 mm. Case C keeps the original reference exact and lets
each finished diameter vary by ±0.01 mm. Mass increases as each hole shrinks.
The all-small corner maximizes mass, and any single oversized hole breaks
the cap. No assumed distribution or random sample enters the guarantee.

| Nominal mm | Nominal reduction | Minimum reduction | Largest actual mm | Decision for C |
|---:|---:|---:|---:|---|
| 9.95 | 0.984357% | 0.973481% | 9.96 | Below target nominally |
| 9.96 | 0.995243% | 0.984357% | 9.97 | Below target nominally |
| 9.97 | 1.006141% | 0.995243% | 9.98 | Lower endpoint fails |
| **9.98** | **1.017049%** | **1.006141%** | **9.99** | **Smallest guaranteed stock size** |
| 10.00 | 1.038899% | 1.027969% | 10.01 | Upper endpoint exceeds cap |

Case D uses ±0.02 mm. If the deviations are `[a,b]`, a feasible nominal
must satisfy `d_nom ≥ required − a` and `d_nom ≤ ceiling − b`.
Here the lower bound is about 9.984366170059561 mm and the upper is 9.98 mm.
The intersection is empty, even without stock restrictions. Holding all other
inputs fixed, the minimum cap increase is approximately 0.004366170059561 mm.
Alternatively, keep the cap and reduce the total width to at most
0.0356338299404392 mm (symmetric half-width about 0.0178169149702196 mm).
Neither relaxation has been applied. Recalculate a representable production
value before use. Rounded display values can fall on the wrong side.

### E–G and independent calculations

Case E uses the same five diameters, 9.75, 9.90 and 10 mm stock thicknesses,
hole deviations ±0.01 mm, thickness deviations −0.01/+0.02 mm and a fixed
2700 kg/m³ density. Of 15 alternatives, eight satisfy all bounds. All eight
are nondominated for minimum total dimensional change and minimum worst-case
mass. The first priority selects 9.95 mm holes and 9.90 mm thickness. The
worst-case mass is 152.390 g and the guaranteed reduction is about 1.766%.
Switching to 9.98 mm holes and 9.75 mm thickness adds 0.18 mm of total
change and saves about 2.354 g at the worst corner. The objective counts
the common hole parameter once. These are geometric options for engineering review.

Case F withholds strength, stiffness and fatigue assurances. It identifies
the missing load history, supports, boundary conditions, material data and
validated structural method. Case G changes units, dimensions, density,
target, cap and uncertainty. The 145 × 90 × 12 mm example needs 15.1 mm
from the supplied choices for a guaranteed 2% reduction.

[Forward checks](../evaluation/verify_manufacturing.py) enumerate independent
hole corners and both thickness endpoints for E. The [property tests](../tests/test_manufacturing.py)
also compare Pareto membership pairwise and check 35 generated problems at
three scales, including reversed inventory order. These checks were written
by the implementer. A separate reviewer must still evaluate withheld cases.

## Structured requests

```python
from forge_integration import ForgeIntelligenceClient
from forge_integration.contract import ComponentRef, EvidenceRef, ProjectContext

text = ("Plate 100 x 60 x 10 mm. Pattern 80 x 40 mm. Four 9 mm holes. Bolts 8 mm. "
        "Density 2.7 g/cm^3. Reduce mass by 1%. Maximum diameter 10 mm. "
        "Adjust hole | thickness.")
options = {
    "choices": {"hole": ["9.95 mm", "9.97 mm", "9.98 mm", "10 mm"],
                "depth": ["9.75 mm", "9.9 mm", "10 mm"]},
    "tolerances": {"hole": "±0.01 mm", "depth": ["-0.01 mm", "+0.02 mm"]},
    "objectives": ["min_change", "min_mass"],
    "provenance": {"depth": {"kind": "measured", "reference": "synthetic-sheet-7"}}
}
reply = ForgeIntelligenceClient().analyze_design(
    ProjectContext("fixture", 7), ComponentRef("plate"), text, base_revision=7,
    evidence=EvidenceRef("synthetic-sheet-7", 7), manufacturing=options)
assert reply["status"] == "proposal" and reply["feasible"]
assert not reply["approved"] and not reply["may_mutate_project"]
proposal = reply["detail"]["engineering_proposal"]
study = proposal["study"]
print(study["nondominated"], proposal["alternatives"][study["selected"]])
```

For the core use `SzmAI().structured_answer(text, metadata={"manufacturing": options})`.
Keep the original question, context and revision with each response. Submit a
new snapshot on revision changes. No cache crosses requests. The client
checks identities, exact integer revisions and evidence dates before analysis.
A supplied source reference records the caller's declaration. External
measurements require independent verification. The client cannot observe
live Forge project state. Forge must recheck freshness, edit permissions,
geometry and evidence when the human reviews a proposal.

* Use the controlled clauses above. `Only enlarge holes to 10 mm` sets an
  exact destination. `Only enlarge holes to at most 10 mm` sets a ceiling.
  `Adjust hole | thickness | pitch_x | pitch_y | material | process`
  authorizes the listed variables together. Omit every variable that must
  stay fixed. Use one authorization. Stock alone grants no permission.
* `choices` maps internal names to lists of labelled values. Internal
  `depth` means thickness, and `pin` includes shafts. An empty list is
  missing information. Supply one list per adjustable variable. The single
  common-hole inverse also works without stock. Pitch choices obey the
  centered geometry, optional `pitch_x_min`, `pitch_x_max`, `pitch_y_min`,
  `pitch_y_max` limits and the assumed matching bolt pattern.
* Supply material rows such as `{"name":"X","density":"2.5 g/cm^3","cost_per_kg":5}`
  and process rows such as `{"name":"finish","cost":2}`. Supply original
  density separately. For fixed material the optional top-level
  `cost_per_kg` sets the rate. Prices must share one currency. Cost uses
  finished mass times rate plus process charge. Volume means remaining
  material. Neither includes stock waste, tooling wear or setup economics.
  Process labels and fees represent declared available options only.
* `tolerances` maps a quantity to a symmetric half-width or a signed pair
  enclosing zero. Text also accepts `Thickness tolerance -0.01/+0.02 mm.`
  Supported plate bounds cover length, width, depth, hole, pitch_x,
  pitch_y, bolt and density. They apply to the evaluated design. Input
  references stay exact. Unspecified inputs stay fixed. Bounds describe a
  Cartesian product. Correlated production data could make these extremes
  conservative. No yield prediction follows.
* The optional `provenance` entry for a named input accepts a nonempty
  reference and a kind of `measured`, `estimated`, `assumed`,
  `user_supplied` or `verified_source`. Results identify derived predictions
  and optimized selections separately. Original unit tokens and canonical
  quantities remain together. Invalid dimensions and unsupported keys stop
  the study before enumeration.
* Priority order is lexicographic. Text accepts
  `Objectives min_change > min_mass.` Plate alternatives support
  `min_hole`, `min_mass`, `min_volume`, `max_clearance`, `min_cost`,
  `min_change` and `max_margin`. Material cost and absolute mass need density.
  Worst-case objectives minimize upper bounds or maximize lower bounds.
  Hole size and dimensional change use nominal settings. Change sums
  absolute dimensional differences in mm. It excludes categorical choices.
  DC changes sum relative differences, with a one-canonical-unit divisor
  at zero. Margin maximizes the least signed slack divided by the absolute
  constraint bound or one canonical unit for a zero bound. Ties retain
  inventory order. A design dominates another when it is no worse on every
  objective and strictly better on at least one.
* Use `analysis.study` for algorithm, domain, numerical policy, evidence and
  zero-based indices into `analysis.alternatives`. Each row includes
  normalized input bounds, performance, nominal and bounded margins, reasons,
  objectives and dominance. Triples are low, nominal, high. A nominal pass
  that can fail is `conditionally_feasible`. Missing tolerances give a
  nominal-only result. A declared box gives `guaranteed_feasible` only
  within this model. Invalid cylinder geometry withholds invalid volume bounds.
  Infeasibility can report a violating witness. It never returns an edit.
* The outer 1.0 status `ok` means a computation completed. Check
  `engineering_status`, `feasible` and `approved` separately. An eligible
  change adds `szm-engineering-proposal/1.0` to the existing 1.0 response.
  A failed search, unsupported domain, conflicting requirement or missing
  input produces no proposal. Read `missing_inputs` and `explanation`.

## Other bounded models

| Study | Example and independent check | Boundary and failure |
|---|---|---|
| Rigid coaxial fit | `Nominal fit. Shaft 9.98 mm ±0.01 mm. Bore 1 cm ±0.01 mm. Maximum radial clearance 0.02 mm.` Subtract opposite radius limits to get [0, 0.02] mm. Diametral clearance is twice radial. | Line contact passes. Requiring 0.001 mm minimum fails. Omitting the shaft returns missing input. Negative gaps are interference. Signed radial limits allow explicit press-fit windows. |
| Constant passive DC | `DC power and energy. Voltage 12 V ±1 V. Current 500 mA ±100 mA. Duration 30 min ±60 s. Maximum power 7.8 W.` Power spans 4.4–7.8 W. Charge times voltage gives 7656–14508 J. | The maximum passes at equality. A 7799 mW cap fails. Omitting duration returns missing input. Inputs must stay nonnegative. |

Authorize `bore` and/or `pin` for fit, or `voltage`, `current` and/or
`duration` for DC. The same inventories, priorities and tolerances apply.
The structured `limits` fields are `clearance_min` and `clearance_max`
for fit, `clearance_max` for plate in addition to its text minimum, and
`power_min`, `power_max`, `energy_min`, `energy_max` for DC. Both
extensions support change and margin. Fit also maximizes clearance and DC
supports `min_power` and `max_energy`. The [examples](../forge_integration/manufacturing_demo.py)
include stock searches. [Rational checks](../tests/test_bounded_integration.py)
exercise endpoint arithmetic in both domains.

## Numerical and physical limits

The manufacturing study uses 96-digit decimal arithmetic with an explicit
π constant, a forward block-minus-four-cylinders cross-check and no positive
feasibility slack. Nonzero mass margins below a relative or absolute
`1e-65` guard are inconclusive. Quantities must survive the unit kernel's
nominal precision checks. Nonzero canonical inputs are limited to
`1e-12 … 1e12`. Continuous recommendations are checked after conversion to
a representable value. Scalar display accuracy is separate from the decision.

Exact enumeration covers at most 4,096 combinations and one million Pareto
comparisons per sweep. Oversized searches return `search_inconclusive`.
Analytic inversion covers common-hole enlargement at fixed geometry and
material with diameter deviations. Coupled studies need finite choices.
This is a controlled language with specific monotone models. No arbitrary
nonlinear solver, probabilistic reliability, CAD edit, machining capability
qualification, structural validation, transient electrical analysis or
physical release is implied. See the [replay and review handoff](MANUFACTURING_REVIEW.md).
