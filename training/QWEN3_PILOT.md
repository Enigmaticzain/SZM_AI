# SZM AI — Qwen3 engineering pilot

## Candidate and scope

[Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507), [Apache 2.0](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/blob/main/LICENSE), is the first candidate, not a production release. [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) is the lighter fallback; it was not evaluated in this pilot. The earlier [Qwen2.5-3B-Instruct license](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct/blob/main/LICENSE) is a research license, not Apache 2.0. This supersedes the commercial recommendation in the old T4 reports. The previous adapter was not available on this runtime and was not reused.

## Executed experiment

Remote Tesla T4; PyTorch 2.14.1+cu130, Unsloth 2026.12.10, Transformers 5.18.0. Fresh 4-bit base with FP16 compute; context capped at 256 tokens; seed 3407; LoRA rank 8, alpha 16, targets q_proj/v_proj/o_proj; AdamW at 1e-4 with cosine schedule and gradient clipping at 1.0. Batch size 1; eight steps over eight original engineering examples; prompt masked for loss. Peak allocated memory: 3.81 GiB. Model loading, training, and evaluation took about 119 seconds. The executed cell is in the Colab scratchpad, not yet mirrored as a standalone script. Model revision was not pinned in this run.

Four separate reference answers, evaluated with the same chat template and a 48-new-token generation budget. Mean per-example reference-answer loss: **6.3207 → 5.2503**. This is not accuracy. Three numeric outputs stopped before giving a final number on both models. The remaining missing-input example correctly requested angular speed both times. No demonstrated gain in completed-answer correctness; no generalization claim. The earlier 3B comparison was not a reliable adapter-disabled baseline and should not be used as evidence of improvement.

## Checkpoints

`/content/szm_ai_training/qwen3-4b-pilot-v1/` contains `checkpoint-4`, `checkpoint-8`, and `results.json`. Each checkpoint includes adapter, tokenizer, optimizer, scheduler, and RNG state. Checkpoint 8 loaded into a newly constructed model and reproduced one tuned response exactly. Full optimizer continuation was not tested. The restricted Drive project workspace was unavailable; `/content` is temporary, not reset-safe. Do not put model weights, private datasets, or secrets in GitHub.

## Gate before scaling

Start with authorized civilian engineering references and review each answer for units, assumptions, uncertainty, and source accuracy. Split by source or problem family, not by row. Benchmark the unadapted model and its adapter with identical prompts and enough output budget for a final answer. Score numerical correctness, units, detection of insufficient evidence, and inspection findings, not just loss. Keep data preparation, scoring, and deterministic calculator checks CPU-friendly. Use versioned adapters and verified durable checkpoint storage before longer GPU jobs. For safety-critical design or inspection, the model is an assistant; validated simulation, metrology, test evidence, and qualified human sign-off remain required.
