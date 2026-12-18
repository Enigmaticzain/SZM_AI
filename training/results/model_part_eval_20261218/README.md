# Live T4 model-as-router experiment (2026-12-18)

Small, checksummed artifact from an executed Colab Tesla T4 experiment. No
model weights were changed for this experiment.

## Setup

- **Runtime:** fresh Colab Tesla T4 (15,360 MiB), Python 3.13.18, torch
  2.14.1+cu130, transformers 5.18.0, Unsloth 2026.12.10, CUDA available.
- **Model:** `unsloth/Qwen3-4B-Instruct-2507` (Apache 2.0), loaded 4-bit with
  Unsloth; greedy decoding.
- **Benchmark:** `training/acceptance_benchmark_v1.json` (10 cases), SHA-256
  `240ab8167422983d704312c27e546dd08a10df379e9c256b84fc431ccc70bbaa`, scored
  by `training/score_acceptance.py`.
- **Extra routing probes:** 4 additional requests covering `engineering_calc`,
  `knowledge`, `insufficient`, and `traceability`.

## Results

| Measurement | Result |
|---|---|
| Model-only answers (strict score) | **7/10** |
| Model-as-router label decisions | **14/14** (10 benchmark + 4 extra) |
| Assembled deterministic SZM AI core (separate CPU run) | **10/10** |

Model-only failures:

- `energy`: `FINAL: 7.5 Wh` (arithmetic slip for 180 W for 25 min; expected
  `75 Wh`).
- `interval`: emitted two `FINAL:` lines (`PASS` then `REVIEW`) even though the
  explanation concluded `REVIEW`; expected single `FINAL: REVIEW`.
- `reject`: answered `FINAL: REVIEW` for a disjoint uncertainty interval;
  expected `FINAL: FAIL`.

All 14 routing probes were classified to the intended part label.

## Interpretation

The model is a strong language/router component but not a reliable arithmetic
or disposition authority.  The assembled core keeps those responsibilities in
deterministic, unit-tested parts; the model is optional and last in the
pipeline.  The 10/10 assembled score is system-level correctness, not evidence
of improved model weights.

## File

| File | Size | SHA-256 |
|---|---|---|
| `model_part_eval.json` | 6,286 bytes | `3027a5d2d90792cad1e527d291f0edb06780295f2ddd5b3e901440c916ee7654` |
