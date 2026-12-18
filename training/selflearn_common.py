"""Shared, dependency-free helpers for the SZM AI self-learning pipeline.

Importing this module never imports torch/unsloth/transformers, so CPU-only
tooling and tests can use it anywhere.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Iterable, Optional

# Prompt suffix shared by ingestion, continual training, evaluation and the
# acceptance benchmark. Keeping one source of truth avoids the train/inference
# prompt mismatch that invalidated an earlier Qwen3-4B run.
INSTRUCTION_SUFFIX = (
    " Begin with exactly one plain-text line FINAL: and your answer with the "
    "requested unit, if any. Then give a brief calculation. No markdown, no "
    "bold, no extra sections after the answer line."
)

DEFAULT_WORK_DIR = "/content/szm_ai_training"
DEFAULT_BASE_MODEL = "unsloth/Qwen3-4B-Instruct-2507"


def normalize_text(value: object) -> str:
    """Normalize line endings and strip surrounding whitespace."""
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return text.strip()


def unwrap_tokenizer(tokenizer):
    """Return the underlying text tokenizer when given a multimodal processor.

    Some newer checkpoints load as a processor (for example Qwen3VLProcessor)
    whose real text tokenizer, with encode/eos/pad/save_pretrained, is exposed
    as ``.tokenizer``.  Training and evaluation only need the text tokenizer.
    """
    inner = getattr(tokenizer, "tokenizer", None)
    if inner is not None and inner is not tokenizer and hasattr(inner, "encode"):
        return inner
    return tokenizer


def ensure_pad_token(tokenizer):
    """Ensure pad token and id exist, falling back to EOS; return tokenizer."""
    if getattr(tokenizer, "pad_token", None) is None and getattr(tokenizer, "eos_token", None) is not None:
        tokenizer.pad_token = tokenizer.eos_token
    if getattr(tokenizer, "pad_token_id", None) is None and getattr(tokenizer, "eos_token_id", None) is not None:
        tokenizer.pad_token_id = tokenizer.eos_token_id
    return tokenizer


def chat_template_kwargs(tokenizer) -> dict:
    """Disable thinking for chat templates that support ``enable_thinking``.

    The completion target starts directly with ``FINAL:``; using the same
    closed-thinking generation prompt in training, evaluation and inference
    prevents the model from learning answers inside an open thinking block.
    Templates without the switch are untouched.
    """
    template = getattr(tokenizer, "chat_template", None)
    if not template:
        getter = getattr(tokenizer, "get_chat_template", None)
        if callable(getter):
            try:
                template = getter()
            except Exception:
                template = None
    if isinstance(template, dict):
        source = "\n".join(value for value in template.values() if isinstance(value, str))
    elif isinstance(template, str):
        source = template
    else:
        source = ""
    if "enable_thinking" in source:
        return {"enable_thinking": False}
    return {}


def canonical_record(record: dict) -> dict:
    """Return the fields that define a training example, normalized."""
    return {
        "instruction": normalize_text(record.get("instruction", "")),
        "input": normalize_text(record.get("input", "")),
        "output": normalize_text(record.get("output", "")),
    }


def record_hash(record: dict) -> str:
    """Stable SHA-256 of the canonical training fields (metadata excluded)."""
    payload = json.dumps(
        canonical_record(record), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def read_jsonl(path: Path) -> list[dict]:
    records: list[dict] = []
    if not path.exists():
        return records
    with open(path, "r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"{path}:{line_number}: record must be a JSON object")
            records.append(obj)
    return records


def write_jsonl(path: Path, records: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def build_user_content(instruction: str, input_text: str = "") -> str:
    """Canonical user message used by both training and inference."""
    instruction = normalize_text(instruction)
    input_text = normalize_text(input_text)
    if input_text:
        return f"{instruction}\n\n{input_text}{INSTRUCTION_SUFFIX}"
    return f"{instruction}{INSTRUCTION_SUFFIX}"


def build_completion(output: str) -> str:
    """Canonical assistant target. Starts with the required FINAL: line."""
    output = normalize_text(output)
    if output.upper().startswith("FINAL:"):
        return output
    return f"FINAL: {output}"


def build_messages(
    instruction: str,
    input_text: str = "",
    output: Optional[str] = None,
) -> list[dict]:
    messages = [
        {"role": "user", "content": build_user_content(instruction, input_text)},
    ]
    if output is not None:
        messages.append({"role": "assistant", "content": build_completion(output)})
    return messages


def make_masked_labels(prompt_ids: list[int], full_ids: list[int], ignore_index: int = -100) -> list[int]:
    """Mask prompt tokens for completion-only loss; verify exact prefix alignment."""
    prompt_ids = list(prompt_ids)
    full_ids = list(full_ids)
    if len(prompt_ids) == 0:
        raise ValueError("prompt_ids must not be empty")
    if len(full_ids) < len(prompt_ids) or full_ids[: len(prompt_ids)] != prompt_ids:
        raise ValueError(
            "Chat template full-conversation tokens do not start with the "
            "generation prompt tokens; refusing to train with misaligned labels."
        )
    labels = list(full_ids)
    for index in range(len(prompt_ids)):
        labels[index] = ignore_index
    return labels


def prepare_tokenized_ids(
    prompt_ids: list[int],
    full_ids: list[int],
    max_seq_len: int,
    ignore_index: int = -100,
) -> Optional[dict]:
    """Build one completion-only training example or return None if too long.

    Prompt tokens are never truncated; a prompt longer than the budget is
    skipped rather than silently dropping the question. The completion may be
    truncated to fit max_seq_len, but at least one completion token must remain.
    """
    prompt_ids = list(prompt_ids)
    full_ids = list(full_ids)
    if len(prompt_ids) >= max_seq_len:
        return None
    labels = make_masked_labels(prompt_ids, full_ids, ignore_index=ignore_index)
    full_ids = full_ids[:max_seq_len]
    labels = labels[:max_seq_len]
    if all(label == ignore_index for label in labels):
        return None
    return {
        "input_ids": full_ids,
        "attention_mask": [1] * len(full_ids),
        "labels": labels,
    }
