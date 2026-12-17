# Qwen2.5-7B-Instruct QLoRA Round 3 (v3) — corrected status

> **Correction (2026-12-17):** An earlier version of this report described the falling training loss as "strong training convergence" and recommended the adapter. Training loss is **not** an engineering-capability or acceptance metric. Evaluation of v3 was never completed, and none of the v1–v3 adapters were persisted outside volatile Colab `/content`. They were lost when the Colab runtime reset. No accuracy improvement is claimed for v3.

## Model and configuration (as executed remotely)

- **Base:** Qwen2.5-7B-Instruct (Apache 2.0), 4-bit quantized via Unsloth
- **LoRA:** r=16, alpha=32, target q/k/v/o/gate/up/down_proj; 40.37M trainable params (0.53% of 7.66B)
- **Dataset:** 34 engineering examples, 6 held-out eval examples
- **Optimizer:** AdamW, lr=1e-4, cosine schedule, warmup 0.05
- **Steps/epochs:** 4 epochs, 36 optimizer steps, batch 4 (batch=1, grad_acc=4)
- **Context:** 512 tokens, gradient checkpointing, FP16 compute on Tesla T4 (14.56 GiB)
- **Warm start:** continued from the v2 adapter weights

## Reported training loss

| Step | Train loss |
|------|------------|
| 1 | 0.64 |
| 5 | 0.49 |
| 10 | 0.30 |
| 15 | 0.15 |
| 20 | 0.25 |
| 25 | 0.11 |
| 30 | 0.16 |
| 36 | 0.08 |

Train loss fell from 0.64 to 0.08 over 36 steps. This is a loss curve only; it does not show correctness, unit handling, or inspection decision quality.

## Evaluation

Evaluation of the v3 adapter was **not completed**. Earlier attempts on the same T4 were constrained by memory (`offload_layers` / device-map errors after repeated runs). The only strict evaluation evidence for Qwen2.5-7B is from v2: baseline **1/6** and tuned **1/6**, i.e. no observed gain. The v3 adapter therefore has no acceptance evidence and must not be promoted or described as improved.

## Artifacts — lost in runtime reset

The v1, v2, and v3 adapters, tokenizer saves, and the downloaded `/content/models/qwen2.5-7b-instruct` weights were stored only in ephemeral Colab storage. A runtime check on 2026-12-17 found `/content` contained only `.config` and `sample_data`. They were never pushed to GitHub or durable Drive storage, so they are unrecoverable from this repo. The training configuration and loss log above remain as a historical record; reproducing weights requires re-running the training script.

## Recommendation

Do not promote the v3 adapter. To continue Qwen2.5-7B work, retrain using the reproducible script, back up the adapter bundle durably before relying on it, and evaluate with `training/evaluate_adapter.py` + `training/promote_adapter.py` (or the older strict benchmark scorer) using held-out engineering cases.
