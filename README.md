# SZM AI

Part-first engineering intelligence core (Python, CPU, stdlib-only) with a
desktop console, controlled learning pipeline, independent evaluation, and
a versioned SZM Forge integration contract.

SZM AI combines **deterministic, dimension-checked engineering
calculators and inspection reasoning** with optional, clearly-labelled
evidence retrieval and last-resort language-model backends. A language
model never overrides a deterministic result — in particular, never a
safety-relevant `HOLD`/`INSUFFICIENT`. All inspection dispositions are
**advisory**, not physical release decisions.

> Status: engineering prototype with verified deterministic core.
> Not production-ready; pending independent review (see
> `docs/UPGRADE_CONTINUATION.md`).

## Quick start (Python core, no GPU, no network)

```bash
python3 -m szm_ai "A lab heater draws 180 W for 25 min. Energy in Wh?"
# FINAL: 75 Wh

python3 -m szm_ai --json "A shaft transmits 10 N m of torque at 100 rad/s. What is the shaft power in W?"
python3 -m szm_ai --parts
python3 -m szm_ai --calculators        # 35-entry calculator registry
python3 -m szm_ai --benchmark          # acceptance v1
```

_requires Python ≥ 3.11; core imports are standard-library only._

## Manufacturing choices and bounded design

Compare stock sizes, check signed tolerances, and rank several adjustable
dimensions through the same engineering assistant and advisory Forge client.

```bash
python3 -m forge_integration.manufacturing_demo
python3 evaluation/replay_manufacturing.py
```

See the [worked challenges and input reference](docs/MANUFACTURING.md),
[tests, costs and continuation](docs/MANUFACTURING_REVIEW.md) and
[baseline custody record](docs/MANUFACTURING_BASELINE.md).

## Multi-step design reasoning

Run the plate challenges and inspect a revision-bound proposal offline.

```bash
python3 -m forge_integration.design_demo
python3 -m forge_integration.design_demo --json
python3 evaluation/reproduce_design.py
```

The last command replays the measured baseline when its Git objects are present,
then runs the current design suite, Python tests, historical benchmarks, desktop
bridge check and Forge demonstration. See the [engineering guide and evidence](docs/DESIGN_REASONING.md)
for the controlled language, continuous limits and comparison protocol.

## Verified results (observed on this branch)

```bash
python3 -m unittest discover -s tests -v            # 154 tests OK
python3 -m unittest discover -s training/tests -q   # 63 tests OK
python3 -m szm_ai --benchmark                       # v1: 10/10
python3 -m szm_ai --benchmark training/acceptance_benchmark_v2.json  # 17/17
python3 -m szm_ai --benchmark training/acceptance_benchmark_v3.json  # 22/22
python3 evaluation/run_evaluation.py                # expanded: 564/564
python3 evaluation/run_evaluation.py --suite blind  # blind: 565/565
python3 evaluation/run_evaluation.py --suite critical  # 31/31, 0 false RELEASE
python3 scripts/test_desktop_engineering.py         # IPC-subprocess + HTTP e2e PASS
python3 -m forge_integration.examples               # 8 Forge demos
npm run build                                       # desktop renderer builds
```

Expanded-suite latency ≈0.19 ms mean/question, peak RSS ≈18 MB
(measured by `evaluation/run_evaluation.py`).

## Critical fix in this branch

Three questions previously produced false `RELEASE` decisions:
present-but-not-valid calibration, not-all-checks-passed, and
all-checks-pass-except-one. Cause: document-wide substring matching in
`_traceability`. It now evaluates evidence clause-by-clause and requires
explicitly established, unconditional, unnegated, exception-free evidence
(negation, partial failures, contradictions, uncertainty, conditionals,
multiple records and expiry dates handled). Permanent regressions:
`tests/test_traceability_regression.py`. The `10 N m` routing failure is
also fixed (space/dot/star/word unit spellings).

## Architecture

- `szm_ai/` — typed parts: inspection → engineering design graphs or calculators →
  knowledge evidence → optional model (last). Structured answers expose
  `verification_status`, calculations with inputs/assumptions, evidence,
  missing inputs and documented confidence semantics.
- `evaluation/` — independent 564-case expanded suite (expectations
  computed outside `szm_ai`), 31-case critical release gate (zero false
  RELEASE required), 565-case blind set with prompt-hash registry.
  Original benchmarks v1–v3 unchanged.
- Desktop — Electron IPC `engineering:ask` (fixed executable, argv-only)
  to the Python core; Console asks the core first and verified results
  are authoritative. See `docs/DESKTOP_INTEGRATION_INTERFACE.md`.
- Learning — `training/learning_pipeline.py`: candidate → validated →
  approved → promoted (revisioned, reversible), with license/provenance,
  duplicate, contamination and contradiction gates. Stored conversation
  is never labelled verified knowledge. See `docs/LEARNING_ARCHITECTURE.md`
  and `docs/MODEL_ORCHESTRATION_POLICY.md`.
- Forge — `forge_integration/` contract `szm-forge-intelligence/1.0`:
  revision-bound evidence, design proposals that require Forge approval,
  `may_mutate_project: false` everywhere. Forge itself is unmodified.
- Full audit: `docs/ARCHITECTURE_MAP.md`.

## Honest limitations

- Language coverage is template/regex based; unseen paraphrases decline
  safely instead of guessing.
- Calculators are closed-form relations with stated applicability; no
  FEA/CFD. Continuous optimization covers one plate parameter at a time. Coupled
  choices need finite inventories. Nominal Forge material data must be verified
  against governing specs.
- Electron GUI launch and packaged-app Python discovery need reviewer
  verification; the IPC subprocess and dev bridge are tested here.
- Zero false RELEASE is proven on the defined critical suite only —
  not universal real-world safety.
- Model adapters historically scored below the deterministic core
  (9/10 vs 10/10 on v1); none is auto-loaded. Promotion gates in
  `docs/MODEL_ORCHESTRATION_POLICY.md` must pass first.

Founder: Zain. Security/Electron-hardening work is owned by a separate
security agent; this branch changes no Electron security configuration.
