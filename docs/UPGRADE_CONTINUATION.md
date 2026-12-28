# Intelligence Reliability Upgrade — continuation record

For the subsequent multi-step implementation, measured comparisons and remaining
work see [Design reasoning](DESIGN_REASONING.md). The record below describes the
earlier reliability upgrade.

Branch: `arena/73a3300a-szm-ai` (session branch; the assignment suggested
`engineering/intelligence-reliability-2027`, but the session branch name is
fixed by the platform). Base: `5f14859`. Security-agent work untouched;
Electron security configuration unchanged.

## Completed (with evidence)

1. **Audit** — repo refreshed; architecture map with verified/at-claims
   separation: `docs/ARCHITECTURE_MAP.md`.
2. **False RELEASE fix** — reproduced all 3 cases (observed RELEASE),
   rewrote traceability as clause-level evidence evaluation (negation,
   exceptions, partial/named failures, contradictions, multiple records,
   superseded history, hedges, conditionals, ISO expiry dates), interval
   REVIEW on conflicts/negative uncertainty, advisory labelling.
   Regression tests: `tests/test_traceability_regression.py` (17 tests).
3. **Engineering core** — calculator registry (`CALCULATOR_SPECS`, 35
   entries with id/formula/source/applicability); 11 new calculators
   (gear ratios, beam/axial deformation, hydrostatic/dynamic pressure,
   cutting speed, voltage divider, specific heat, reliability,
   temperature + generic unit conversion, multi-step electrical energy);
   negative-area rejection; explainable structured contract with
   documented confidence semantics and verification status.
4. **Units** — `N m`/`Nm`/`newton metres`/spaced-separator parsing fixed;
   MW≠mW and MPa≠Pa tested; absolute (affine, absolute-zero-checked) vs
   difference (linear) temperature semantics separated.
5. **Evaluation** — original v1–v3 untouched (10/10, 17/17, 22/22);
   expanded 564-case suite with independent expectations across all
   families (564/564), critical gate 31/31 zero false RELEASE, blind
   565-case set (565/565) + prompt-hash contamination registry.
6. **Desktop integration** — IPC `engineering:ask` (fixed exe/module,
   argv-only, caps/timeout), narrow preload, renderer client, Console
   core-first authoritative flow, stdlib dev bridge; e2e script passes
   (exact IPC subprocess invocation + HTTP). `npm run build` passes.
   Electron GUI launch not performed here (reviewer step).
7. **Model orchestration policy** — measured baselines recorded
   (deterministic 10/10; model-only 7/10; router 14/14; adapters 9/10);
   promotion now additionally requires zero false RELEASE + expanded
   parity + immutable revision/license/resource records. No training run.
8. **Learning pipeline** — `training/learning_pipeline.py` gated,
   reversible promotion; TS candidate/memory confidence claims corrected.
9. **Forge integration** — contract 1.0, reference client, manifest,
   8 fixture demonstrations all passing; Forge PRs #157/#158 inspected
   read-only; Forge repo unmodified.
10. **Delivery docs** — root `README.md`, architecture map, interface and
    policy docs, this record. PR opened from the session branch; not
    self-approved, not merged.

## Remaining work (next sessions / reviewers)

- Launch Electron GUI; verify packaged-app Python discovery
  (`SZM_AI_PYTHON`/`SZM_AI_CORE_DIR`) on Windows/macOS; reviewer replay
  of Forge PRs #157/#158 heads against the manifest.
- Broaden language coverage beyond templates (entity extraction with
  negation/hedge awareness) and add multi-step composition beyond
  `V·I·t`; each addition needs benchmark-family coverage first.
- Grow calculator coverage (controls, reliability statistics, materials
  selection with sourced property data) — one registry entry + tests each.
- Run model-configuration comparison matrix (deterministic / model /
  RAG / router / tools / combined) on the expanded suite before any
  adapter promotion attempt; record immutable revisions/licenses/costs.
- `tsc --noEmit` pre-existing errors in unrelated TS files.
- Independent verification of this branch (separate reviewer) before any
  production-readiness claim. Zero false RELEASE is a defined-suite gate,
  not universal safety proof.
