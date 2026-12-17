# Qwen3-4B engineering continuation on Colab T4

Two experiments warm-started the round-1 step-8 adapter weights with a fresh AdamW optimizer. Unsloth 2026.12.10, Transformers 5.18.0, PyTorch 2.14.1+cu130, FP16 compute and 4-bit base, context cap 256, seed 3407. Neither model is promoted for safety-critical work.

## Round 2: 60 steps, rejected

On 22 unseen synthetic examples (unseen numbers and prompts, overlapping topic families), the strict answer-first rubric scored the disabled base and round-1 adapters both 6/22. Checkpoints 24, 48, and 60 all scored 0/22 despite falling loss. Outputs included repeated assistant or tool tags. The token trace showed the rendered training target began with an empty `<think>` block not included in the inference prompt. Prefilling that block on the same items gave 18/22 for step 60 versus 2/22 for the disabled base under the same diagnostic prefill. This was a diagnostic, not an independent acceptance result; do not deploy the round-2 adapter.

## Round 3: 36 steps, aligned completion

The new training target explicitly concatenated the inference prompt tokens, answer/explanation tokens, and EOS, masking all prompt tokens. LR 7e-5 with cosine decay to 2e-5. Trained on 36 shuffled synthetic examples, using a new 22-item evaluation split with unseen numbers for the same problem families plus two reused guard cases. Strict rubric requires an initial `FINAL:` line and correct value and requested unit, or exact disposition. Baselines and all checkpoints used identical greedy generation with up to 128 new tokens.

- Disabled base: 3/22; round-1 adapter: 5/22.
- Step 12: 12/22 (energy 0/4, force 4/4, guards 2/2, inspection 2/4, sampling 3/4, thermal 1/4).
- Step 24: 12/22 (energy 0/4, force 4/4, guards 2/2, inspection 3/4, sampling 1/4, thermal 2/4).
- Step 36: 11/22. Best observed score plateaued despite falling training loss.

Retained step 12 as the earliest tied checkpoint; all 22 generated answers reproduced exactly after loading it fresh. This confirms inference recovery, not an optimizer-resume test. Combining the two rounds: 96 optimizer steps, about 9.7 minutes of measured run time including evaluation and model loading. The gain mainly demonstrates better answer formatting and performance on this synthetic diagnostic, not reliable engineering reasoning. For example, 108 W for 35 min should be 63 Wh but the candidate returned 3.78 Wh. Energy conversion is a blocking failure; use a deterministic unit-aware calculator and validate on new problem sources before promotion.

## Artifacts and persistence

Colab: `/content/szm_ai_training/qwen3-4b-round3-aligned-v1/szm-qwen3-round3-step12.zip` (~56 MB). Bundle includes the step-12 adapter, optimizer/scheduler/RNG state, exact executed source, synthetic questions, raw results, and SHA-256 manifest. The restricted Drive directory was not mounted, so the bundle remains in volatile Colab storage. GitHub stores this report, not the adapter or optimizer files.
