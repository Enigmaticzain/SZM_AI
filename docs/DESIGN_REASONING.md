# From a requirement to a reviewable design

The standard `SzmAI` assembly now evaluates six model families. Inspection still
runs first. Within `EngineeringPart`, a recognized design request either produces
a decision or stops with a reason. Other questions continue to the calculator
registry, knowledge and optional model. A model has no vote on graph results.
All predictions are advisory.

## Replay offline

From the repository root with CPython 3.11+ on Linux or macOS, run

```bash
python3 evaluation/reproduce_design.py
```

No installation or outbound requests are needed. The existing desktop bridge
test uses a temporary loopback port. The runner copies only the Python package
from local Git objects at `c20b31108c1f391883ab7baaf2bfb444311dbb68` into a
temporary directory. With a shallow clone lacking those objects it explicitly
reports use of the [recorded baseline](../evaluation/design_before.json).
The runner fails on a baseline mismatch, changed suite digest, any new case
failure, any false feasible, or a regression in the earlier gates.

For just the design review run `python3 -m forge_integration.design_demo`.
Add `--json` for all five responses. An individual request works in the existing
CLI, desktop question field and Python API.

```python
from forge_integration import ForgeIntelligenceClient
from forge_integration.contract import ProjectContext, ComponentRef

context = ("Aluminum plate 100 x 60 x 10 mm. Four 9 mm through-holes. "
           "Centered pattern 80 x 40 mm. Bolts 8 mm. "
           "Reduce mass by 5%. Only enlarge holes to at most 10 mm.")
reply = ForgeIntelligenceClient().analyze_design(
    ProjectContext("mounting", 7), ComponentRef("plate-1"),
    "Correction: reduce mass by 1%.", context=context, base_revision=7)
assert reply["status"] == "proposal" and reply["requires_forge_approval"]
assert not reply["may_mutate_project"]
core = reply["detail"]["core"]
decision = core["analysis"]
print(decision["requirements"]["history"])
print(decision["dependencies"], decision["constraints"])
print(decision["changes"], decision["alternatives"], decision["verification"])
```

### What happens to that request

1. The parser records the 5% context and 1% correction in order. It binds the
   original dimensions to project `mounting`, revision 7, and represents the four
   diameters by one adjustable parameter `hole`. Dimensions are local mm.
   `depth` means plate thickness. No aluminum grade or density is guessed.
2. The area node feeds original volume and the inverse diameter calculation.
   Pitch, plate dimensions and cap give the permitted upper endpoint. The
   candidate drives remaining volume, percentage reduction and radial clearance.
   Each `core.calculations` row carries the equation, numeric inputs, result and
   unit. Look up input units under `requirements.inputs` or an earlier row.
3. The solver chooses the smallest common enlargement. For an impossible
   target it evaluates the most favorable allowed endpoint and returns no edit.
   The conditional relaxation in `alternatives` never changes the original cap.
4. A separate decimal calculation subtracts four individual cylinders from the
   block. It tests the returned dimensions and whether a nearby improvement
   would still pass. Exact comparisons decide constraints on the decimal
   reconstruction. Numerical residual tolerances apply to cross-checks only.
5. The unchanged 1.0 proposal permission gate handles feasible edits. Inspect
   `detail.core.analysis.status` before using any prediction. In particular,
   `ok` at the outer level can mean an infeasibility proof completed. Use the
   numeric `changes[].proposed` value. Display strings can round a valid
   continuous diameter down below the target. Forge owns revalidation,
   permission, undo and any actual edit.

## Supported inputs and decisions

Use short clauses separated by stops, commas, semicolons or line breaks.
A trailing dimension unit applies to unlabelled preceding axes. Label every
axis when mixing systems. The parser records confirmed inputs, `Assume` and
`Estimated` clauses, unrecognized text, and explicit `Correction:` overrides.
Negation and exceptions have a small grammar, including `Do not change
thickness` and `Everything fixed except hole diameter`. Contradictory values
without a correction stop the analysis. Alternatives joined by “or” require a
choice. Supply history in `context` and a new request in `question`. There is
no implicit conversation store.

| Model | Example question | Domain |
|---|---|---|
| Plate | Append `Reduce mass by 5%. Only change thickness. Minimum thickness 9 mm.` to the example geometry | Four disjoint normal holes on a centered rectangular pattern. Fixed material and envelope, continuous dimensions |
| Absolute mass | Append `Density 2.7 g/cm^3. Calculate mass in kg. Maximum mass 160 g.` | User-supplied uniform density. A maximum mass can also accompany a percentage objective |
| Fit | `Nominal fit. Pin 9.9 mm. Bore 1 cm. Minimum radial clearance 0.04 mm.` | Coaxial rigid cylinders. Zero gap allowed by default, no running-fit assurance |
| Electrical | `DC power and energy. Current 1.5 A. Voltage 24 V. Duration 20 min.` | Constant nonnegative DC inputs. Output W and Wh |
| Shaft | `Simply supported shaft reactions. Span 2 m. Downward load 600 N at 50 cm from left.` | One static load inside the support span, no self-weight |
| Gears | `External gear train. Input 600 rpm CW. Teeth 20 -> 45 -> 80.` | One positive integer tooth count per shaft, external meshes viewed from the same side |
| Thermal | `Series thermal resistance. Resistances 2 K/W + 4 K/W. Power 5 W. Maximum rise 25 K.` | Positive series resistances, steady heat flow, temperature difference only |

The status vocabulary is shared across models.

| Status | Meaning |
|---|---|
| `feasible` | Inputs are in domain, cross-checks pass and every declared constraint is satisfied |
| `proven_infeasible` | A unique fixed configuration or a monotone endpoint violates a constraint. Inspect `infeasibility_proof` |
| `insufficient_information` | Read `missing_inputs` before asking for more data |
| `conflicting_requirements` | Resolve inconsistent declarations or an empty parameter range |
| `unsupported_analysis` | Unsupported clause, invalid dimension, physical domain or requested claim |
| `search_inconclusive` | Computation, cross-check or optimum certification failed. No edit or impossibility claim |

Forge checks base revision and rejects mismatched, superseded or expired
evidence before evaluating. A caller-provided evidence ID is a reference,
not verification of the underlying measurements. The core cannot independently
observe the active Forge revision. Consumers must supply accurate identity,
geometry and revision, then recheck freshness at approval time.

## Analytical controls

For plate length L, width W, thickness t, common through-hole diameter d and
bolt diameter b, net volume is `(LW − πd²)t`, and radial clearance is
`(d − b)/2`. Unchanged uniform density cancels in a mass ratio.
For pitches x and y the centered non-overlap ceiling is
`min(x, y, L−x, W−y)`. A declared cap can lower that ceiling. This geometry
permits tangency and says nothing about safe edge ligaments.

| Challenge | Evaluated result | Independent check |
|---|---|---|
| Starting plate | 57,455.3099505923 mm³ and 0.5 mm radial clearance | 60,000 minus four cylinders of radius 4.5 mm and height 10 mm |
| A · 5% | Infeasible. At most 190π mm³ or 1.03889893675% | Each removed area increases with diameter, even if the four sizes vary independently. A common 13.1317541043 mm would meet 5% alone, outside the 10 mm cap |
| B · 1% | Common diameter 9.964366170059561 mm | Substitute into the solid and compare to 0.99 times the starting volume. The rounded 9.96436617 mm is marginally too small |
| C · 5% | 9.5 mm thickness | Fixed cross section makes the mass ratio 9.5/10. **Strength and stiffness remain unevaluated** |
| D · one smaller hole | Reject nominal fit | The local radial gap is (7−8)/2 = −0.5 mm. The other three holes cannot compensate |
| E · corrections, mixed units and new geometry | Demo target 0.75% gives 9.73223740351 mm. The 145 × 90 × 12 mm example with 12 mm holes needs 14.9732721973 mm for 2% | Recompute a forward volume and compare with an independent bisection reference |

## Measured evidence

The [46 cases](../evaluation/design_cases.json), scorer and initial run were
committed at `4f58e03` before product edits. Reference values came from hand
calculations and bisection of the remaining solid. The 31 development cases
cover plates, DC, fits and legacy controls. All 15 shaft, gear and thermal
cases were held back from development runs of the new engine. Full-family
separation and a number-stripped prompt check prevent overlap across splits.
The implementer wrote the fixtures and could see all questions. This is a public regression suite, with no claim of independent
blind assessment. The training gate now excludes their normalized prompt hashes.

[Paired run](../evaluation/design_replay.json) on Linux, CPython 3.12.14,
baseline `c20b311` and engine `e0b824a`. Same interpreter, prompts, scoring
code, process isolation, hash seed 0 and default assembly. One warm pass,
10 timed passes of 46 calls each. Accuracy uses the first timed pass.
A numeric match requires the requested unit plus relative tolerance 1e−9
or absolute tolerance 1e−10. A refusal needs the right reason class.

| Metric | Before | After |
|---|---:|---:|
| Correct | 2/46 (4.35%) | 46/46 (100%) |
| Development / held-out | 2/31 · 0/15 | 31/31 · 15/15 |
| Mandatory infeasibility decisions | 0/7 | 7/7 |
| Explicit false feasible | 0 | 0 |
| Numeric answer when a negative decision was required | 5 | 0 |
| False refusal or no answer on solvable cases | 13 | 0 |
| Missing named outputs | 36 | 0 |
| Wrong numeric values / wrong units on comparable named fields | 0 / 0 | 0 / 0 |
| Correct cases with equations, inputs and units | 2 | 27 |
| Correct cases with cited model and passing independent checks | 0 | 24 |
| Mean / p95 structured latency, ms | 0.172 / 0.322 | 0.226 / 0.628 |
| Process high-water RSS, MiB | 18.25 | 14.62 |

The baseline had no explicit feasibility classifier. Its zero false feasible
count alone conceals the seven missed proofs. Numeric and unit error counters
only compare available named outputs, with other omissions counted separately.
The 27 numerical decisions include three legacy controls. Nineteen cases
require abstention or clarification. Trace counts measure presence, not source
authority. Timing excludes Python startup. RSS includes interpreter overhead
and varies between processes. The sample does not establish a memory reduction.

The same command passed 132 root tests, 63 training tests, v1–v3 (10/10,
17/17, 22/22), expanded 564/564, blind 565/565, critical 31/31 with no false
release, all eight original Forge fixtures and the subprocess/loopback
desktop check. Tests include 80 seeded geometries at two scales, changed
input invalidation, domain and sign boundaries, six injected arithmetic
errors and two deliberately bad optimizer candidates. All six arithmetic
mutations were detected. These are targeted checks, not exhaustive mutation
coverage.

### Compatibility and next review

Security PR [#2](https://github.com/Enigmaticzain/SZM_AI/pull/2) was inspected at
`0231513`. Its question-only IPC schema and 2,000-character boundary are unchanged.
The patch applied in a detached worktree. The gate reported zero errors or
warnings. Both that PR alone and the combined tree fail
`test_gate_reports_checks_executed` because the scan reports
`workflows/Security gate` and the test expects `workflows`. The security owner
retains that issue. No security controls, Electron files, workflows, release
settings or Forge repository files changed.

Before adoption, replay on the actual consumer with live revision checks.
Verify editing, tolerances, bolt alignment and manufacturable drill sizes.
The model cannot establish strength, stiffness, fatigue, contact behavior or
physical qualification. It has no arbitrary CAD reader, general prose
understanding, FEA, simultaneous multi-parameter solver or discrete tooling
inventory. With this grammar, unrelated questions can still reach the older
parts. Scope safety claims to the tested forms.

For continuation, add an independent family and negative control before
extending `szm_ai/design/requirements.py`. Register trusted rules with unit
signatures and separate invariants in `circuits.py` or a new model. Graphs
are limited to 96 nodes and stage lists to 16 entries. `Graph.set` followed
by `run` reuses unaffected computations within one graph. The stateless
assembly builds a fresh graph per request and applies explicit corrections
before calculation. No cache crosses projects. Require a certificate for a
negative design verdict and a separate permission check for every proposed edit.
See [source and reuse decisions](DESIGN_SOURCES.md).
