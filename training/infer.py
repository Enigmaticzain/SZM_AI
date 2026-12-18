"""Inference for SZM AI using the latest *promoted* adapter by default.

Fixes from the earlier draft:
- generation receives tensor kwargs (input_ids/attention_mask), not **dict;
- the same prompt format as training/evaluation is used;
- only promoted adapters are auto-selected; rejected/candidate adapters are
  ignored unless explicitly requested with --adapter;
- heavy imports are local so the module imports cleanly on CPU.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from registry import latest_promoted, load_registry, registry_path
from selflearn_common import (
    DEFAULT_BASE_MODEL,
    DEFAULT_WORK_DIR,
    build_user_content,
    chat_template_kwargs,
    ensure_pad_token,
    unwrap_tokenizer,
)


def resolve_adapter(work_dir: Path, explicit_adapter: str | None, no_adapter: bool) -> str | None:
    if no_adapter:
        return None
    if explicit_adapter:
        path = Path(explicit_adapter)
        if not path.exists():
            raise FileNotFoundError(f"Adapter directory not found: {path}")
        return str(path.resolve())
    registry = load_registry(registry_path(Path(work_dir)))
    entry = latest_promoted(registry)
    if entry is None:
        print("No promoted adapter in registry; using the base model.")
        return None
    print(f"Using promoted adapter v{entry['version']:04d}: {entry['adapter_dir']}")
    return entry["adapter_dir"]


def load_model(base_model: str, adapter: str | None, max_seq_len: int):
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


def ask(model, tokenizer, question: str, max_new_tokens: int = 128) -> str:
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=Path(DEFAULT_WORK_DIR))
    parser.add_argument("--base-model", default=DEFAULT_BASE_MODEL)
    parser.add_argument("--adapter", default=None, help="Explicit adapter dir (overrides registry).")
    parser.add_argument("--no-adapter", action="store_true", help="Force the bare base model.")
    parser.add_argument("--question", default=None, help="Answer one question and exit.")
    parser.add_argument("--max-new-tokens", type=int, default=128)
    parser.add_argument("--max-seq-len", type=int, default=768)
    return parser


def main() -> None:
    cfg = build_parser().parse_args()
    adapter = resolve_adapter(cfg.work_dir, cfg.adapter, cfg.no_adapter)
    model, tokenizer = load_model(cfg.base_model, adapter, cfg.max_seq_len)
    if cfg.question is not None:
        print(ask(model, tokenizer, cfg.question, cfg.max_new_tokens))
        return
    while True:
        try:
            question = input("SZM AI question (or 'quit'): ")
        except EOFError:
            break
        if question.strip().lower() in ("quit", "exit"):
            break
        if not question.strip():
            continue
        print("SZM AI:", ask(model, tokenizer, question, cfg.max_new_tokens))


if __name__ == "__main__":
    main()
