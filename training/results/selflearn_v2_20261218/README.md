# SZM AI self-learning v2 run artifacts (2026-12-18)

Small, non-weight artifacts from the second completed run of the additive
self-learning pipeline on the connected Colab Tesla T4. All files here were
reconstructed from 16 individually checksummed base64 pieces, the reassembled
bundle SHA-256 was verified, and every extracted file was checked against the
hash measured on the runtime.

## Provenance

- **Fresh work dir:** `/content/szm_ai_training_v3` (the v1 workspace
  `/content/szm_ai_training_v2` was left untouched).
- **Base model:** `unsloth/Qwen3-4B-Instruct-2507` (Qwen3-4B-Instruct-2507,
  Apache 2.0), loaded 4-bit with Unsloth.
- **Additive seeds:**
  - v1: `training/selflearn_seed_inbox/engineering_qa_seed.jsonl`, 92 rows,
    SHA-256 `b307f5fec2e0431648ea26f4661be10b1c855701568d8b28042e82842cf0439b`.
  - v2: `training/selflearn_seed_inbox_v2/engineering_qa_seed_v2.jsonl`,
    51 rows (24 balanced interval drills: 8 PASS / 8 REVIEW / 8 FAIL, 18
    numeric, 6 missing-input, 3 traceability), SHA-256
    `78d710b25248c6bd466890d0eab911a1d444295788f5e8be25570ddc339dbedc`,
    plus 3 explanatory notes.
- **Ingestion (append-only):**
  - v1: 7 inbox files, 98 records appended, 0 rejected, 0 duplicates; corpus
    SHA-256 `9976d10426a1ec374f9866c80f6a9a290fec52e8b7d165b462570b4913fc25c3`.
  - v2: 4 inbox files, 55 new records appended, 4 note chunks rejected by the
    quality filters, 0 duplicates; cumulative corpus 153 records, SHA-256
    `e72ae457858b46aa6438f504bfb60c68386fba73f9800a981b20407aed9ef91b`.
- **Replay:** `data/replay_e72ae457858b`, 151 train / 2 eval records.
  `prepare_replay.py` groups whole source files; `--eval-fraction 0.1` keeps
  only the two small held-out sources (`drag_calc.txt`, `lift_calc.txt`) out
  of training so every new v2 drill and note enters training.
  Train SHA-256 `ece7c3a85d6b5e9b5619c0557ee5e4eb48bcc316de093c6f7fc48ae236ba679e`;
  eval SHA-256 `63c9b9d5e4ac9df954d9a689cd5621f34cca5e3e19175062ce3eabcb2f8dd7ab`.
- **Training:** `continual_train.py`, 2 epochs, lr `5e-5`, grad_accum 4,
  batch_size 1, max_seq_len 768, LoRA r 16, seed 3407, 76 optimizer steps.
  Trainable parameters 33,030,144. `train_runtime` 265.46 s,
  `training_seconds` 266.17, final `train_loss` `1.0743875924105708`.
  Adapter `v0002_e72ae457`, created `2026-12-18T01:02:02Z`.
- **Acceptance benchmark:** `training/acceptance_benchmark_v1.json`,
  benchmark id `engineering-acceptance-v1-reconstructed`, SHA-256
  `240ab8167422983d704312c27e546dd08a10df379e9c256b84fc431ccc70bbaa`.
  Greedy decoding (`do_sample=false`, `max_new_tokens=128`, `max_seq_len=768`).
- **Baseline strict score:** **7/10**; fails `energy`, `interval`, `reject`.
- **Candidate strict score:** **9/10**; fixes `interval` (`FINAL: REVIEW`) and
  `reject` (`FINAL: FAIL`), failed guards `[]`, still fails `energy`.
- **Promotion gate:** promoted at `2026-12-18T01:04:18Z` with gain +2 and no
  guard regressions; registry status is `promoted`.

## Remaining known failure

- `energy`: the candidate answers `FINAL: 7.5 Wh` instead of `75 Wh`
  (`180 W x 25 min / 60 min` was evaluated as `7.5 Wh`). This is the same
  arithmetic error as the base model and reinforces that arithmetic and unit
  conversion stay in the deterministic engineering part, not in the language
  model. The strict scorer was not weakened.

## Weight backup limitation

The adapter weights (`adapter_model.safetensors`, 132,187,888 bytes) plus
tokenizer/training files exist only in ephemeral
`/content/szm_ai_training_v3/checkpoints/adapters/v0002_e72ae457` on the Colab
runtime. `/content/drive` is not mounted and no Google Drive, Hugging Face, or
GitHub credential environment variables were present in the runtime, so no
durable weight backup was made. This repository contains reports, logs,
registry/gate metadata, configuration, and bundle bytes only; do not treat the
weights as durably persisted.

## Bundle and contents

The archive `v2_artifacts.tar.xz` is 9,392 bytes with SHA-256
`0f9ae5c4b84704c733fcf3fa5af4bdb3e5d59ae572bade6d1cf3d02bde895da1`;
it contains the 13 files below. Extraction was verified file by file.

| File | Size (bytes) | SHA-256 |
|------|-------------:|---------|
| `checkpoints/registry.json` | 2,218 | `bb46969732b7bb772a9bbf1247d94bf36f5f393c3f41213eb58a9bf2c932b637` |
| `checkpoints/adapters/v0002_e72ae457/adapter_config.json` | 1,363 | `4dfebc87891f9697e40fd9b832efd13245284904cd058782681f92ffede8cf4a` |
| `checkpoints/adapters/v0002_e72ae457/training_summary.json` | 1,225 | `26607ed1bb520de5652926c865fa519a412bd6654d0832ad63c3c0b9a1fa0b35` |
| `checkpoints/adapters/v0002_e72ae457/gate_result_20261218T010418Z.json` | 1,145 | `2a2c9c999bc3cb8d51f158ba72ce639e4824a54e13b29703a9725e7026596b28` |
| `eval/base.json` | 5,002 | `3e9b06499aef46e5594d01b98731f4ba851d9599bcf5f7e0dffda50853882762` |
| `eval/v0002.json` | 3,636 | `3635366537740be54b70aa82152d8a51595ab9e7fa446605eb1f23c9d7c0658e` |
| `eval/base.log` | 4,866 | `577fd7dc16e38589a332769299d7584e547806cd449f6555ac1aa459efd07b14` |
| `eval/v0002.log` | 5,618 | `b3fe65ba34ed9289fd67747066c69aacdbaf84e0f7561c27d5d7ed33057e6c2e` |
| `eval/promote.json` | 1,455 | `1851a9314cbc0e70d6ccb4265611edf6d1dc14bdb7d18d21856e9507624e7978` |
| `ingest_v1.json` | 550 | `384f0a96bd6f75fd44789c7322807dfd707f9a781efc0af45347f22dedcbbc6c` |
| `ingest_v2.json` | 1,252 | `d7a94ba2280234467122cd05f804e965f76bb782031450c7372a8e3f76c8ac04` |
| `data/replay_e72ae457858b/manifest.json` | 1,648 | `d16129f6511c101ae9dd25bb22470c80b9d3c6584e4943c7724759fc017ae076` |
| `train.log` | 25,642 | `1ffb34f694992b845921346581042719a926907c165691defaddbb8e6e42a03a` |
| `v2_artifacts.tar.xz` | 9,392 | `0f9ae5c4b84704c733fcf3fa5af4bdb3e5d59ae572bade6d1cf3d02bde895da1` |
