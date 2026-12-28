# Design reasoning source decisions

## Reuse boundary

No new runtime, build, test, model or dataset dependency was added. The core
uses the existing Python ≥3.11 contract. The measured runtime was
[CPython 3.12.14](https://github.com/python/cpython/tree/v3.12.14),
including [graphlib](https://docs.python.org/3/library/graphlib.html),
`decimal`, `math`, dataclasses and unittest. Python 3.12 is in
[security maintenance](https://devguide.python.org/versions/).
[PSF terms](https://docs.python.org/3/license.html) permit commercial use,
with notices and bundled component terms to preserve for redistribution.
The graph runs on one CPU thread without a GPU, weights or network. Other
supported CPython versions provide the same APIs. Without a compatible
interpreter no prediction is available. Never substitute a model for a
failed deterministic calculation.

Reuse inside SZM_AI starts from [c20b311](https://github.com/Enigmaticzain/SZM_AI/tree/c20b31108c1f391883ab7baaf2bfb444311dbb68).
`assembly.SzmAI` retains inspection priority, `EngineeringPart.handle` dispatches
typed models, `units` supplies the conversion table, `Calculation` records
equations and `ForgeIntelligenceClient.design_change_proposal` enforces advisory
permissions. The original plate prompt reached a fluid-flow note. Varying
the bolt and bore also demonstrated why an absolute difference cannot decide
fit. The signed result now preserves the older rendering for positive gaps.

## Engineering checks and repository skills

Forge remained read-only. Its main tree was inspected at
[`ff73ca6`](https://github.com/Enigmaticzain/szm_forge/tree/ff73ca64526cb29b796ae9584efe8f7393f80638).
The [research branch](https://github.com/Enigmaticzain/szm_forge/tree/801bf36b86515243906c2b69841bfa2b20013f2d/docs/engineering/research)
supplied the index, manifest and design, numerical, advanced and model guides.
No vendor source, model or benchmark data were copied into SZM_AI.

| Applied guidance | Result |
|---|---|
| `szm-feature-reconstruction` | Traced the CLI, desktop and Forge client to the assembly, captured the baseline, and tested both a feasible edit and a refusal |
| `forge-agent-resource-sharing` and `szm-secure-development` | Used local CPU only, no new packages, paid jobs or training. Compared detached PR #2 with a combined worktree |
| `szm-research-replay` | Ran the read-only catalog check on the pinned manifest and script. Eight records and seven mappings passed. Checked the EIL-MASS-001 source pin and units |
| `spur-gears` (SKL-0001) | Used a common viewing side and negative speed ratio per external mesh. Kept geometric interference, rating and contact outside the kinematic decision |

EIL-MASS-001 names `BRepGProp::VolumeProperties` at
[OCCT bd2a789](https://github.com/Open-Cascade-SAS/OCCT/blob/bd2a789f15235755ce4d1a3b07379a2e062fdc2e/src/BRepGProp/BRepGProp.cxx#L309).
The upstream file matched Git blob `43c9d08129c913e1eb83963c53d889dc60582146`.
`OnlyClosed` can skip open shells. Independently validate closure and units
before comparing with a future CAD oracle. The record's dataset and evidence
key are `boxes`, with metres and kg/m³. The current plate uses local mm
and converts mm³ to m³ for mass. The binary OCCT comparison was not run.
LGPL-2.1-only with the OCCT exception and separate binding terms need review
before distribution.

| Research lead | Decision for this implementation |
|---|---|
| [V-JEPA 2 model card](https://huggingface.co/facebook/vjepa2-vitl-fpc64-256), MOD-0007, and [I-JEPA](https://github.com/facebookresearch/ijepa), SRC-1064 | Visual embeddings do not certify geometry. Separate weight and code terms. Forge flags the latter implementation as noncommercial. No weights downloaded |
| [NeuralOperator FNO](https://github.com/neuraloperator/neuraloperator/blob/a6648eeeb60fe0837f2d7d021517a945a159a0c8/neuralop/models/fno.py#L25), SRC-1055, and [pyMOR basis generation](https://docs.pymor.org/latest/tutorial_basis_generation.html), SRC-1050 | Field surrogates and projection need representative snapshots and independent error bounds. Forge reports its uniform-fin reduced trial including setup cost about 3.3× the analytical solution at 1,000 queries. That observation is from Forge, not a local rerun |
| [CADGenBench](https://github.com/huggingface/cadgenbench), SRC-1036, [CADTestBench](https://github.com/dimitrismallis/CADTestBench), SRC-1037, and [CadQuery](https://github.com/CadQuery/cadquery) | Adopt separate generation and edit checks as an evaluation principle. Test dimensions, unchanged parameters, interference and identity independently. No CAD benchmark score claimed |
| [Pint](https://github.com/hgrecco/pint/blob/master/docs/getting/tutorial.rst), [Pydantic strict mode](https://github.com/pydantic/pydantic/blob/main/docs/concepts/strict_mode.md), [NetworkX topological sort](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.dag.topological_sort.html) | Dimensionality errors, strict fields and cycle rejection matter. Existing unit metadata, typed request records and graphlib suffice at this scale |
| [Z3 optimization](https://microsoft.github.io/z3guide/docs/optimization/intro/), [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver) and [SymPy inequalities](https://docs.sympy.org/latest/modules/solvers/inequalities.html) | Keep feasibility distinct from optimality and unknown. Integer CP-SAT requires a discretization. Continuous monotone endpoints already give the plate proof |
| [OpenMDAO BalanceComp](https://github.com/OpenMDAO/OpenMDAO/blob/cf04a4e798f21a7e0a2022a313bf0949d7627bb1/openmdao/components/balance_comp.py), [BoTorch noisy improvement](https://github.com/meta-pytorch/botorch/blob/d9b087f50b8b7ce95634857e7ca91ce9b0e0edfe/botorch/acquisition/logei.py), [Optuna NSGA-II](https://github.com/optuna/optuna/blob/9fa7c90e431008144a828c90b4e09c5a347df06e/optuna/samplers/nsgaii/_sampler.py) | Balance residuals informed the forward checks. Coupled solvers, noisy acquisition and population search have no role in a one-variable exact bound |
| [FAISS indexes](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes) and [SQLite FTS5](https://sqlite.org/fts5.html) | Vector similarity and lexical rank are retrieval signals. Neither supplies a missing material property or qualifies a proposal |
| [Hypothesis](https://github.com/HypothesisWorks/hypothesis/blob/master/hypothesis/src/hypothesis/core.py) and [SciPy brentq](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.brentq.html) | Use seeded generated cases in the offline gate. Recheck the minimum with a bracketed root in a separate experiment |

### Independent experiment

Already installed SymPy 1.14.0 (BSD-3-Clause, [source](https://github.com/sympy/sympy/tree/1.14.0))
and SciPy 1.17.0 (BSD-3-Clause with bundled notices,
[source](https://github.com/scipy/scipy/tree/v1.17.0)) were used once for a
local CPU cross-check. Both are maintained upstream projects. No claim is
made about future patch support for these versions. Both permit commercial
use with license, disclaimer and attribution requirements on redistribution.
No package is shipped. The standard-library replay uses fixed independent
references and decimal substitution and does not import either package.

```python
import math
import sympy as sp
from scipy.optimize import brentq

d = sp.symbols("d", positive=True)
v = 10*(6000-sp.pi*d**2)
print(sp.simplify(v.subs(d, 9)-v.subs(d, 10)))
print(sp.solve(sp.Eq(v, sp.Rational(99, 100)*v.subs(d, 9)), d))
solid = lambda x: 10*(6000-4*math.pi*(x/2)**2)
print(brentq(lambda x: solid(x)/solid(9)-0.99, 9, 10, xtol=1e-14))
```

Observed `190*pi`, `sqrt(6000 + 8019*pi)/(10*sqrt(pi))` and
`9.964366170059565` mm. The last differs from the engine value by less than
4 × 10⁻¹⁵ mm. This comparison tests arithmetic only.

For statics the balance laws are documented in
[Engineering Statics, chapter 5](https://engineeringstatics.org/Chapter_05.html).
The thermal path uses the steady conductive resistance analogy in
[OpenStax University Physics II](https://openstax.org/books/university-physics-volume-2/pages/1-6-mechanisms-of-heat-transfer).
Local evidence keys refer to explicit model identities. The signed gap
is the difference of radii, plate volume is block less four cylinders, DC
work is charge times voltage, and every external pair has equal tooth
passage rate in opposite directions. No material handbook values are inferred.
