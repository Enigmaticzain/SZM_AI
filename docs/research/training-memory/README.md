# How SZM AI can train better models on a single T4

**Research report · 30 December 2026** · [Code examined at c20b311](https://github.com/Enigmaticzain/SZM_AI/tree/c20b31108c1f391883ab7baaf2bfb444311dbb68) · [Reproduce the analysis](#reproduce-the-analysis) · [Aggregate results](results.json)

**Start with a small model that helps people ask engineering questions in their own words.** Keep the existing calculators in charge of numbers and units, and the inspection rules in charge of dispositions. Test the four-billion-parameter (4B) model first, then give the 9B model exactly the same questions. Move to a larger model only if it solves more of the remaining problems safely within the available time.

Yes, training can use GPU memory, ordinary RAM and a fast local SSD together. Repeated transfers can leave the GPU waiting for data. **The archived 9B run already fit on one T4.** For this project, the strongest immediate opportunities are to remove wasted input, make comparisons trustworthy and ensure work survives a runtime reset.

| Decision | Evidence for SZM AI | Next action |
|---|---|---|
| Make the next score meaningful | 189 of 6,029 training rows in the reconstructed replay repeat evaluation questions. | Quarantine those rows in a new training view. Reserve fresh questions by source and wording before training. |
| Reduce work per example | A CPU experiment removed **153,738 tokens per pass** while preserving every supervised answer token. | Keep source labels in metadata. Measure training speed and quality with and without the labels. |
| Make progress survive a reset | The 9B launcher stages about 18 GiB. Its current save schedule could produce about 261 GiB of checkpoint payload over a run. | Measure time to the first **restorable** update. Try the smaller pre-quantized 4B base first. |
| Use RAM selectively | The archived 9B run reported a 12,359 MiB GPU peak. Its log shows selective recomputation was already active. | Profile each phase. Try more recomputation or move selected activations to RAM only if they cause the peak. |
| Test a larger model | Two different adapters scored 9/10 on the same small test and missed different cases. | Require a gain on new language and tool-selection cases before paying the time cost of moving weights to and from storage. |

This study used a CPU and public model metadata. It left Colab sessions, Drive, training jobs, model weights and promotion state untouched. GPU figures come from archived runs. Capacity calculations and proposed thresholds are identified separately.

[Language task](#what-a-better-model-could-actually-do) · [CPU findings](#what-the-cpu-audit-found) · [Memory and model sizes](#where-gpu-memory-ram-and-storage-help) · [SSD offload](#could-most-of-the-model-live-on-an-ssd) · [Recovery](#spend-storage-bandwidth-on-progress-first) · [JEPA and JAX](#what-japa-might-mean) · [Experiment plan](#experiment-plan-and-decision-rules)

## What a better model could actually do

Consider the question *“The monitor pulls a constant 84 W for 35 min. How many Wh go on the meter?”* The current core returns no final value. With *“A monitor draws 84 W for 35 min. What is the energy in Wh?”* it returns **49 Wh**. The computation already exists. Recognizing the request is the missing step.

In [eight deliberately difficult pairs](audit.py), the core gave **0/8** strict answers to informal wording and **8/8** to manual rewrites with the same physical meaning. Six informal requests reached the unanswered path and two stopped at evidence retrieval. These were written after inspecting the parser. They show a failure mode, give no estimate of its frequency and measure no model's ability to fix it.

**Proposed experiment.** Compare a few deterministic synonyms, the original 4B model and a tuned adapter on unseen paraphrases. Ask the model for a proposed calculator ID, quoted input spans, requested unit and any missing input. For the monitor it should identify `energy`, `84 W`, `35 min` and `Wh`. Validate the original spans, roles, dimensions and assumptions in code. If the interpretation is ambiguous, ask a clarifying question. Let the calculator produce the number. Never let a rewrite invent data, drop negation, supply inspection evidence or authorize a Forge change.

The current trainer appends a request for a single final answer. For the extraction experiment, use a separate template and separate, reviewed targets describing inputs and tools. Keep training and inference prefixes identical. Score the proposed fields before calling any calculator. A model that copies the number correctly but selects the wrong unit must fail that test.

The [assembly](../../../szm_ai/assembly.py) runs inspection → engineering → knowledge → optional [model](../../../szm_ai/parts/reasoning.py). Keep that order. Run the proposed extractor offline in parallel with the current result for comparison only. An ordinary fallback would see the six unanswered cases and miss the two knowledge matches. Any future way to suggest a clarification alongside evidence needs separate review. Preserve the evidence and keep model suggestions labelled `model-unverified`.

### What previous training demonstrated

I rescored the saved answers with the [strict scorer](../../../training/score_acceptance.py). All four reports used acceptance v1, greedy decoding and a 128-token generation allowance. The table shows archived generation-loop time for all ten cases, excluding loading.

| Tesla T4 experiment | Base → adapter | Remaining adapter error | Base → adapter time |
|---|---:|---|---:|
| [Self-learn v2, Qwen3-4B-Instruct-2507](../../../training/results/selflearn_v2_20261218/) | 7 → 9/10 | 7.5 Wh where 75 Wh was required | 25.1 → 17.3 s |
| [Self-learn v3, Qwen3.5-9B Kimi-distilled](../../../training/results/selflearn_v3_qwen35_20261218/) | 7 → 9/10 | `PASS` where interval overlap required `REVIEW` | 58.7 → 42.1 s |

The 4B run used 151 training rows and a 768-token cap. The 9B run used 241 rows and a 384-token cap. Different data, architectures, output lengths and kernels prevent attributing the time or scores to parameter count alone. The [4B routing trial](../../../training/results/model_part_eval_20261218/) got 14/14 part labels, a useful lead with no proof of correct parameter extraction. The [earlier continuation](../../../training/QWEN3_CONTINUATION.md) even reached 0/22 with falling loss when the training and inference prefixes differed. Compare generated answers and routing before trusting loss.

## What the CPU audit found

### The current tests can detect regressions but have little room to show gains

I rebuilt the [v6 launcher's](../../../training/colab_v6_long_run.py) six inboxes in an empty temporary workspace using [ingestion](../../../training/ingest.py) and [replay](../../../training/prepare_replay.py). Of 6,031 records, 6,029 enter training. The requested 10% split operates on **18 source files**. It selects two one-row notes, `drag_calc.txt` and `lift_calc.txt`. The trainer reads the two rows and records the count but does not pass an evaluation dataset to `Trainer`. All 5,694 v6 drills enter training, **94.4%** of the training rows. Their [generator](../../../training/build_selflearn_seed_v6.py) asks the deterministic core for answers. Repeating its familiar questions mainly teaches the model to imitate it.

I compared each training `instruction` to each evaluation `prompt`, before any chat formatting. I also ran the assembly with a counting backend that always declines and scored it using the repository runners.

| Suite | Passed | Model calls | Cases whose question appears in training | Distinct matching questions |
|---|---:|---:|---:|---:|
| Acceptance v1 | 10/10 | 0 | 0 | 0 |
| Acceptance v2 | 17/17 | 0 | 0 | 0 |
| Acceptance v3 | 22/22 | 0 | 9 | 9 |
| Expanded | 564/564 | 9 | 126 | 101 |
| Critical release | 31/31 | 0 | 1 | 1 |
| Blind | 565/565 | 9 | 134 | 107 |

- All 18 calls concerned cases expecting **no final answer**. The critical suite recorded **zero false RELEASE**. A fallback that always supplies a final could lose points here. These suites cannot demonstrate a gain from a new fallback over the present perfect scores.
- Across the union there are **179 distinct exact matches in 189 training rows**. The [learning pipeline's](../../../training/learning_pipeline.py) normalized hashes give the same row count. Of those rows 162 come from v6 and 27 from earlier seeds. Expanded and blind also share 159 distinct question strings with each other. Counts across suites overlap.
- This is a risk in a **fresh reconstruction at the cited commit**. It does not establish which rows a remote job saw or invalidate the deterministic calculations. A model trained on this replay cannot use overlapping items as independent evidence of generalization. Exact matching also misses paraphrases and number substitutions.

**Repair before another training comparison.** Preserve the original suites, prior corpus and adapters. Make a new versioned training view, exclude all held-out hashes and reserve whole template families, source documents and authors for independent testing. The exact exclusion leaves 5,840 rows before further review. If an adapter's history is uncertain, use a clean base for the comparison. Filtering the next batch cannot remove earlier exposure.

The v6 builder excludes v1–v3 when creating new drills. Older inboxes still enter replay, and the launcher goes straight to ingestion. Require provenance, licence, validation, approval and promotion through the [controlled pipeline](../../LEARNING_ARCHITECTURE.md). Its export gives `prompt/response`. The trainer expects `instruction/input/output`. Add a reviewed conversion that preserves record IDs, source and revision separately, then rerun the overlap check on the **actual frozen split**. Reject missing suite files or any matches. Keep these research probes out of training too.

### A smaller prompt with the same answers

[Ingestion](../../../training/ingest.py) adds a source filename to the existing synthetic drill label. [Training](../../../training/continual_train.py) shows both to the model. [Evaluation](../../../training/evaluate_adapter.py) shows neither. I removed only that exact, repeated v6 label and filename from the rendered user message in memory. All source metadata, instructions, answers and other inputs stayed intact. I used the pinned 9B text tokenizer and the trainer's completion masking and EOS logic.

| One pass over the reconstructed training rows | Current | Without v6 label |
|---|---:|---:|
| Prompt + answer tokens, 6,029 rows | 967,937 | 814,199 |
| Supervised tokens, including EOS | 272,697 | 272,697 |
| Median / 95th percentile / longest row | 154 / 205 / 238 | 128 / 179 / 238 |
| Rows exceeding 192 / 224 / 256 / 384 tokens | 933 / 7 / 0 / 0 | 138 / 3 / 0 / 0 |
| Total tokens after excluding 189 overlapping rows | 940,795 | 791,431 |

**15.9% fewer total tokens** in either comparison. Every unmasked target sequence matched element for element. Masked prompt tokens still require computation. The longest row stayed the same, so the peak memory benefit could be zero. Only a GPU comparison can establish the effect on throughput and learning.

Keep the 384 cap for the control. A 256 cap also covers this snapshot, but the collator already pads to the longest item in a batch of one. Lowering a ceiling alone saves no padding here. [Token preparation](../../../training/selflearn_common.py) can truncate the completion while keeping the row. Measure clipping before masking, including EOS, every time the tokenizer or dataset changes. Keep genuine task context and never strip source attribution from evidence presented to a user.

## Where GPU memory, RAM and storage help

SZM AI already uses a method called **QLoRA**. It compresses much of the existing model to four bits per weight and keeps it fixed. Training changes small sets of extra weights called adapters. The GPU still needs room for intermediate values (activations), the signals that tell the adapter how to change (gradients) and the optimizer's running statistics. Moving one of these to RAM only helps if it occupies enough space when memory use peaks.

```text
During a step, if offload is enabled
Local NVMe SSD  ⇄  System RAM  ⇄  GPU memory (VRAM)
stored layers     next layers     active calculations
                  saved values

Between sessions
Durable storage ⇄  Local files on the training machine
base cache         verified base and restart checkpoint
saved progress
```

**Local NVMe** is fast solid-state storage. **Drive** is useful for durable copies. Each step that depends on a remote file transfer can stall or fail when connectivity or quotas change.

Three operations sound similar but solve different problems.

1. **Loading and caching** move a base model into the runtime once. A smaller pre-quantized file shortens the cold start.
2. **Training offload** moves parameters, optimizer state or intermediate values as the model learns. It must support the backward pass. It trades bandwidth and time for capacity.
3. **Saving a restart checkpoint** preserves progress across machine loss. Separately, *activation checkpointing* saves GPU memory by recomputing some intermediates. It cannot restore a lost session.

### Model choices and a realistic memory budget

Candidate revisions checked on Hugging Face. Links to the file trees pin the exact snapshots used for sizing. The archived experiments did not capture immutable base revisions, so these are proposed comparison pins. The cards declare Apache-2.0. Verify upstream terms, the distilled model's data rights and intended use before adoption.

| Candidate and role | Weight files to stage | Idealized 4-bit payload | Why it belongs in the comparison |
|---|---:|---:|---|
| [Unsloth Qwen3-4B-Instruct-2507, pre-quantized](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-unsloth-bnb-4bit/tree/7744afa8566e264af1a92a806d8d9aae00cc7c78) | 3.30 GiB | 1.87 GiB | The [v2 adapter config](../../../training/results/selflearn_v2_20261218/checkpoints/adapters/v0002_e72ae457/adapter_config.json) names this variant. First language baseline. |
| [Khazarai Qwen3.5-9B-Kimi-k3-Distilled](https://huggingface.co/khazarai/Qwen3.5-9B-Kimi-k3-Distilled/tree/3a8cc8a0406d74c8dbf6daadd5f96bb21168e5c7) | 17.98 GiB | 4.50 GiB | The v6 launcher quantizes at load. Its [model card](https://huggingface.co/khazarai/Qwen3.5-9B-Kimi-k3-Distilled/blob/3a8cc8a0406d74c8dbf6daadd5f96bb21168e5c7/README.md) emphasizes coding and tools. Check engineering transfer explicitly. |
| [Qwen3-14B](https://huggingface.co/Qwen/Qwen3-14B/tree/40c069824f4251a91eefaf281ebe4c544efd3e18) | 27.51 GiB | 6.88 GiB | Conditional larger challenger on a stable machine. No measured SZM AI fit or quality result. |

File sizes sum `.safetensors` bytes, excluding tokenizer and dependencies. The ideal column is `parameters × 0.5 / 2³⁰` using [4B](https://huggingface.co/api/models/unsloth/Qwen3-4B-Instruct-2507-unsloth-bnb-4bit/revision/7744afa8566e264af1a92a806d8d9aae00cc7c78), [9B](https://huggingface.co/api/models/khazarai/Qwen3.5-9B-Kimi-k3-Distilled/revision/3a8cc8a0406d74c8dbf6daadd5f96bb21168e5c7) and [14B](https://huggingface.co/api/models/Qwen/Qwen3-14B/revision/40c069824f4251a91eefaf281ebe4c544efd3e18) metadata. Real runs also need quantization scales, higher-precision layers, adapters, gradients, optimizer state, activations, temporary buffers and CUDA overhead.

For example, the [14B configuration](https://huggingface.co/Qwen/Qwen3-14B/blob/40c069824f4251a91eefaf281ebe4c544efd3e18/config.json) has separate input and output matrices. Keeping just those `2 × 151,936 × 5,120` entries at 16 bits instead of four raises the simplified estimate from **6.88 to 9.05 GiB** before other overhead. Loading is only the first test. Require forward, backward, optimizer update, save, fresh resume and generation on the target hardware. Use a fresh compatible adapter for each base.

### Profile before selecting a technique

The [9B run](../../../training/results/selflearn_v3_qwen35_20261218/README.md) reported about 8.57 GiB loaded and 12,359 MiB (~12.07 GiB) observed by `nvidia-smi` at peak. The [training log](../../../training/results/selflearn_v3_qwen35_20261218/train.log) names a T4, Unsloth 2026.12.10, Torch 2.14.1 and Transformers 5.18.0. It also records a float32 fallback despite a float16 request, nine `grad_norm: nan` entries, and retention of 13 of 32 layers' activations on one batch. Record actual dtypes, skipped updates and finite gradients before scaling. A finite loss alone cannot clear those warnings.

The [trainer](../../../training/continual_train.py) already uses a frozen 4-bit base, trainable low-rank adapters, prompt masking, `use_cache=False`, gradient accumulation and Torch AdamW. Its plain PEFT fallback explicitly requests NF4 with double quantization. Verify the resolved Unsloth configuration separately. A warm start loads an existing adapter's structure. Passing a new rank to the launcher will not resize it.

| If the peak or delay occurs during… | Try first | Why and limits |
|---|---|---|
| Cold start | Stage a pinned 4-bit base locally, then reuse it. Keep [QLoRA](https://arxiv.org/abs/2305.14314). | Only train adapter weights. A pre-quantized 4B download is about 82% smaller than the current 9B weight files. Both model size and file format change. Validate the exact quantization and tokenizer. |
| Forward or backward | First ask Unsloth to recompute more. Then compare selected activation offload to host RAM. | The archived log advertises `UNSLOTH_GC_KEEP_LAYERS=0`. Verify the installed version honors it. [PyTorch 2.14 selective checkpointing](https://docs.pytorch.org/docs/2.14/checkpoint.html) supports `PREFER_CPU_OFFLOAD` and recomputation. [Unsloth's long-context option](https://unsloth.ai/blog/long-context) also moves activations. Test one mechanism at a time. Its long-context benchmarks do not predict gains on 154-token rows. |
| Adapter gradients or optimizer step | Compare a fresh rank 8 adapter to rank 16, then [8-bit Adam](https://huggingface.co/docs/bitsandbytes/en/optimizers) or [paged state](https://huggingface.co/docs/bitsandbytes/en/explanations/optimizers) if justified. | The 9B adapter has 43,278,336 trainable parameters. Two FP32 moments use ~330 MiB. Two 8-bit moments ideally use ~83 MiB. Savings are at most ~248 MiB on these moments before metadata and small tensors. Paging shifts optimizer pages to RAM and can stall. |
| Long examples or vocabulary loss | Check for an existing fused loss. Consider [Cut Cross-Entropy](https://arxiv.org/abs/2411.09009) or [LoRA-FA](https://huggingface.co/docs/peft/v0.22.0/package_reference/lora) only when the corresponding allocation is large. | A dense 238 × 248,320 logit tensor is ~113 MiB at 16 bits. Fused loss can avoid materializing it. LoRA-FA freezes adapter matrix A to save activations. Check kernel support on T4 and compare gradients. Neither is a default change. |
| Weights alone do not fit | Consider [DeepSpeed ZeRO-3 / ZeRO-Infinity](https://www.deepspeed.ai/tutorials/zero/) on a stable machine with spare RAM and a measured local SSD. | Stage 3 can move parameters as well as optimizer state. [PEFT documents](https://huggingface.co/docs/peft/en/accelerate/deepspeed) that CPU offload with ZeRO-3 and QLoRA can **increase** GPU memory. Its multi-GPU QLoRA example disables offload. Verify this exact stack in isolation. |
| Several GPUs are available | Test [FSDP-QLoRA](https://huggingface.co/docs/bitsandbytes/en/fsdp_qlora) with compatible storage and compute dtypes. | Shard across devices and account for communication and distributed checkpoint recovery. One T4 has no second GPU to share the weights. |

[Accelerate's Big Model Inference](https://huggingface.co/docs/accelerate/en/usage_guides/big_modeling) can dispatch layers to GPU, RAM and disk for generation. [Transformers](https://huggingface.co/docs/transformers/en/quantization/bitsandbytes) reserves `device_map="auto"` for inference. Use it for a separate large-model evaluation if useful. It does not supply a training strategy.

## Could most of the model live on an SSD?

**Technically yes, if the active layer, its working buffers and the rest of the step fit on the GPU.** [ZeRO-Infinity](https://arxiv.org/abs/2104.07857) can fetch weights from NVMe through host memory, prefetch the next layers and release them after use. Training needs repeated access during forward and backward. Recomputing activations can add fetches. A single GPU gets no additional capacity from sharding alone.

For a future controlled test, use a separate training entry point with [DeepSpeed's stage 3 settings](https://deepspeed.readthedocs.io/en/stable/zero3.html). Initialize under ZeRO-3 before materializing the whole model. Test `offload_param.device=cpu` first. If host capacity also binds, test `offload_param.device=nvme` with `nvme_path` on verified local storage and `max_in_cpu` sized in parameter elements. Size buffers and prefetch to the observed host and GPU budgets. Test optimizer placement independently. Do not combine with the existing forced single-device PEFT mapping. Check actual 4-bit residency, adapter gradients and a save/reload round trip before comparing speed.

**Illustrative bandwidth test.** Suppose 1 GiB must be reread twice per microbatch and each optimizer update uses four microbatches. That is 8 GiB per update. At a sustained 3 GiB/s SSD read rate, the SSD needs at least 2.67 s of service. A 10 GiB/s host-to-GPU path needs 0.8 s. Overlap can hide part of this time, so do not simply add those numbers to measured step time. With 4 GiB reread each time, SSD service alone becomes 10.67 s. For scale, the archived 9B run took 441.75 s for 122 updates, about 3.62 s per update including startup inside training. These bandwidths and reads are assumptions. Measure bytes after caching and transfer overlap on the real host.

### Spend storage bandwidth on progress first

The [project's runtime notes](../../../tools/README.md) report some sessions lasting only 1–4 minutes. [Colab](https://research.google.com/colaboratory/faq.html) describes variable availability, VM expiry and Drive quotas. There is no guaranteed local NVMe device. Keep Drive for verified snapshots and recovery. At an illustrative 100 MiB/s, copying the launcher manifest's 19,326,413,755 bytes takes **184 s** before model initialization. The 4B weights alone would take **34 s**. A cached remote copy still has to reach a new VM.

The launcher specifies 2,700 steps, a microbatch of one, accumulation of four, rank 16, length 384, save every five steps, eight local saves retained and 20-second progress sync. A positive [Trainer `max_steps`](https://huggingface.co/docs/transformers/en/main_classes/trainer) overrides the two-epoch setting. With this split it requests about 1.79 passes before any filtering. The trainer queues additive remote copies. Local retention does not limit the number of remote snapshots.

For planning only, assume the v3 adapter shape, FP32 adapter weights and two FP32 Adam moments. That gives `43,278,336 × 12 bytes ≈ 495.3 MiB` per full restart snapshot before metadata. The table assumes the archived 3.62 s/update and one successful copy of every scheduled save.

| Save interval | Scheduled copies | Payload over 2,700 steps | Mean upload rate to keep up | Nominal time between saves |
|---:|---:|---:|---:|---:|
| 5 steps (current) | 540 | 261.2 GiB | 27.4 MiB/s | 18 s |
| 25 steps | 108 | 52.2 GiB | 5.5 MiB/s | 91 s |
| 50 steps | 54 | 26.1 GiB | 2.7 MiB/s | 181 s |

Actual uploads depend on the v5 warm-start adapter, dtypes, stalls, retries and interrupted transfers. A longer interval can lose an entire short session. **Measure first.** Record checkpoint bytes, sustained upload speed, backlog and p95 time to the first durable save. Choose an interval whose upload completes before the next save and whose first verified save fits the runtime. If neither works, reduce the payload or use a smaller base and a stable authorized runtime.

For recovery, the launcher currently checks four nonempty files. Record the exact base, tokenizer, packages, adapter, split, seed, step and hashes. Verify all required state, including scheduler, RNG and mixed-precision scaler where used. Publish a completion marker last. Keep the previous verified snapshot available. In a fresh process, restore the optimizer and compare the next batch, learning rate, step and loss against an uninterrupted control. Loading only adapter weights is a warm start. Count progress by **verified recoverable updates per elapsed hour**, including staging and resets.

## What Japa might mean

The name is ambiguous. Two technologies have quite different uses here.

- **JEPA**, a joint-embedding predictive architecture, learns to predict representations. [I-JEPA](https://arxiv.org/abs/2301.08243) predicts features of missing image regions. [V-JEPA 2](https://arxiv.org/abs/2506.09985) works with video. [VL-JEPA](https://arxiv.org/abs/2512.10942) predicts text embeddings from visual and language context. A plausible future use is retrieving similar, reviewed inspection photographs for a Forge part. Start with a frozen encoder and compare top-five retrieval against part metadata and a simpler image encoder. Split by physical part and lot to avoid near-identical views crossing sets. Require licensed images, reviewed relevance labels and improvement on unseen parts. Show references only. Similarity cannot certify a defect, measurement or release. The present text replay offers no test of that benefit.
- **JAX** is a separate numerical computing framework. Its [host offloading](https://docs.jax.dev/en/latest/201/memory-spaces.html) can move tensors between devices and host RAM. SZM AI already has a PyTorch trainer, adapter registry and resume path. Test PyTorch's [saved-tensor CPU support](https://docs.pytorch.org/docs/2.14/autograd.html#torch.autograd.graph.save_on_cpu) or selective checkpointing before considering a framework migration. The technique that moves model weights between these locations is called **parameter offload**.

## Experiment plan and decision rules

These proposed pilot criteria supplement the [existing promotion policy](../../MODEL_ORCHESTRATION_POLICY.md). No paid run or large download is part of this study.

1. **Freeze the evidence.** Use a new, reviewed split and a separate development set. Reserve a final set of 200 new cases from independent sources, for example 100 informal but solvable calculator requests, 40 missing or ambiguous inputs, 30 unsupported requests and 30 negation or inspection traps. Keep source families together. Record per-case intended route, exact typed values and units, required clarification and allowed action. Prohibit tuning on the final set.
2. **Measure before tuning.** Run the policy's six comparisons on v1–v3, expanded and critical, then use the blind suite for the locked comparison. Include deterministic only, model only, retrieval-assisted, router plus calculators, model with tools and the combined pipeline. Score raw model text separately from the routed answer. Log actual model calls. Test the original 4B model and a simple synonym baseline on the new language task. The existing [evaluation CLI](../../../evaluation/run_evaluation.py) constructs `SzmAI()`. It needs a separate comparison harness for those model arms. The current [reasoning part](../../../szm_ai/parts/reasoning.py) is a free-text fallback.
3. **Test cost and recovery on a development slice.** After authorization, pin the base and environment, including the resolved tokenizer template and quantization. Use fresh processes. Hold data order, seed 3407, microbatch 1, accumulation 4, rank 16, length 384 and learning rate 5e-5 fixed. Start with the current prompt and the metadata-free variant. Use five warm-up and 30 timed updates per arm plus a forced restart at step 10 in a separate replay. Preserve the same total scheduler horizon. Stop on out-of-memory errors, unexplained non-finite gradients, skipped updates that persist, changed targets, failed restores or accumulating uploads. A short run measures feasibility only.
4. **Change one resource choice at a time.** If memory is tight, measure full recomputation, selective RAM offload or optimizer compression according to the peak. Require unchanged or better quality. Keep a change if it makes a failing run fit reliably or improves recoverable throughput by at least 10% across three repeats. A slower method that enables a larger candidate still has to meet the runtime budget. Test 9B against the best 4B configuration with the same input cases and supervision. Consider 14B only after identifying specific unresolved errors and budgeting its load, disk and evaluation cost.
5. **Make the decision on held-out performance.** Use three training seeds for finalists. Compare the same questions across systems using strict final answers, exact extraction, unnecessary refusals, correct clarifications, false RELEASEs, p95 latency and resource costs. Report paired wins and losses by family and a 95% interval resampling independent source groups. A proposed minimum for the larger model is five additional correct outcomes per 100 solvable requests, with a positive paired lower bound and no guard or refusal regression. If evidence is inconclusive, retain the cheaper passing system or the deterministic core.

For each run log cold start, time to first verified save, supervised tokens/s, elapsed hours including retries, peak host RAM, free storage, bytes read/written, queue age and GPU peaks for load, forward, backward, update, save and evaluation. Synchronize CUDA at phase boundaries and reset peak counters. Separate [allocated and reserved GPU memory](https://docs.pytorch.org/docs/2.14/notes/cuda.html) from sampled `nvidia-smi` usage. Keep revisioned evaluation reports keyed by model, adapter, dataset, prompt and decoding settings.

**Promotion stays separate.** The v6 launcher scores v1–v3 but calls `promote_or_reject` with v1 alone and can reuse reports by filename. Run experiments in a separate candidate-only directory. Require the legacy gain gate, zero critical false RELEASEs, expanded parity in every family, no guard regression, clean provenance, immutable revisions, cost evidence and tested rollback. Preserve every deterministic refusal. If any check fails, leave the prior version in place. The numbers here provide no authorization to deploy an adapter.

## Reproduce the analysis

From the repository root, Python 3.11+ is sufficient for the offline audit. It rebuilds a temporary replay, runs the existing scorers with a backend that declines, tests the eight pairs and prints aggregate JSON. No model, GPU, network or credentials are needed.

```sh
python3 -B docs/research/training-memory/audit.py
```

For exact token counts I used Python 3.12.14, Transformers 5.18.0, Tokenizers 0.23.3 and Jinja2 3.1.6. Point the optional argument at a local directory with only `config.json`, `tokenizer.json`, `tokenizer_config.json` and `chat_template.jinja` from the pinned [9B tree](https://huggingface.co/khazarai/Qwen3.5-9B-Kimi-k3-Distilled/tree/3a8cc8a0406d74c8dbf6daadd5f96bb21168e5c7). [results.json](results.json) records file digests. The template matches the [archived checksum](../../../training/results/selflearn_v3_qwen35_20261218/SHA256SUMS).

```sh
python3 -B docs/research/training-memory/audit.py --tokenizer /path/to/local/tokenizer
```

The audit uses the text tokenizer directly with remote code disabled and `fix_mistral_regex=False` for a fixed comparison. The archived run warned about tokenizer regex handling. A sensitivity check with the flag enabled changed the original total by 16 tokens and left the maximum at 238. Recheck token IDs with the actual runtime before training. [audit.py](audit.py) only reports overlaps. It does not sanitize the live pipeline or implement an offload backend.
