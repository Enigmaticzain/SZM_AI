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
| `tests/test_selflearn.py` | CPU-only stdlib/unittest suite (no torch/unsloth needed) |
| `selflearn_seed_inbox/` | Six authored seed engineering notes for pipeline testing; not "recovered" data |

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

## Current status (2026-12-17)

- Local pipeline implemented and **CPU-only tests pass** (18 tests). Seed ingestion accepts 6/6 notes; replay split is 4 train / 2 eval by source file.
- No remote self-learning training/evaluation run has been executed yet after this rewrite.
- The fresh Colab T4 runtime had 15.5 GB free VRAM but old `/content` artifacts and packages (`unsloth`, `trl`, `bitsandbytes`) were absent after the runtime reset. Earlier Qwen3/Qwen2.5 adapters that lived only in `/content` were not persisted and are not in GitHub.
- `acceptance_benchmark_v1.json` is a reconstruction of the rubric in `ENGINEERING_BENCHMARK_V1.md`; the original ephemeral `benchmark-v1.json` was lost in the reset. Treat this as a rebuilt acceptance gate, not the byte-identical original.
