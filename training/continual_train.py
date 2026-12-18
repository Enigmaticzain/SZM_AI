"""Continual QLoRA training on the cumulative replay corpus.

This script only runs heavy imports (torch/unsloth/transformers/peft) inside
train(), so CPU-side lint/import tests do not need GPU packages installed.

Guarantees:
- Trains on all accumulated corpus records (replay), not only the newest note.
- Completion-only loss: user prompt tokens are masked; prefix alignment is
  verified before training.
- Saves into a fresh versioned adapter directory; never overwrites old adapters.
- Registers the new adapter as a 'candidate'. Promotion requires the separate
  strict acceptance gate (promote_adapter.py); training loss is never treated
  as proof of engineering accuracy.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from registry import allocate_adapter_dir, load_registry, next_version, registry_path, save_registry
from selflearn_common import (
    DEFAULT_BASE_MODEL,
    DEFAULT_WORK_DIR,
    build_completion,
    build_user_content,
    chat_template_kwargs,
    ensure_pad_token,
    normalize_text,
    prepare_tokenized_ids,
    read_jsonl,
    sha256_file,
    unwrap_tokenizer,
    utc_now,
)

TARGET_MODULES = [
    "q_proj",
    "k_proj",
    "v_proj",
    "o_proj",
    "gate_proj",
    "up_proj",
    "down_proj",
    # Qwen3.5 hybrid linear-attention projections; simply unmatched on
    # pure full-attention bases such as Qwen3-4B.
    "in_proj_qkv",
    "in_proj_z",
    "in_proj_b",
    "in_proj_a",
    "out_proj",
]


def _as_id_list(encoded) -> list[int]:
    """Normalize tokenizer chat-template output to a flat list of ints."""
    if hasattr(encoded, "get") and not isinstance(encoded, list):
        encoded = encoded["input_ids"]
    if hasattr(encoded, "tolist"):
        encoded = encoded.tolist()
    if encoded and isinstance(encoded[0], list):
        encoded = encoded[0]
    return [int(token) for token in encoded]


def build_tokenized_examples(records: list[dict], tokenizer, max_seq_len: int) -> tuple[list[dict], list[dict]]:
    """Tokenize records with prompt masking; return (examples, skipped)."""
    examples: list[dict] = []
    skipped: list[dict] = []
    for index, row in enumerate(records):
        instruction = normalize_text(row.get("instruction", ""))
        input_text = normalize_text(row.get("input", ""))
        output = normalize_text(row.get("output", ""))
        if not instruction or not output:
            skipped.append({"index": index, "reason": "missing instruction or output"})
            continue
        prompt = build_user_content(instruction, input_text)
        completion = build_completion(output)
        prompt_ids = _as_id_list(
            tokenizer.apply_chat_template(
                [{"role": "user", "content": prompt}],
                tokenize=True,
                add_generation_prompt=True,
                **chat_template_kwargs(tokenizer),
            )
        )
        # Build the target directly from the canonical completion text instead
        # of re-rendering the full conversation through the chat template. Some
        # templates (e.g. Qwen3 thinking template) wrap assistant messages in
        # extra tokens, which would train on template artifacts rather than the
        # FINAL: answer seen at generation time.
        completion_ids = [int(token) for token in tokenizer.encode(completion, add_special_tokens=False)]
        eos_id = getattr(tokenizer, "eos_token_id", None)
        if eos_id is not None:
            completion_ids.append(int(eos_id))
        full_ids = list(prompt_ids) + completion_ids
        try:
            prepared = prepare_tokenized_ids(prompt_ids, full_ids, max_seq_len)
        except ValueError as exc:
            skipped.append({"index": index, "reason": str(exc)})
            continue
        if prepared is None:
            skipped.append({"index": index, "reason": "exceeds max_seq_len or no trainable completion tokens"})
            continue
        prepared["source"] = (row.get("metadata") or {}).get("source", "unknown")
        examples.append(prepared)
    return examples, skipped


def train(cfg: argparse.Namespace) -> dict:
    work_dir = Path(cfg.work_dir)
    corpus_path = Path(cfg.corpus) if cfg.corpus else work_dir / "data" / "engineering_corpus.jsonl"
    if not corpus_path.exists():
        raise SystemExit(f"Cumulative corpus not found: {corpus_path}. Run ingest.py first.")
    corpus_sha = sha256_file(corpus_path)
    replay_dir = Path(cfg.replay_dir) if cfg.replay_dir else work_dir / "data" / f"replay_{corpus_sha[:12]}"
    if not replay_dir.exists():
        raise SystemExit(f"Replay split not found: {replay_dir}. Run prepare_replay.py first.")
    train_records = read_jsonl(replay_dir / "train.jsonl")
    eval_records = read_jsonl(replay_dir / "eval.jsonl")
    if not train_records:
        raise SystemExit("Replay train split is empty; refusing to train.")

    ckpt_root = work_dir / "checkpoints"
    reg_path = registry_path(work_dir)
    registry = load_registry(reg_path)
    if cfg.dry_run:
        return {
            "dry_run": True,
            "base_model": cfg.base_model,
            "corpus_sha256": corpus_sha,
            "replay_dir": str(replay_dir),
            "train_records": len(train_records),
            "eval_records": len(eval_records),
            "next_version": next_version(registry, ckpt_root),
            "adapter_root": str(ckpt_root / "adapters"),
        }

    # Heavy imports are deliberately local and after dry-run so CPU-only
    # validation does not require torch/unsloth/transformers.
    import torch
    from transformers import Trainer, TrainingArguments

    try:
        from peft import PeftModel
    except ImportError:  # pragma: no cover - environment dependent
        PeftModel = None

    if not torch.cuda.is_available():
        raise SystemExit("ERROR: continual QLoRA training requires a CUDA GPU.")

    version, adapter_dir = allocate_adapter_dir(ckpt_root, registry, corpus_sha)
    print(f"Allocated adapter v{version:04d} -> {adapter_dir}")

    fast_lm = None
    try:
        from unsloth import FastLanguageModel as fast_lm
    except Exception as exc:  # version mismatch or missing package -> plain PEFT path
        print(f"[fallback] Unsloth unavailable ({type(exc).__name__}: {exc}); using transformers+peft+bitsandbytes")

    if fast_lm is not None:
        model, tokenizer = fast_lm.from_pretrained(
            model_name=cfg.base_model,
            max_seq_length=cfg.max_seq_len,
            dtype=torch.float16,
            load_in_4bit=True,
        )
    else:
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_use_double_quant=True,
        )
        tokenizer = AutoTokenizer.from_pretrained(cfg.base_model, trust_remote_code=False)
        model = AutoModelForCausalLM.from_pretrained(
            cfg.base_model,
            quantization_config=bnb_config,
            torch_dtype=torch.float16,
            device_map={"": 0},
        )

    tokenizer = ensure_pad_token(unwrap_tokenizer(tokenizer))

    if fast_lm is not None:
        if cfg.init_adapter:
            if PeftModel is None:
                raise SystemExit("peft is required for --init-adapter")
            print(f"Warm-starting from existing adapter: {cfg.init_adapter}")
            model = PeftModel.from_pretrained(model, cfg.init_adapter, is_trainable=True)
        else:
            model = fast_lm.get_peft_model(
                model,
                r=cfg.lora_r,
                lora_alpha=cfg.lora_r * 2,
                lora_dropout=0.0,
                bias="none",
                target_modules=TARGET_MODULES,
                use_gradient_checkpointing=True,
                random_state=cfg.seed,
            )
        if hasattr(fast_lm, "for_training"):
            fast_lm.for_training(model)
    else:
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training

        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
        if cfg.init_adapter:
            if PeftModel is None:
                raise SystemExit("peft is required for --init-adapter")
            print(f"Warm-starting from existing adapter: {cfg.init_adapter}")
            model = PeftModel.from_pretrained(model, cfg.init_adapter, is_trainable=True)
        else:
            lora_config = LoraConfig(
                r=cfg.lora_r,
                lora_alpha=cfg.lora_r * 2,
                lora_dropout=0.0,
                bias="none",
                target_modules=TARGET_MODULES,
                task_type="CAUSAL_LM",
            )
            model = get_peft_model(model, lora_config)
        model.train()

    if hasattr(model, "config"):
        model.config.use_cache = False

    examples, skipped = build_tokenized_examples(train_records, tokenizer, cfg.max_seq_len)
    if not examples:
        raise SystemExit("No tokenizable training examples; refusing to train.")
    print(
        f"Tokenized examples: {len(examples)} | skipped: {len(skipped)} | "
        f"max_seq_len={cfg.max_seq_len} | init_adapter={cfg.init_adapter}"
    )

    trainable_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total_params = sum(p.numel() for p in model.parameters())
    print(f"Trainable params: {trainable_params} / {total_params} ({100 * trainable_params / total_params:.3f}%)")

    pad_id = tokenizer.pad_token_id

    class TokenDataset(torch.utils.data.Dataset):
        def __len__(self):
            return len(examples)

        def __getitem__(self, index):
            return examples[index]

    def collate(features):
        max_len = max(len(item["input_ids"]) for item in features)
        input_ids, attention_mask, labels = [], [], []
        for item in features:
            pad = max_len - len(item["input_ids"])
            input_ids.append(item["input_ids"] + [pad_id] * pad)
            attention_mask.append(item["attention_mask"] + [0] * pad)
            labels.append(item["labels"] + [-100] * pad)
        return {
            "input_ids": torch.tensor(input_ids, dtype=torch.long),
            "attention_mask": torch.tensor(attention_mask, dtype=torch.long),
            "labels": torch.tensor(labels, dtype=torch.long),
        }

    save_strategy = "steps" if cfg.save_steps > 0 else "no"
    train_args = TrainingArguments(
        output_dir=str(adapter_dir),
        per_device_train_batch_size=cfg.batch_size,
        gradient_accumulation_steps=cfg.grad_accum,
        num_train_epochs=cfg.epochs,
        max_steps=cfg.max_steps,
        learning_rate=cfg.lr,
        warmup_steps=2,
        lr_scheduler_type="cosine",
        logging_steps=1,
        save_strategy=save_strategy,
        save_steps=cfg.save_steps if cfg.save_steps > 0 else 500,
        save_total_limit=None,
        report_to="none",
        fp16=True,
        seed=cfg.seed,
        data_seed=cfg.seed,
        remove_unused_columns=False,
        optim="adamw_torch",
    )
    trainer = Trainer(
        model=model,
        args=train_args,
        train_dataset=TokenDataset(),
        data_collator=collate,
    )
    started = time.time()
    train_result = trainer.train()
    elapsed = time.time() - started
    metrics = {key: float(value) for key, value in train_result.metrics.items()}

    trainer.save_model(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))
    summary = {
        "version": version,
        "status": "candidate",
        "created_at": utc_now(),
        "base_model": cfg.base_model,
        "adapter_dir": str(adapter_dir),
        "init_adapter": cfg.init_adapter,
        "corpus_path": str(corpus_path),
        "corpus_sha256": corpus_sha,
        "replay_dir": str(replay_dir),
        "train_records": len(train_records),
        "eval_records_in_replay": len(eval_records),
        "tokenized_examples": len(examples),
        "skipped_examples": skipped,
        "trainable_params": trainable_params,
        "total_params": total_params,
        "lora_r": cfg.lora_r,
        "lr": cfg.lr,
        "epochs": cfg.epochs,
        "max_steps": cfg.max_steps,
        "batch_size": cfg.batch_size,
        "grad_accum": cfg.grad_accum,
        "max_seq_len": cfg.max_seq_len,
        "seed": cfg.seed,
        "training_seconds": elapsed,
        "metrics": metrics,
        "note": (
            "Training loss is not an acceptance metric. This adapter is a candidate only; "
            "run evaluate_adapter.py and promote_adapter.py against the held-out benchmark."
        ),
    }
    (adapter_dir / "training_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    registry = load_registry(reg_path)  # reload in case metadata changed concurrently
    from registry import register_adapter

    register_adapter(
        registry,
        version=version,
        adapter_dir=adapter_dir,
        status="candidate",
        metadata={
            "base_model": cfg.base_model,
            "corpus_sha256": corpus_sha,
            "train_records": len(train_records),
            "tokenized_examples": len(examples),
            "init_adapter": cfg.init_adapter,
            "training_seconds": elapsed,
            "final_train_loss": metrics.get("train_loss"),
            "training_summary": str(adapter_dir / "training_summary.json"),
        },
    )
    save_registry(reg_path, registry)
    print(f"Adapter v{version:04d} saved and registered as candidate: {adapter_dir}")
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=Path(DEFAULT_WORK_DIR))
    parser.add_argument("--base-model", default=DEFAULT_BASE_MODEL)
    parser.add_argument("--corpus", type=Path, default=None)
    parser.add_argument("--replay-dir", type=Path, default=None)
    parser.add_argument("--init-adapter", default=None)
    parser.add_argument("--max-seq-len", type=int, default=768)
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--lr", type=float, default=8e-5)
    parser.add_argument("--epochs", type=float, default=1.0)
    parser.add_argument("--max-steps", type=int, default=-1)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--grad-accum", type=int, default=4)
    parser.add_argument("--save-steps", type=int, default=0)
    parser.add_argument("--seed", type=int, default=3407)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main() -> None:
    cfg = build_parser().parse_args()
    summary = train(cfg)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
