# SZM AI — part-first architecture

> **Addendum (intelligence-reliability upgrade):** counts and capabilities
> below describe the historical state at their writing. Current verified
> state: 35-calculator registry, 108 root tests, expanded evaluation
> 564/564, critical release gate 31/31 (zero false RELEASE), desktop IPC
> to this core, Forge contract 1.0. See `docs/ARCHITECTURE_MAP.md` and
> the root `README.md` — those supersede historical counts here.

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
| Units / quantities | `szm_ai/units.py` | Normalize units (case-preserving for symbols like MW vs mW), convert compatible dimensions including area and stress/pressure, extract quantities from text | No |
| Engineering calculators | `szm_ai/parts/engineering.py` | Energy, diametral clearance, thermal rise, Nyquist frequency, symmetric reactions, mass flow, stiffness, shaft power/torque, axial stress, worst-case tolerance stack-up | No |
| Inspection / disposition | `szm_ai/parts/inspection.py` | PASS / REVIEW / FAIL from uncertainty intervals, HOLD / RELEASE from calibration traceability, INSUFFICIENT from missing inputs | No |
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
2. **Engineering** — ten deterministic calculators with unit-checked inputs
   (the original six plus stiffness, shaft power, axial stress, and tolerance
   stack-up).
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
- Missing required inputs → `INSUFFICIENT`; the explanation names the missing
  force/load (also used for missing stiffness, shaft-power, stress, or energy
  inputs).
- Missing, expired, invalid, or unclear calibration traceability → `HOLD`; a
  valid current traceable calibration id with all checks passing → `RELEASE`.
- Units cover energy, power, force, length, area (`mm^2`, `cm^2`, `m^2`),
  stress/pressure (`Pa`, `kPa`, `MPa`, `GPa`, `N/mm^2`), temperature, frequency,
  flow, and more.  Exact-case unit symbols are resolved before lowercase
  aliases, so `MW` cannot silently become `mW`.
- Mechanical calculators: stiffness `k = F / δ` (N/mm or N/m), shaft power
  `P = T·ω` and reverse torque `T = P / ω`, axial stress `σ = F / A`, and
  worst-case stacked height `Σ(nominal ± tolerance)`.  Each rejects missing
  inputs rather than guessing.
- A broken optional model backend is contained as a warning; it cannot take
  down the deterministic pipeline.

## Verification

Run locally with no GPU:

```bash
python3 -m unittest discover -s tests -v          # 49 tests
python3 -m unittest discover -s training/tests -q # 33 tests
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

## Self-learning additions (v3) and Qwen3.5 run

`training/build_selflearn_seed_v3.py` generates an additive inbox under
`training/selflearn_seed_inbox_v3/` without modifying v1/v2 files:

- 81 Q/A rows: 12 energy arithmetic drills, 8 stiffness, 10 shaft power/torque,
  9 axial stress, 12 worst-case tolerance stack-up, 14 interval drills
  (including cm and m), 10 insufficiency drills, and 6 traceability drills.
- 3 explanatory notes (`arithmetic_energy_units.txt`,
  `mechanical_power_stress_stiffness.txt`, `calibration_release_evidence.txt`).
- Every numeric/disposition row is verified against the deterministic parts by
  `training/tests/test_seed_v3.py`; the 81 rows are unique and disjoint from the
  benchmark and v1/v2 seeds.

Training/evaluation support for Qwen3.5 hybrid models now lives in
`training/selflearn_common.py` and the training scripts: unwrap a
`Qwen3VLProcessor` to its `.tokenizer`, ensure pad fallback, expand LoRA targets
to linear-attention projections (`in_proj_qkv`, `in_proj_z`, `in_proj_b`,
`in_proj_a`, `out_proj`), and pass `enable_thinking=False` when the chat
template supports it so training and generation both use a closed thinking
block before the canonical `FINAL:` completion.

### v3 run result

A fresh remote work dir `/content/szm_ai_training_v4` ingested v1, v2, and v3
append-only into a 243-record corpus (SHA-256
`820f3054c5f980c8c8f5069ad9848d965f859e0a94052d4c5f6d1809b069e76c`), built a
241 train / 2 eval replay (`--eval-fraction 0.1`), and trained adapter
`v0001_820f3054` on `khazarai/Qwen3.5-9B-Kimi-k3-Distilled` (18 GiB BF16,
4-bit on the T4; 12 target module suffixes, 43,278,336 trainable parameters,
122 optimizer steps, 441.8 s, final train loss 0.5375, all 241 records
tokenized with max_seq_len 384).

On the strict acceptance benchmark the base scored **7/10** and candidate
`v0001` scored **9/10**: it fixed `energy` (`75 Wh` instead of `450 Wh`) and
the `insufficient` guard (exact `INSUFFICIENT` plus missing-force
explanation), with no guard regressions.  The promotion gate promoted it at
`2026-12-18T01:58:40Z` with gain +2.  It still fails `interval`, emitting
`FINAL: PASS` for an interval that overlaps but is not contained in the
allowable range (expected `REVIEW`) and giving a self-contradictory
explanation.  The deterministic inspection part answers that case correctly;
the assembled system remains 10/10.

Small non-weight artifacts are archived at
`training/results/selflearn_v3_qwen35_20261218/`; bundle SHA-256 is
`234cb2d4b8d7585b03be13a9d3552661b63b6b056a4fc6790eedf815881a7e8e` and all
extracted files verify against `SHA256SUMS`.  Adapter weights
(`adapter_model.safetensors`, 173,188,512 bytes, SHA-256
`e50b9ecd9e38222da68b0859f22094ad22475708215254137d3c80ec19ff37dd`) and
`adapter_config.json` are durably backed up as assets of the private GitHub
release `selflearn-v3-20261218`
(`https://github.com/Enigmaticzain/SZM_AI/releases/tag/selflearn-v3-20261218`).
The user-reported Google Drive MCP connection was not visible in this session
and `/content/drive` was not mounted, so a Drive copy still needs to be made
when that integration is available.

## Next parts to add

- A lazy optional backend that adapts a promoted Qwen adapter to
  `ModelBackend` without importing torch on CPU paths.
- More deterministic calculators and inspection rules, each with unit tests.
- An HTTP/IPC surface over `SzmAI` for the desktop UI, keeping the strict
  answer format.
- Retrieval upgrades (indexing/embeddings) that keep citations and never emit
  a `FINAL:` number.
- Durable adapter storage so promoted weights survive ephemeral runtimes.
