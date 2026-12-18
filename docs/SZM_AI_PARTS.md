# SZM AI — part-first architecture

## Why parts instead of one model

A single language model asked to do engineering work has to do arithmetic,
unit conversion, tolerance reasoning, traceability policy, and answer-format
control at the same time.  That is why a base model can produce a plausible
paragraph and still get a disposition or a unit wrong.  SZM AI therefore
divides the assistant into independent parts with typed contracts, tests each
part on CPU, and assembles them behind one small router.

The model is **not** the source of truth for calculations or dispositions.  It
is an optional reasoning part used only when no deterministic part accepts the
request.

## Parts

| Part | Module | Responsibility | Depends on a model? |
|---|---|---|---|
| Units / quantities | `szm_ai/units.py` | Normalize units, convert compatible dimensions, extract quantities from text | No |
| Engineering calculators | `szm_ai/parts/engineering.py` | Energy, diametral clearance, thermal rise, Nyquist frequency, symmetric reactions, mass flow | No |
| Inspection / disposition | `szm_ai/parts/inspection.py` | PASS / REVIEW / FAIL from uncertainty intervals, HOLD / RELEASE from traceability, INSUFFICIENT from missing inputs | No |
| Knowledge retrieval | `szm_ai/parts/knowledge.py` | Return source-tagged explanatory evidence (no invented final value) | No |
| Model reasoning | `szm_ai/parts/reasoning.py` | Optional last-resort backend behind the `ModelBackend` protocol | Yes, optional |
| Benchmark | `szm_ai/benchmark.py` | Run the fixed acceptance benchmark through the assembled system using `training/score_acceptance.py` | No |
| Assembler / CLI | `szm_ai/assembly.py`, `szm_ai/cli.py` | Route a request through ordered parts and render one answer | No |

All core modules are standard-library only.  Torch, transformers, peft, or a
remote API are never imported unless a caller supplies a model backend.

## Contracts

`szm_ai/contracts.py` defines the whole interface between parts:

- `EngineeringRequest(question, context, metadata)` — one question.
- `PartResult(part, final, explanation, calculations, evidence, warnings, confidence)` —
  the answer fragment.  `final` is the exact value/disposition for the single
  leading `FINAL:` line; it may be `None` for evidence-only answers.
- `Part` protocol — `handle(request) -> Optional[PartResult]`.  Returning
  `None` means "not my job"; no part knows about any other part.

`PartResult.render()` guarantees one leading `FINAL:` line when `final` is set,
followed by explanation and optional warnings.

## Assembly order and routing

`default_parts()` in `szm_ai/assembly.py` builds the stack in this order:

1. **Inspection** — runs before arithmetic so a disposition question is never
   answered by a number that merely looks similar.
2. **Engineering** — six deterministic calculators with unit-checked inputs.
3. **Knowledge** — lexical retrieval over curated engineering notes; returns
   evidence, not a `FINAL:` value.
4. **Reasoning** — only present when a `ModelBackend` is supplied, and only
   reached if every deterministic part returned `None`.

`SzmAI.answer(question)` calls each part in order and returns the first
`PartResult`.  If nothing claims the request, it returns an explicit
`assembly` result with `final=None` and a warning instead of guessing.

CLI:

```bash
python3 -m szm_ai "A lab heater draws 180 W for 25 min. Energy in Wh?"
python3 -m szm_ai --parts
python3 -m szm_ai --benchmark
```

## Deterministic correctness

- Unit conversion is dimension-checked; incompatible conversions raise.
  Formatting trims floating-point noise (`0.2400000000000019 -> 0.24`).
- Calculators return a `Calculation` record with formula, numeric result, unit,
  inputs, and assumptions, so every number is inspectable.
- Inspection compares the **full uncertainty interval** against the allowable
  range:
  - fully contained → `PASS`;
  - disjoint → `FAIL`;
  - overlapping but not contained → `REVIEW`.
- Missing required inputs → `INSUFFICIENT` and the explanation names the missing
  force/load.
- Missing or expired traceable calibration evidence → `HOLD`.
- A broken optional model backend is contained as a warning; it cannot take
  down the deterministic pipeline.

## Verification

Run locally with no GPU:

```bash
python3 -m unittest discover -s tests -v          # 36 tests
python3 -m unittest discover -s training/tests -q # 23 tests
python3 -m szm_ai --benchmark                     # score: 10/10
```

The CLI benchmark reuses `training/score_acceptance.py`, the same strict gate
applied to trained adapters: single leading `FINAL:` line, exact unit, numeric
match within `1e-6`, or exact disposition, plus the missing-input guard.

## Live T4 experiment: routing versus model-only

On 2026-12-18, a fresh Colab Tesla T4 ran `unsloth/Qwen3-4B-Instruct-2507`
(Apache 2.0, 4-bit) as two controls against the same 10-case benchmark:

| System | Score |
|---|---|
| Qwen3-4B answering alone | 7/10 |
| Qwen3-4B as a router to part labels | 14/14 routing decisions |
| Assembled deterministic SZM AI core | 10/10 |

Model-only failures were inspected, not just counted:

- `energy`: computed `180 W × 25/60 h` as `7.5 Wh` instead of `75 Wh`.
- `interval`: emitted two `FINAL:` lines (`PASS`, then `REVIEW`) even though its
  own explanation reached `REVIEW`.
- `reject`: called a disjoint uncertainty interval `REVIEW` instead of `FAIL`.

The model routed all 10 benchmark requests plus 4 extra requests correctly.
This supports the architecture: keep arithmetic, units, and dispositions in
tested deterministic parts; use the model for language/routing where it is
strong, not as the arithmetic or policy authority.

Raw evidence is archived at
`training/results/model_part_eval_20261218/model_part_eval.json`
(SHA-256 `3027a5d2d90792cad1e527d291f0edb06780295f2ddd5b3e901440c916ee7654`).
The 10/10 assembled score is system-level correctness using deterministic
parts; it is not a claim that model weights improved.

## Self-learning additions (v2)

`training/build_selflearn_seed_v2.py` regenerates an additive inbox under
`training/selflearn_seed_inbox_v2/` without modifying v1 files:

- 51 Q/A rows: 24 balanced interval drills (8 PASS, 8 REVIEW, 8 FAIL), 18
  numeric drills, 6 missing-input drills, 3 traceability drills.
- 3 explanatory notes: `disposition_semantics.txt`,
  `unit_consistency.txt`, `calibration_traceability.txt`.
- All numbers are fresh and distinct from the held-out acceptance benchmark.

Ingestion is append-only.  `prepare_replay.py` groups whole source files into
train/eval; the v2 run used `--eval-fraction 0.1` so only the same small
holds (`drag_calc.txt`, `lift_calc.txt`) stayed out of training while the new
v2 seed and notes joined the training split.

### v2 run result

The executed v2 run ingested the v1 and v2 seeds into a 153-record corpus
(SHA-256 `e72ae457858b46aa6438f504bfb60c68386fba73f9800a981b20407aed9ef91b`),
built a 151 train / 2 eval replay, and trained adapter `v0002_e72ae457` for
76 optimizer steps (266 s, final train loss `1.0744`).  On the strict
acceptance benchmark the baseline scored 7/10 and v0002 scored 9/10: it fixed
`interval` (`REVIEW`) and `reject` (`FAIL`) with no guard regressions and was
promoted with gain +2.  It still failed `energy` (`7.5 Wh` instead of
`75 Wh`), which is an arithmetic error the deterministic engineering part
already handles correctly.  This is the central lesson of the split: the
model learns format and disposition patterns, while arithmetic and units
stay in tested deterministic code.

Small artifacts are archived at
`training/results/selflearn_v2_20261218/`; the bundle SHA-256 is
`0f9ae5c4b84704c733fcf3fa5af4bdb3e5d59ae572bade6d1cf3d02bde895da1` and every
extracted file hash was verified.  The adapter weights remain only on the
ephemeral Colab runtime and are not durably backed up.

## Next parts to add

- A lazy optional backend that adapts a promoted Qwen adapter to
  `ModelBackend` without importing torch on CPU paths.
- More deterministic calculators and inspection rules, each with unit tests.
- An HTTP/IPC surface over `SzmAI` for the desktop UI, keeping the strict
  answer format.
- Retrieval upgrades (indexing/embeddings) that keep citations and never emit
  a `FINAL:` number.
- Durable adapter storage so promoted weights survive ephemeral runtimes.
