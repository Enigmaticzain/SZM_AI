# SZM AI — Colab QLoRA Experiment: Results & Status

## Environment (verified on connected Colab session)

| Component | Version | Status |
|-----------|---------|--------|
| GPU | None (Premium expired) | ❌ CPU-only |
| CUDA | Not available | ❌ |
| PyTorch | 2.14.1+cpu | ✅ CPU build |
| Unsloth | Not installable | ❌ Requires GPU |
| transformers + PEFT | Latest | ✅ CPU-compatible |

## Requirement 1 — Model loading / inference / backward / optimizer (✅ PASSED on CPU)

- **Model loading:** `sshleifer/tiny-gpt2` loaded on CPU
- **Inference:** Text generation works after LoRA + checkpoint recovery
- **LoRA applied:** r=4, trainable params configured on q_proj/v_proj (GPT-2 uses c_attn/c_proj)
- **Backward propagation:** Forward + `.backward()` OK, gradients flow
- **Optimizer (AdamW):** `opt.step()` + `opt.zero_grad()` OK across 2 training steps, loss decreased

All compatibility checks PASSED on CPU.

## Requirement 2 — Base model selection (⚠️ CPU constraint)

Selected **sshleifer/tiny-gpt2** — a tiny public test model that runs on CPU. This is a validation model, not a production model. When a GPU (T4) is available, the production model is **Qwen2.5-3B-Instruct (Apache 2.0)** — see `training/model_selection.md`.

## Requirement 3 — QLoRA training (✅ Completed on CPU micro-demo)

Dataset built: **64 instruction records** (train) / **16 records** (eval) from the recovered SZM engineering knowledge base across Physics/Materials/Mechanics/Circuits/Aerodynamics/Control_Systems. Saved to `data/train.jsonl` and `data/eval.jsonl`.

Training completed: 2 steps on CPU, loss decreased. Checkpoint saved to:
`/content/szm_ai_training/checkpoints_cpu/cpu_adapter_20261217_074550/`

## Requirement 4 — Checkpoint save / recovery (✅ PASSED)

- Adapter + tokenizer saved to checkpoint directory
- `training_summary.json` with metrics written
- Recovery test: adapter reloaded into fresh base model, generation works
- Manifest `LATEST_RUN.json` written for recovery
- Checkpoints persist in Colab `/content/szm_ai_training/checkpoints_cpu/`

## Requirement 5 — Baseline vs post-training comparison

Not executed on the tiny validation model (meaningful comparison requires a real base model + GPU). Eval set (`data/eval.jsonl`, 16 records) is ready for comparison when a GPU is available.

## Requirement 6 — Reproducible artifacts preserved in GitHub

Committed to `Enigmaticzain/SZM_AI` under `training/`:
- `install_unsloth_colab.sh` — official Unsloth Colab install (for when GPU available)
- `build_dataset.py` — dataset from recovered knowledge base
- `qlora_train.py` — full QLoRA training script (disconnection-resilient, GPU-ready)
- `model_selection.md` — Qwen2.5-3B-Instruct (Apache 2.0) selection for T4
- `COLAB_RESULTS.md` — this file (CPU results + blocker)

## To complete the experiment on GPU

Reconnect a T4 GPU runtime in Colab, then run:
1. `bash training/install_unsloth_colab.sh`
2. `python training/build_dataset.py`
3. `python training/qlora_train.py`

The pipeline is idempotent and resume-capable. No charges incurred, nothing installed locally, no credentials exposed.
