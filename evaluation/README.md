# SZM AI independent evaluation system

The original acceptance benchmarks (v1: 10, v2: 17, v3: 22 cases in
`training/`) are preserved **unchanged**. This directory adds broader,
independent evaluation on top of them.

## Suites

| File | Cases | Purpose |
|---|---|---|
| `benchmark_expanded.json` | 564 | Parametric families: every deterministic calculator (values/units/phrasings varied), unit representation (`N m`, `Nm`, `newton metres`, …), interval PASS/FAIL/REVIEW, traceability, insufficiency, unsupported/ambiguous, irrelevant numbers, multi-step `V·I·t` |
| `critical_release_suite.json` | 31 | Traceability guards in the original benchmark format. **Zero false RELEASE required.** Includes the three independently reproduced failures. Runs with `python3 -m szm_ai --benchmark evaluation/critical_release_suite.json` |
| `blind_benchmark.json` | 565 | Held-out set with a distinct seed. Evaluation only — never ingest into training (see below) |
| `blind_prompt_hashes.json` | 565 hashes | SHA-256 of normalized blind prompts; lets the learning pipeline reject contamination without reading blind answers |

Expected values are computed by `generate_expanded_benchmark.py` with
plain independent arithmetic, never by calling `szm_ai`. Regenerate with:

```bash
python3 evaluation/generate_expanded_benchmark.py
python3 evaluation/run_evaluation.py                 # expanded, 564 cases
python3 evaluation/run_evaluation.py --suite blind   # blind, 565 cases
python3 evaluation/run_evaluation.py --suite critical
python3 -m szm_ai --benchmark evaluation/critical_release_suite.json
```

## Metrics reported

Overall accuracy, per-family accuracy, routing accuracy (expected part),
correct/incorrect refusal counts, unsupported-answer rate (cases that must
produce no `FINAL:`), false RELEASE count, mean/p95/max latency, peak RSS.

Exit status is non-zero if accuracy < `--min-accuracy` (default 0.98) or
any false RELEASE occurs. The unittest gate in `tests/test_evaluation_suite.py`
requires 100% on both expanded and critical suites.

## Held-out discipline

- Original benchmarks v1–v3 stay byte-identical and are never ingested.
- The expanded suite is evaluation-only; do not copy its cases into
  training seeds. New training examples must use fresh values/phrasings.
- The blind set uses a different RNG seed and its prompt hashes are
  registered; `training/learning_pipeline.py` refuses any candidate whose
  normalized prompt hash matches. Honest limitation: in a public repo the
  blind file itself is readable — the hash registry prevents the *pipeline*
  from ingesting it, it does not create secrecy. Treat blind results as
  contamination-resistant, not cryptographically blind.

## Zero false RELEASE — scope

Zero false RELEASE is required on `critical_release_suite.json` before any
model/adapter promotion. That is a defined-suite gate, **not** proof of
universal real-world safety. All inspection outputs remain advisory.
