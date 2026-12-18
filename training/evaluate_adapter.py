"""Evaluate an SZM adapter (or the bare base model) on an acceptance benchmark.

Heavy imports are local so this module can be imported on CPU for tests/lint.

Example (Colab T4):
    python training/evaluate_adapter.py --out /content/szm_ai_training/eval/base.json
    python training/evaluate_adapter.py --adapter /content/szm_ai_training/checkpoints/adapters/v0001_abcd1234 \
        --out /content/szm_ai_training/eval/v0001.json
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from selflearn_common import (
    DEFAULT_BASE_MODEL,
    DEFAULT_WORK_DIR,
    build_user_content,
    chat_template_kwargs,
    ensure_pad_token,
    unwrap_tokenizer,
    utc_now,
)
from score_acceptance import load_benchmark


def _load_model(base_model: str, adapter: str | None, max_seq_len: int):
    import torch

    fast_lm = None
    try:
        from unsloth import FastLanguageModel as fast_lm
    except Exception as exc:  # version mismatch or missing package -> plain PEFT path
        print(f"[fallback] Unsloth unavailable ({type(exc).__name__}: {exc}); using transformers+peft+bitsandbytes")

    if fast_lm is not None:
        model, tokenizer = fast_lm.from_pretrained(
            model_name=base_model,
            max_seq_length=max_seq_len,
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
        tokenizer = AutoTokenizer.from_pretrained(base_model, trust_remote_code=False)
        model = AutoModelForCausalLM.from_pretrained(
            base_model,
            quantization_config=bnb_config,
            torch_dtype=torch.float16,
            device_map={"": 0},
        )
    tokenizer = ensure_pad_token(unwrap_tokenizer(tokenizer))
    if adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, adapter)
    if fast_lm is not None and hasattr(fast_lm, "for_inference"):
        fast_lm.for_inference(model)
    model.eval()
    return model, tokenizer


def generate_answer(model, tokenizer, question: str, max_new_tokens: int = 128) -> str:
    """Greedy generation with the shared prompt format. Returns only new text."""
    import torch

    user_content = build_user_content(question)
    encoded = tokenizer.apply_chat_template(
        [{"role": "user", "content": user_content}],
        add_generation_prompt=True,
        tokenize=True,
        return_tensors="pt",
        return_dict=True,
        **chat_template_kwargs(tokenizer),
    )
    input_ids = encoded["input_ids"].to(model.device)
    attention_mask = encoded["attention_mask"].to(model.device)
    prompt_len = input_ids.shape[1]
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else tokenizer.eos_token_id
    with torch.no_grad():
        generated = model.generate(
            input_ids=input_ids,
            attention_mask=attention_mask,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            pad_token_id=pad_id,
            eos_token_id=tokenizer.eos_token_id,
        )
    return tokenizer.decode(generated[0][prompt_len:], skip_special_tokens=True).strip()


def evaluate(cfg: argparse.Namespace) -> dict:
    import torch

    if not torch.cuda.is_available():
        raise SystemExit("ERROR: GPU evaluation requires a CUDA runtime.")
    benchmark = load_benchmark(Path(cfg.benchmark))
    adapter = str(Path(cfg.adapter).resolve()) if cfg.adapter else None
    if adapter and not Path(adapter).exists():
        raise SystemExit(f"Adapter directory not found: {adapter}")
    print(f"Loading base={cfg.base_model} adapter={adapter} max_seq_len={cfg.max_seq_len}")
    model, tokenizer = _load_model(cfg.base_model, adapter, cfg.max_seq_len)
    rows = []
    started = time.time()
    for case in benchmark["cases"]:
        answer = generate_answer(model, tokenizer, case["prompt"], max_new_tokens=cfg.max_new_tokens)
        rows.append({"id": case["id"], "prompt": case["prompt"], "answer": answer})
        first_line = answer.splitlines()[0] if answer else ""
        print(f"[{case['id']}] {first_line[:100]}")
    report = {
        "benchmark_id": benchmark.get("benchmark_id"),
        "benchmark_sha256": __import__("selflearn_common").sha256_file(Path(cfg.benchmark)),
        "adapter": adapter,
        "base_model": cfg.base_model,
        "decoding": {
            "do_sample": False,
            "max_new_tokens": cfg.max_new_tokens,
            "max_seq_len": cfg.max_seq_len,
            "prompt_format": "selflearn_common.build_user_content",
        },
        "used_4bit": True,
        "created_at": utc_now(),
        "elapsed_seconds": time.time() - started,
        "answers": rows,
    }
    out_path = Path(cfg.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved evaluation report: {out_path}")
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=Path(DEFAULT_WORK_DIR))
    parser.add_argument("--base-model", default=DEFAULT_BASE_MODEL)
    parser.add_argument("--adapter", default=None, help="Adapter directory; omit for base model.")
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=Path(__file__).resolve().parent / "acceptance_benchmark_v1.json",
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-new-tokens", type=int, default=128)
    parser.add_argument("--max-seq-len", type=int, default=768)
    return parser


if __name__ == "__main__":
    evaluate(build_parser().parse_args())
