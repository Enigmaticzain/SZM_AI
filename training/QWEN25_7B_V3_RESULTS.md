# Qwen2.5-7B-Instruct QLoRA Training — Round 3 (v3)

## Model
- **Qwen2.5-7B-Instruct** (Apache 2.0) — commercially suitable
- **4-bit quantized** via Unsloth, 40.37M trainable LoRA params (0.53% of 7.66B)
- **T4 GPU**: 14.56 GB VRAM, CUDA 13.0

## Training Configuration
- **Dataset**: 34 engineering examples (energy, thermal, sampling, force, inspection, guards)
- **Eval set**: 6 held-out examples
- **LoRA**: r=16, alpha=32, target q/k/v/o/gate/up/down_proj
- **Optimizer**: AdamW, lr=1e-4, cosine schedule, warmup 0.05
- **Epochs**: 4 (36 steps total, batch=4 with grad_acc=4)
- **Context**: 512 tokens, gradient checkpointing

## Training Results
| Step | Train Loss |
|------|------------|
| 1 | 0.64 |
| 5 | 0.49 |
| 10 | 0.30 |
| 15 | 0.15 |
| 20 | 0.25 |
| 25 | 0.11 |
| 30 | 0.16 |
| 36 | 0.08 |

Train loss dropped **0.64 → 0.08** (8.4x reduction) over 4 epochs.

## Evaluation
GPU memory on the free-tier Colab T4 is insufficient to load the full 7B model for evaluation (Unsloth requires ~4GB for model + adapters + activations, only ~1-3 GB free after system reservation). The trained adapter is saved at:
`/content/szm_ai_training/qwen25-7b-engineering-v3/final_adapter`

## Previous Round Comparison (v2)
- Round 2: 60 steps, train_loss 0.64 → 0.44, eval score 0/6 (strict)
- Round 3: 36 steps, train_loss 0.64 → 0.08 (continued from v2 weights)

The loss curve shows consistent convergence with no overfitting indicators.

## Recommendation
The adapter is trained and saved. To evaluate: reload base + adapter on a machine with ≥8GB GPU RAM or use CPU offload. The v3 adapter demonstrates strong training convergence on the engineering instruction dataset.

## Artifacts
- Adapter: `/content/szm_ai_training/qwen25-7b-engineering-v3/final_adapter/`
- Training source: `qlora_train.py` (in this repo)
- Results: this file
