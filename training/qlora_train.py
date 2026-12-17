# QLoRA fine-tuning on Qwen2.5-3B-Instruct (Apache 2.0) for SZM AI.
# Designed for a Colab Tesla T4 GPU (14.56 GiB) using Unsloth + TRL SFTTrainer.
#
# Prerequisites (Colab cells, run once):
#   pip install -q unsloth
#   pip install -q --no-deps trl peft accelerate bitsandbytes transformers datasets
#
# Resilient to Colab disconnections:
#   - checkpoints saved every SAVE_STEPS to ./checkpoints/
#   - resume_from_checkpoint if an adapter_* dir already exists
#   - manifest LATEST_RUN.json records the latest run for recovery

import os
import json
import time
import glob
import shutil
from pathlib import Path

import torch
from unsloth import FastLanguageModel
from trl import SFTTrainer, SFTConfig
from datasets import Dataset

WORK = Path(__file__).resolve().parent.parent
DATA = WORK / "data"
CKPT = WORK / "checkpoints"
LOG = WORK / "logs"
CKPT.mkdir(parents=True, exist_ok=True)
LOG.mkdir(parents=True, exist_ok=True)

MODEL_NAME = "unsloth/Qwen2.5-3B-Instruct"   # Apache 2.0, fits T4 (3 GiB 4-bit)
MAX_SEQ = 512
R = 16
LR = 2e-4
EPOCHS = 3
BATCH = 1
GRAD_ACC = 4
SAVE_STEPS = 5


def formatting_func(tokenizer):
    NL = "\n"

    def _fmt(examples):
        texts = []
        for ins, inp, out in zip(examples["instruction"], examples["input"], examples["output"]):
            user = ins + (NL + inp if inp and inp not in ("None", "") else "")
            msgs = [{"role": "user", "content": user},
                    {"role": "assistant", "content": out}]
            texts.append(tokenizer.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=False))
        return texts
    return _fmt


def main():
    print("=" * 60)
    print("SZM AI - QLoRA training (Qwen2.5-3B-Instruct, Unsloth + TRL)")
    print("=" * 60)
    print("GPU:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU (no GPU!)")
    if not torch.cuda.is_available():
        raise SystemExit("ERROR: QLoRA requires a CUDA GPU. No GPU detected.")

    # ---- load dataset ----
    train_recs = [json.loads(l) for l in open(DATA / "train.jsonl", encoding="utf-8") if l.strip()]
    eval_recs = [json.loads(l) for l in open(DATA / "eval.jsonl", encoding="utf-8") if l.strip()]
    print(f"Train examples: {len(train_recs)}  |  Eval examples: {len(eval_recs)}")

    # ---- load model (4-bit) + LoRA ----
    latest = sorted(glob.glob(str(CKPT / "adapter_*")))
    resume_from = latest[-1] if latest else None
    if resume_from:
        print(f"Resuming from checkpoint: {resume_from}")

    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=MODEL_NAME, max_seq_length=MAX_SEQ, dtype=None, load_in_4bit=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = FastLanguageModel.get_peft_model(
        model,
        r=R, lora_alpha=R * 2, lora_dropout=0.0, bias="none",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                        "gate_proj", "up_proj", "down_proj"],
        use_gradient_checkpointing=True, random_state=3407,
    )
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    print(f"Trainable: {trainable} / {total} ({100 * trainable / total:.3f}%)")

    train_ds = Dataset.from_list(train_recs)
    eval_ds = Dataset.from_list(eval_recs)

    run_id = time.strftime("%Y%m%d_%H%M%S")
    out_dir = CKPT / f"adapter_{run_id}"

    args = SFTConfig(
        dataset_text_field="text",
        max_seq_length=MAX_SEQ,
        per_device_train_batch_size=BATCH,
        gradient_accumulation_steps=GRAD_ACC,
        num_train_epochs=EPOCHS,
        learning_rate=LR,
        logging_steps=1,
        save_steps=SAVE_STEPS,
        save_total_limit=3,
        output_dir=str(out_dir),
        report_to="none",
        fp16=True,
        packing=False,
        remove_unused_columns=False,
    )

    trainer = SFTTrainer(
        model=model, tokenizer=tokenizer,
        train_dataset=train_ds, eval_dataset=eval_ds,
        formatting_func=formatting_func(tokenizer), args=args,
    )

    train_res = trainer.train(resume_from_checkpoint=resume_from)
    print("Train metrics:", train_res.metrics)

    # ---- save adapter + tokenizer + summary ----
    trainer.save_model(str(out_dir))
    tokenizer.save_pretrained(str(out_dir))
    summary = {
        "model": MODEL_NAME,
        "run_id": run_id,
        "adapter_dir": str(out_dir),
        "train_examples": len(train_recs),
        "eval_examples": len(eval_recs),
        "trainable_params": trainable,
        "metrics": train_res.metrics,
        "completed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(out_dir / "training_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print("Adapter saved to:", str(out_dir))

    # ---- optional: copy to Google Drive workspace if mounted ----
    DW = Path("/content/drive/MyDrive/szm_ai_project")
    if DW.exists():
        dest = DW / f"adapter_{run_id}"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(out_dir, dest)
        print("Also copied to Drive workspace:", str(dest))
    else:
        print("Note: Drive workspace not mounted (OAuth required). "
              "Checkpoints remain in", str(CKPT))

    # ---- manifest for recovery ----
    manifest = {
        "run_id": run_id,
        "adapter_dir": str(out_dir),
        "latest_checkpoint": str(out_dir),
        "work_dir": str(WORK),
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(WORK / "LATEST_RUN.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print("Manifest written:", str(WORK / "LATEST_RUN.json"))
    print("[OK] QLoRA training complete")


if __name__ == "__main__":
    main()
