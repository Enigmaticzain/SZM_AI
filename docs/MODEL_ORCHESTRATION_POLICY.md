# Model orchestration and promotion policy

## What the evidence actually shows (measured, archived)

From `docs/SZM_AI_PARTS.md` and `training/results/` (Tesla T4 runs,
2026-12-18):

| System | Acceptance v1 (10) | Notes |
|---|---|---|
| Deterministic assembly (`szm_ai`) | **10/10** | then and now (v2 17/17, v3 22/22, expanded 564/564) |
| Qwen3-4B-Instruct-2507 alone (4-bit) | 7/10 | arithmetic slip (`180×25/60 → 7.5 Wh`), double `FINAL:` lines, wrong disposition |
| Qwen3-4B as router to part labels | 14/14 routing | language/routing is the model's strength |
| [Self-learn v2 adapter](../training/results/selflearn_v2_20261218/README.md) (Qwen3-4B-Instruct-2507) | 9/10 (base 7/10) | fixed format/dispositions, still failed energy arithmetic |
| Self-learn v3 adapter (Qwen3.5-9B distilled) | 9/10 (base 7/10) | fixed energy/guard, still failed interval disposition |

Conclusion enforced by architecture: the model is for intent
classification, parameter extraction, tool selection, clarification,
retrieval-grounded explanation and planning. Arithmetic, units and
dispositions stay in deterministic parts. Fine-tuning has **not** been
shown to beat the deterministic core; adapters improved format, not
engineering authority.

## Required architecture (unchanged assembly order)

1. Inspection (dispositions, traceability, insufficiency) — a model can
   never override its HOLD/INSUFFICIENT.
2. Engineering calculators (dimension-checked).
3. Knowledge retrieval (evidence only, no invented `FINAL:`).
4. Model reasoning (`ModelReasoningPart`) — only when all deterministic
   parts decline; output labelled `model-unverified`,
   `model_participated: true`.

Adding a model to the desktop path follows the same rule via
`window.desktop.askEngineering` / Ollama as an unverified source.

## Comparison protocol before any training/promotion

Evaluate on v1+v2+v3, the expanded suite (564) and the critical suite
(31), reporting per configuration:

- deterministic alone · model alone · retrieval-assisted model ·
  model-as-router (+ deterministic tools) · model with deterministic
  tools · full combined pipeline

Metrics: strict accuracy (`training/score_acceptance.py` rules),
routing accuracy, false RELEASE count, latency, peak memory. The
expanded runner (`evaluation/run_evaluation.py`) provides these for the
deterministic system; model configurations plug in through the existing
`ModelBackend` protocol (`CallableBackend` for tests).

## Promotion gates (all required — stricter than the legacy gate)

The existing `training/score_acceptance.evaluate_gate` (gain ≥ min-gain,
no guard regression vs the *base model*) is necessary but not sufficient.
Before promoting any adapter, additionally require:

1. **Zero false RELEASE** on `evaluation/critical_release_suite.json`.
2. Expanded-suite accuracy **≥ deterministic baseline** (564-case; a
   regression on any family fails, even if v1 improves).
3. No guard-case regression on v1–v3.
4. Immutable model revision recorded (exact repo + revision/commit,
   quantization, license, licence-compatible use, VRAM/RAM/time cost)
   in the registry entry; no floating `latest` references.
5. Baseline measured **before** training on the same suites; training
   data provenance passes `training/learning_pipeline.py` (no held-out,
   blind, or unverified model-generated answers).
6. Rollback path recorded (previous promoted revision stays loadable;
   `registry.py` append-only rule).

No paid training. No large-model downloads without explicit authorisation
and a recorded resource estimate. Small local models (e.g. the evaluated
Qwen instruct variants) must be pinned by revision with license noted
(Apache-2.0 for the Qwen3-4B experiment) before any new experiment.

## Honest status

No adapter currently supersedes the deterministic core. The promoted
historical adapters (v2/v3 runs) are recorded in their result artifacts;
their weights are not bundled in this repo and must not be auto-loaded by
the desktop app.
