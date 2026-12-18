# SZM AI self-learning v3 run artifacts (2026-12-18)

Small, non-weight artifacts from the third completed run of the additive
self-learning pipeline on the connected Colab Tesla T4, this time using the
stronger Qwen3.5 9B Kimi-distilled base.  All files were transferred from the
runtime, and every extracted file was re-hashed locally against `SHA256SUMS`.

## Provenance

- **Fresh work dir:** `/content/szm_ai_training_v4` (prior workspaces
  `/content/szm_ai_training_v2` and `/content/szm_ai_training_v3` were left
  untouched).
- **Base model:** `khazarai/Qwen3.5-9B-Kimi-k3-Distilled` (Apache-2.0,
  18.0 GiB BF16), downloaded to `/content/model_dl/kimi_distilled_9b` and
  loaded 4-bit with Unsloth (`Qwen3_5ForConditionalGeneration`, ~8.57 GiB
  loaded).  Training and evaluation unwrap the returned `Qwen3VLProcessor` to
  its underlying `Qwen3_5Tokenizer` and pass `enable_thinking=False` so prompts
  end with a closed thinking block and answers start directly with `FINAL:`.
- **LoRA coverage:** the 12 Qwen3.5 target suffixes (`q_proj`, `k_proj`,
  `v_proj`, `o_proj`, `gate_proj`, `up_proj`, `down_proj`, plus hybrid
  linear-attention `in_proj_qkv`, `in_proj_z`, `in_proj_b`, `in_proj_a`,
  `out_proj`).  `adapter_config.json` confirms the regex includes all 12.
- **Additive seeds:**
  - v1: 92-row curated seed plus 7 notes; 98 records appended into the fresh
    corpus.
  - v2: 51-row curated seed plus 3 notes; 55 records appended (4 note chunks
    rejected by the quality filters, same as the prior v2 run).  Running
    cumulative total: 153 records.
  - v3: 81-row curated seed plus 3 notes; 90 records appended (81 Q/A rows
    and 9 accepted note chunks), 0 rejected.  Running cumulative total: 243.
  - The v1-to-v3 corpus is 243 records; its SHA-256 is
    `820f3054c5f980c8c8f5069ad9848d965f859e0a94052d4c5f6d1809b069e76c`.
    (Corpus bytes include ingestion timestamps, so this hash differs from the
    v2 run even with the same record counts.)
- **Replay:** `data/replay_820f3054c5f9`, **241 train / 2 eval records** with
  `--eval-fraction 0.1`.  The whole-source split keeps only `drag_calc.txt`
  and `lift_calc.txt` in eval; all 15 sources are train except those two.
  Train SHA-256 `1b82e43d9e551c27b9a658b6b715c10c9adfe4e5b5c5241a9aafd9905dda9950`;
  eval SHA-256 `a1ee24f843811302d924e78bcafdedaa89578715982565eef0e39a9b08eec735`.
- **Training:** `continual_train.py`, 2 epochs, lr `5e-5`, grad_accum 4,
  batch_size 1, max_seq_len 384, LoRA r 16, seed 3407, **122 optimizer steps**.
  All 241 train records tokenized with 0 skipped; max completion length 151
  tokens.  Trainable parameters 43,278,336.  `train_runtime` 440.97 s,
  `training_seconds` 441.75 s, final `train_loss` 0.5375108705004811.
  Adapter `v0001_820f3054`, created `2026-12-18T01:54:26Z`.  Peak observed
  `nvidia-smi` GPU use was 12,359 MiB of 14.7 GiB.
- **Acceptance benchmark:** `training/acceptance_benchmark_v1.json`,
  benchmark id `engineering-acceptance-v1-reconstructed`, SHA-256
  `240ab8167422983d704312c27e546dd08a10df379e9c256b84fc431ccc70bbaa`.
  Greedy decoding (`do_sample=false`, `max_new_tokens=128`, `max_seq_len=768`).
- **Baseline strict score:** **7/10**; fails `energy`, `interval`, and the
  `insufficient` guard (format `INSUFFICIENT (missing applied load)` is not the
  exact required disposition).  Base guards passed: `reject`, `traceability`.
- **Candidate strict score:** **9/10**; fixes `energy` (`75 Wh`, was `450 Wh`)
  and `insufficient` (exact `INSUFFICIENT` plus missing-force explanation);
  keeps `reject` (`FAIL`) and `traceability` (`HOLD`).  Failed guards:
  `["interval"]` (the candidate says `FINAL: PASS` and mistakenly calls the
  overlapping interval fully inside; expected `REVIEW`).
- **Promotion gate:** promoted at `2026-12-18T01:58:40Z` with gain +2 and no
  guard regressions; registry status is `promoted`.  Training loss was not
  used as an acceptance metric.

## Remaining known failure

- `interval`: the 9B Kimi-distilled model still emits `FINAL: PASS` for an
  uncertainty interval that overlaps but is not contained in the allowable
  range (`[8.032, 8.044]` vs `[8.000, 8.040]`), with an explanation that
  contradicts itself.  The deterministic `inspection` part handles this case
  correctly (`REVIEW`), and the assembled 10/10 benchmark routes it to that
  part.  This is another concrete example of why numerical comparison and
  disposition policy must remain in tested deterministic code rather than
  rely on model weights.
- Training logs contain 9 `grad_norm: nan` lines (7 early warm-up steps and
  one intermediate step) while loss values stayed finite and training
  completed; final candidate evaluation is the acceptance evidence.
- `causal_conv1d` was not installed, so Qwen3.5 linear-attention generation
  used the slower reference PyTorch fallback.  `xformers` was also unavailable
  in this Colab environment.

## Weight backup

The adapter weights (`adapter_model.safetensors`, 173,188,512 bytes, SHA-256
`e50b9ecd9e38222da68b0859f22094ad22475708215254137d3c80ec19ff37dd`) and
`adapter_config.json` are backed up as assets of the private GitHub release
`selflearn-v3-20261218`:
`https://github.com/Enigmaticzain/SZM_AI/releases/tag/selflearn-v3-20261218`.
The release notes include the same SHA-256 and training provenance.  To use
the backup, place `v3_adapter_model.safetensors` (renamed
`adapter_model.safetensors`) and `adapter_config.json` in one directory; the
tokenizer is supplied by the base model.

The user-reported Google Drive MCP connection was still not visible in this
session's tool catalog or `~/.config/opencode/opencode.json`, and
`/content/drive` was not mounted, so a Drive copy was not made.  The
ephemeral Colab copy remains at
`/content/szm_ai_training_v4/checkpoints/adapters/v0001_820f3054`, but the
GitHub release is the durable backup.

## Bundle and contents

`v3_artifacts.tar.xz` is 17,216 bytes with SHA-256
`234cb2d4b8d7585b03be13a9d3552661b63b6b056a4fc6790eedf815881a7e8e`.
`SHA256SUMS` lists the SHA-256 of all 19 extracted non-weight files; local
verification passed for every entry.

Included files: ingestion reports for v1/v2/v3, replay manifest, training log,
baseline and candidate evaluation reports/logs and strict scores, promotion
gate result, registry, replay manifest, adapter config/summary/tokenizer
template/model card, and the gate result inside the adapter metadata.  The
large adapter weights and tokenizer vocabulary (`tokenizer.json`, 20 MB) are
intentionally not included in this small artifact bundle.
