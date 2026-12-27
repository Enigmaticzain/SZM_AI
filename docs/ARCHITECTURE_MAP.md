# SZM AI verified architecture map

Audit basis: repository at `5f14859` (branch base) inspected file-by-file,
claims re-verified by running the code. Items marked **before** describe
that baseline; **now** describes this branch. Anything not listed as
verified was not observed working.

## 1. What genuinely works — deterministic engineering core (Python, stdlib only)

| Component | Module | Verified behaviour |
|---|---|---|
| Units/quantities | `szm_ai/units.py` | Dimension-checked conversion; case-preserved MW/mW, MPa/Pa; separator-flexible quantity finding (`N m`, `Nm`, `newton metres`, `kg / m^3`, `Pa s`); absolute-vs-difference temperature helpers with absolute-zero rejection |
| Inspection | `szm_ai/parts/inspection.py` | Interval PASS/FAIL/REVIEW from full uncertainty interval; clause-level traceability RELEASE/HOLD requiring explicit evidence; INSUFFICIENT naming the missing input. REVIEW on conflicting ranges / negative uncertainty |
| Calculators | `szm_ai/parts/engineering.py` + `CALCULATOR_SPECS` registry | 35 deterministic calculators, each with stable id, formula, source, applicability (registry: `python3 -m szm_ai --calculators`) |
| Knowledge | `szm_ai/parts/knowledge.py` | Curated keyword retrieval returning source-tagged evidence, never a `FINAL:` number |
| Model reasoning | `szm_ai/parts/reasoning.py` | Optional last-resort `ModelBackend`; contained failures; labelled unverified; cannot override deterministic parts (assembly order) |
| Assembler/CLI/benchmark | `assembly.py`, `cli.py`, `benchmark.py` | Ordered routing inspection → engineering → knowledge → model; structured answer contract; strict scorer shared with training gate |

Verified scores (this branch): acceptance v1 10/10, v2 17/17, v3 22/22
(originals unchanged); expanded evaluation 564/564; blind 565/565;
critical release gate 31/31 with zero false RELEASE.

## 2. Distinctions the codebase previously blurred

| Claim type | Reality in this repo |
|---|---|
| Deterministic engineering intelligence | `szm_ai` parts above. Real, unit-tested, CPU-only |
| Language-model inference | Only via optional backends: Ollama HTTP (desktop) or Colab-loaded adapters (training). No model runs in the default assembly |
| Retrieval | `KnowledgePart` (7 curated notes) and TS statistical retrieval over user documents |
| Local statistical models | `src/utils/localLanguageModel.ts` is term/chunk scoring over user-loaded documents — not a neural/language model despite the name |
| Persistent memory | `memorySystem.ts` = interaction records in localStorage (history) |
| Conversation history | Console messages + `aiMultiplexer.ts` AI-to-AI chat logs |
| Candidate storage mislabelled "learning" | `learningEngine.ts` stored snippets with `confidence: 0.8, processed: true` (**before**). Now `unverified-candidate`, confidence 0 |
| Training dataset preparation | Real: `training/ingest.py`, `prepare_replay.py`, seed builders; now also `training/learning_pipeline.py` gated export |
| Actual model-weight training | Real but Colab/GPU-only: `continual_train.py` QLoRA runs with archived results (`training/results/`). Weights mostly not in this repo (v3 adapter backed up as a GitHub release asset per docs) |
| Automatic learning | **Did not exist** in the desktop app. `ollamaIntegration.trainWithData` stores a prompt string in localStorage (simulated). Controlled pipeline now exists in Python; it gates, never auto-promotes |

## 3. Disconnected functionality found (before → now)

- **Desktop never called the Python core.** No reference to `szm_ai`,
  subprocess, or IPC engineering channel in `src/`, `main.cjs`,
  `preload.cjs` (grep-verified). The Console used local statistical
  retrieval + web search + Ollama only.
  → **Now:** `engineering:ask` IPC (main.cjs/preload.cjs) +
  `engineeringClient.ts` + dev HTTP bridge; Console asks the core first.
  Verified by subprocess/HTTP end-to-end script; Electron GUI itself was
  not launched in this environment (reviewer step, stated in PR).
- Calculator registry existed only as an anonymous function tuple.
  → **Now:** `CALCULATOR_SPECS` with id/formula/source/applicability.
- Confidence numbers (0.85/0.8/0.95) had no documented semantics.
  → **Now:** `CONFIDENCE_SEMANTICS` in contracts; TS stores use 0 =
  "not assessed"; structured answers carry `verification_status`.
- No expanded/blind evaluation; promotion gate used only the 10-case v1.
  → **Now:** 564-case expanded suite, 31-case critical gate, 565-case
  blind set with prompt-hash contamination registry.
- No Forge interface. → **Now:** `forge_integration/` contract 1.0.

## 4. Misleading claims corrected

1. False RELEASE decisions (3 reproduced) — fixed clause-wise; permanent
   regression tests. Root cause was document-wide substring matching.
2. `10 N m` not routing (only `N·m` worked) — fixed in units layer.
3. "Learning" from storage — relabelled candidate/unverified throughout.
4. `localLanguageModel` naming — documented as statistical retrieval.
5. Any reading of benchmark 10/10 as model quality — docs already said
   system-level; README/policy restate: deterministic ≠ trained model.

## 5. Remaining known limitations (honest)

- Natural-language coverage is regex/keyword based: novel paraphrases,
  indirect references and multi-entity questions outside the templates
  will decline (assembly "unanswered") rather than guess. That is safe
  but incomplete; the expanded suite measures only templated families.
- Calculators cover well-known closed-form relations only; no FEA/CFD,
  no optimisation solver, no material-selection reasoning in the core
  (nominal material data lives only in the Forge reference client).
- Absolute-temperature handling exists in `units.py` helpers and the
  conversion calculators; `convert()` remains linear/difference-only by
  design and is documented as such.
- Blind-set secrecy: hashes prevent pipeline ingestion; a public repo
  cannot make the blind answers secret.
- Desktop GUI launch, packaged-Electron Python discovery, and reviewer
  replay on Forge PRs #157/#158 remain open verification steps.
- `npx tsc --noEmit` has pre-existing errors in unrelated files; the
  shipped build (`npm run build`, Vite) passes.
