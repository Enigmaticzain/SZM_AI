# SZM AI self-learning v1 run artifacts (2026-12-17)

Small, non-weight artifacts from the first completed run of the corrected
self-learning pipeline on the connected Colab Tesla T4. All files here were
transferred from `/content/szm_ai_training_v2` and their SHA-256 hashes were
verified after transfer.

## Provenance

- **Fresh work dir:** `/content/szm_ai_training_v2` (the older
  `/content/szm_ai_training` workspace was left untouched).
- **Base model:** `unsloth/Qwen3-4B-Instruct-2507` (Qwen3-4B-Instruct-2507,
  Apache 2.0), loaded 4-bit with Unsloth.
- **Curated seed:** `training/selflearn_seed_inbox/engineering_qa_seed.jsonl`,
  92 rows (34 knowledge + 42 numeric + 8 inspection + 8 reasoning/traceability),
  SHA-256 `b307f5fec2e0431648ea26f4661be10b1c855701568d8b28042e82842cf0439b`.
- **Ingestion:** 7 inbox files, 98 records appended, 0 rejected/duplicates;
  corpus SHA-256 `7f9f2e59abf89d3c58f7a6de981849392ac14302b6d3f27616c36ce196a7edd6`.
- **Replay:** `data/replay_7f9f2e59abf8`, 96 train / 2 eval records; eval
  sources are whole files (`drag_calc.txt`, `lift_calc.txt`).
- **Training:** `continual_train.py`, 2 epochs, lr `5e-5`, grad_accum 4,
  batch_size 1, max_seq_len 768, LoRA r 16, seed 3407, 48 optimizer steps.
  `trainable_params` 33,030,144 / `total_params` 2,539,650,560.
  `train_loss` `1.483907924965024`, `training_seconds` 164.77,
  adapter dir size 143,634,555 bytes.
- **Candidate adapter:** `v0001_7f9f2e59`, created 2026-12-17T19:07:41Z.
- **Acceptance benchmark:** `training/acceptance_benchmark_v1.json`,
  benchmark id `engineering-acceptance-v1-reconstructed`, SHA-256
  `240ab8167422983d704312c27e546dd08a10df379e9c256b84fc431ccc70bbaa`.
  Greedy decoding (`do_sample=false`, `max_new_tokens=128`, `max_seq_len=768`).
- **Baseline strict score:** 7/10; fails `energy`, `interval`, `reject`.
- **Candidate strict score:** 9/10; fixes `energy` and `reject`, still fails
  `interval`; guards `reject`, `insufficient`, and `traceability` pass.
- **Promotion gate:** promoted at 2026-12-17T19:09:42Z with gain +2 and no
  guard regressions; registry status is `promoted`.
- **Inference smoke:** default `infer.py` auto-selected the promoted adapter and
  answered:
  ```
  FINAL: 75 Wh
  Energy = power x time = 180 W x 25 min = 180 W x 25/60 h = 75 Wh.
  ```

## Remaining known failure

- `interval`: the candidate emits `FINAL: PASS` even though its own explanation
  says the uncertainty interval overlaps the allowable range but is not fully
  contained by it. The correct disposition is `REVIEW`; the strict scorer is
  intentionally not weakened.

## Weight backup limitation

The adapter weights (~143.6 MB) exist only in ephemeral
`/content/szm_ai_training_v2/checkpoints/adapters/v0001_7f9f2e59` on the Colab
runtime. `/content/drive` was not mounted and no Google Drive, Hugging Face, or
GitHub credential environment variables were present in the runtime, so no
durable weight backup was made. This repository contains reports, logs,
registry/gate metadata, and adapter configuration only; do not treat the
weights as durably persisted.

## Contents and SHA-256

| File | SHA-256 |
|------|---------|
| `checkpoints/registry.json` | `60a470855a2ec6c68a2210125cb7f6d60cb22569a831425c9fbd2bf873fb8e4c` |
| `checkpoints/adapters/v0001_7f9f2e59/adapter_config.json` | `4a1b989418129484a73e355bff6eb13a6d8aeb69252d5a038a4eb492c8c364f1` |
| `checkpoints/adapters/v0001_7f9f2e59/training_summary.json` | `40b45a91055716aec086fbef825c67ff10e4803e4a880b78c4ba066d16f916ce` |
| `checkpoints/adapters/v0001_7f9f2e59/gate_result_20261217T190942Z.json` | `a22c46adc4ff35cf5e23585a43836418767bb837da0d64033ac09ad6f91553a8` |
| `eval/base.json` | `5a0cedc8d60cc99c873bda09ce81d97d6eb27fb462918c4ad825b42de9801108` |
| `eval/v0001.json` | `43f7f14ffcc8d1480afacee9a9901052ecb9c9172dedd1d93ae9de8ca74a56e8` |
| `eval/base.log` | `a5e96762ebe9a2cc1ac8e0cb1e79e783f2e2f7ee3fb6c65c21721a518a3f279b` |
| `eval/v0001.log` | `98460116cdf58ba9fc018413799ac003fb91077e1a54e4d16c950265fe4e2d18` |
| `train_v1.log` | `5c53a208dc7661c798bb3a3c699c4c4ae13b99291d92e793513b8d84771afa59` |
| `infer_smoke.log` | `f93b4ca4b1be7779babc44f9e864c2131123e8ddf523f613c596a8d286b373ae` |
