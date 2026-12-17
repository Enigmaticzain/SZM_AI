# SZM AI self-learning pipeline

This is a **candidate continual-learning pipeline**: useful engineering notes are ingested into a cumulative replay corpus, the current open-weight model is QLoRA-tuned on all accepted knowledge, and a strict held-out acceptance gate decides whether the new adapter may be used. Training loss alone never promotes an adapter.

## What "self-learning" means here (honest scope)

Two separate things are often conflated:

1. **Retrieval/context injection** — putting a note into the prompt. This does not change model weights and is not implemented here yet.
2. **Weight updates** — QLoRA training on the accumulated corpus, versioned adapters, and an acceptance gate. That is what this pipeline automates.

Ingestion is heuristic (`ingest.py`): it filters junk/link dumps, extracts note chunks and optional curated Q/A JSONL rows, and records provenance. It cannot judge whether a note is technically true. Only ingest reviewed engineering material, and keep deterministic calculators/checks for safety-critical numbers. The fixed acceptance benchmark is small and synthetic; passing it is a minimum bar, not a guarantee of engineering reasoning.

## Pipeline

```
inbox notes ──ingest.py──▶ data/engineering_corpus.jsonl (append-only, hash-deduped)
                               │
                         prepare_replay.py
                               ▼
              data/replay_<corpus12>/train.jsonl + eval.jsonl (split by source file)
                               │
                        continual_train.py
                               ▼
       checkpoints/adapters/vNNNN_<corpus8>/ + registry.json status=candidate
                               │
        evaluate_adapter.py (base and candidate, same prompt/decoding)
                               ▼
       promote_adapter.py ── strict score + guard regression gate ──▶ promoted / rejected
                               │
                            infer.py ──▶ loads only latest promoted adapter
```

### Files

| File | Role |
|------|------|
| `selflearn_common.py` | Shared prompt/completion format, hashing, completion-only label masking |
| `ingest.py` | Append-only ingestion with quality filters and source metadata |
| `prepare_replay.py` | Deterministic cumulative replay split grouped by source file |
| `continual_train.py` | Versioned QLoRA training on the replay corpus; registers candidates |
| `registry.py` | Additive adapter registry; never reuses or overwrites an adapter directory |
| `acceptance_benchmark_v1.json` | Fixed 10-case held-out gate (reconstructed from `ENGINEERING_BENCHMARK_V1.md`; never ingested) |
| `score_acceptance.py` | CPU-only strict scorer and gate logic |
| `promote_adapter.py` | Applies the gate and records `promoted` / `rejected` without deleting artifacts |
| `evaluate_adapter.py` | Runs base/candidate generation on the benchmark (GPU) |
| `infer.py` | Inference using the latest promoted adapter; explicit `--adapter`/`--no-adapter` overrides |
| `build_selflearn_seed.py` | Deterministic generator for the curated 92-row Q/A seed drills (`selflearn_seed_inbox/engineering_qa_seed.jsonl`) |
| `tests/test_selflearn.py` | CPU-only stdlib/unittest suite (no torch/unsloth needed) |
| `selflearn_seed_inbox/` | Six authored seed engineering notes plus the curated 92-row Q/A seed; smoke-test data, not "recovered" data |
| `results/selflearn_v1_20261217/` | Preserved reports, logs, registry/gate metadata, and README from the 2026-12-17 T4 run (no weights) |

### Promotion gate

A candidate is promoted only when **all** hold:

1. Baseline report has `adapter: null`; candidate report points at the registered adapter directory.
2. Both reports cover every benchmark case exactly once.
3. Candidate strict score exceeds baseline by at least `--min-gain` (default 1 point out of 10).
4. No guard case passed by baseline regresses on the candidate. Guard cases are the inspection dispositions (`interval`, `reject`), missing-input detection (`insufficient`), and traceability (`traceability`).

Rejected and superseded adapters stay on disk and in `registry.json`; `infer.py` auto-loads only the highest-version `promoted` entry.

## Reproduction

### CPU-only checks (no GPU, no ML packages needed)

```bash
cd SZM_AI_repo_audit
python3 training/ingest.py --work-dir /tmp/szm_selflearn_demo \
    --inbox training/selflearn_seed_inbox
python3 training/prepare_replay.py --work-dir /tmp/szm_selflearn_demo
python3 training/continual_train.py --work-dir /tmp/szm_selflearn_demo --dry-run
python3 -m unittest discover -s training/tests -v
```

### Colab T4 workflow

Prerequisites on the remote runtime (reuse the existing pinned environment if available):

```bash
pip install -q unsloth
pip install -q --no-deps trl peft accelerate bitsandbytes transformers datasets
```

Then from a directory containing the repo's `training/` files:

```bash
export WORK=/content/szm_ai_training
mkdir -p "$WORK/inbox"
# copy reviewed notes into $WORK/inbox (or copy training/selflearn_seed_inbox/* for a smoke test)

python3 training/ingest.py --work-dir "$WORK" --inbox "$WORK/inbox"
python3 training/prepare_replay.py --work-dir "$WORK"
python3 training/continual_train.py --work-dir "$WORK" \
    --base-model unsloth/Qwen3-4B-Instruct-2507 --max-seq-len 768 \
    --epochs 1 --lr 8e-5 --grad-accum 4
# note the printed adapter version N and directory

python3 training/evaluate_adapter.py --work-dir "$WORK" \
    --out "$WORK/eval/base.json"
python3 training/evaluate_adapter.py --work-dir "$WORK" \
    --adapter "$WORK/checkpoints/adapters/vNNNN_xxxxxxxx" \
    --out "$WORK/eval/vNNNN.json"

python3 training/promote_adapter.py --work-dir "$WORK" --version N \
    --baseline "$WORK/eval/base.json" --candidate "$WORK/eval/vNNNN.json"

python3 training/infer.py --work-dir "$WORK" --question "A lab heater draws 180 W for 25 min. Energy in Wh?"
```

To continue from an existing adapter, pass `--init-adapter <adapter_dir>` to `continual_train.py`. Do not apply `PeftModel.from_pretrained` and then `FastLanguageModel.get_peft_model` to the same model; that double-wraps LoRA.

## Preservation rules

- **Never delete** previous adapters, checkpoints, datasets, or source notes. `registry.py` allocates a fresh `vNNNN_<hash>` directory and refuses duplicate versions; `promote_adapter.py` only updates metadata status and writes gate evidence into the adapter directory.
- **Corpus is append-only.** `ingest.py` loads existing record hashes, skips duplicates, and appends only new records. Rerunning is idempotent.
- **Replay splits are versioned** by corpus hash under `data/replay_<sha12>/`; the underlying corpus is untouched.
- **GitHub holds scripts/docs, not large weights.** `/content` in Colab is ephemeral and disappears on runtime reset. Before spending GPU time, persist adapters/datasets to durable storage (Drive mount or an artifact store); private keys never leave your machine.

## Fixed bugs relative to the early chat draft

- `infer.py` now passes `input_ids` / `attention_mask` tensors to `generate` instead of `**ids`.
- `continual_train.py` no longer depends on undefined globals `tok`/`instruction`; formatting comes from `selflearn_common.py`.
- Training masks prompt tokens and verifies that the full chat template starts with the generation prompt; a mismatch is rejected instead of silently training wrong labels.
- No double LoRA wrapping: a fresh run calls `get_peft_model`; a warm start uses `PeftModel.from_pretrained(..., is_trainable=True)`.
- Training writes versioned adapter directories and registers candidates; inference only auto-loads promoted adapters.
- Threshold/acceptance decisions are separate from training loss and are unit-tested on CPU.

### Corrected training target and seed format (2026-12-17)

- Earlier v3 candidates produced collapsed one-line answers and scored 0/10 under the strict scorer. Root cause: rendering the assistant turn through the Qwen3 chat template wrapped the completion in thinking-template tokens, so training targets did not match the plain `FINAL: ...` completion seen at inference.
- `continual_train.py` now builds the prompt with the chat template and encodes the completion directly with `tokenizer.encode(completion, add_special_tokens=False)` plus EOS; labels still mask the prompt tokens.
- `build_selflearn_seed.py` regenerates all drills so the first line is only the answer/disposition (`60 Wh`, `PASS`, `INSUFFICIENT`, etc.) and the explanation starts on the next line. `tests/test_selflearn.py` enforces both target alignment and seed first-line format.

## Run record (2026-12-17, Colab Tesla T4)

Executed on the connected T4 in fresh work dir `/content/szm_ai_training_v2`; old `/content/szm_ai_training` was left untouched. Small artifacts are preserved under `training/results/selflearn_v1_20261217/` (see its README for checksums and full metadata).

- **Local checks:** 21/21 CPU-only tests pass.
- **Ingest:** corrected 92-row curated seed (SHA-256 `b307f5fec2e0431648ea26f4661be10b1c855701568d8b28042e82842cf0439b`) plus seed notes → 98 records appended, 0 rejected, corpus SHA-256 `7f9f2e59abf89d3c58f7a6de981849392ac14302b6d3f27616c36ce196a7edd6`.
- **Replay:** `replay_7f9f2e59abf8` has 96 train / 2 eval records, split by source file (`drag_calc.txt`, `lift_calc.txt` held out).
- **Training:** `unsloth/Qwen3-4B-Instruct-2507`, 2 epochs, lr 5e-5, grad_accum 4, max_seq_len 768, 48 steps, 164.77 s, train_loss `1.483907924965024`; adapter `v0001_7f9f2e59` (143,634,555 bytes).
- **Acceptance (reconstructed v1, SHA-256 `240ab8167422983d704312c27e546dd08a10df379e9c256b84fc431ccc70bbaa`, strict):**
  - Base: **7/10** — fails `energy`, `interval`, `reject`.
  - Candidate `v0001`: **9/10** — fixes `energy` and `reject`, still fails `interval`; guards pass without regression. It emits `FINAL: PASS` for `interval` although its own explanation notes the interval is not fully contained (correct answer is `REVIEW`).
- **Promotion:** gate promoted `v0001_7f9f2e59` at 2026-12-17T19:09:42Z (gain +2, no guard regressions); registry status `promoted`.
- **Inference smoke:** default `infer.py` auto-loaded the promoted adapter and answered:
  `FINAL: 75 Wh` / `Energy = power x time = 180 W x 25 min = 180 W x 25/60 h = 75 Wh.`
- **Weight backup limitation:** the adapter weights exist only in ephemeral `/content/szm_ai_training_v2/checkpoints/adapters/v0001_7f9f2e59`. `/content/drive` was not mounted and no Drive/HF/GitHub credentials were available in the runtime, so weights are **not** durably backed up; only reports/logs/metadata are in GitHub. Earlier adapters remain only in prior ephemeral locations and are not assumed present.
- **Benchmark caveat:** `acceptance_benchmark_v1.json` is a reconstruction of the rubric in `ENGINEERING_BENCHMARK_V1.md`; the original ephemeral `benchmark-v1.json` was lost in a runtime reset.
