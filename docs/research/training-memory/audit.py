"""Reproduce the SZM AI training-memory study on CPU. Print aggregate JSON only.

Uses a temporary replay and a backend that always declines. Never starts the
Colab launcher, downloads weights, trains a model or modifies an adapter.
Optional token counts require the four local tokenizer files in the report.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "training")]

from evaluation.run_evaluation import run_suite
from ingest import ingest_inbox
from learning_pipeline import HELD_OUT_FILES, prompt_hash
from prepare_replay import prepare_replay
from selflearn_common import read_jsonl
from szm_ai import SzmAI
from szm_ai.assembly import default_parts
from szm_ai.benchmark import run_benchmark
from szm_ai.parts.reasoning import CallableBackend
from training.score_acceptance import score_answer

# Handwritten diagnostics chosen after reading the parser. Never training data.
# Third field is an independent expected answer, including the requested unit.
PAIRS = [
    ("The monitor pulls a constant 84 W for 35 min. How many Wh go on the meter?",
     "A monitor draws 84 W for 35 min. What is the energy in Wh?", "49 Wh"),
    ("My drive delivers 7 N m at 16 rad/s. How many watts is that?",
     "A shaft transmits 7 N m of torque at 16 rad/s. What is the shaft power in W?", "112 W"),
    ("On a DC bench supply, 18 V across the load and 3 A through it. How many watts?",
     "A DC load draws 3 A at 18 V. What is the electrical power in W?", "54 W"),
    ("A block weighs in at 21 kg and takes up 0.007 m^3. How many kg per cubic metre?",
     "A block has mass 21 kg and volume 0.007 m^3. What is its density in kg/m^3?", "3000 kg/m^3"),
    ("A flat pad spreads 84 N uniformly over 0.007 m^2. How many Pa at the face?",
     "A pad applies 84 N over an area of 0.007 m^2. What is the pressure in Pa?", "12000 Pa"),
    ("A 15 kg trolley gains 2 m/s of speed each second in a straight line. What net push in N does that take?",
     "A 15 kg trolley accelerates at 2 m/s^2. What net force is required in N?", "30 N"),
    ("A linear spring needs 135 N for 9 mm of travel. How many newtons per millimetre?",
     "A linear spring deflects 9 mm under 135 N. What is the spring stiffness in N/mm?", "15 N/mm"),
    ("I read 32 V across a resistor and 4 A through it. How many ohms?",
     "A 32 V source drives 4 A through a resistor. What is the resistance in ohm?", "8 ohm"),
]


def replay():
    """Rebuild the launcher's six-inbox split without using any live work dir."""
    with tempfile.TemporaryDirectory() as work:
        added = []
        for suffix in ("", "_v2", "_v3", "_v4", "_v5", "_v6"):
            inbox = ROOT / "training" / ("selflearn_seed_inbox" + suffix)
            if not inbox.is_dir():
                raise FileNotFoundError(inbox)
            added.append(ingest_inbox(Path(work), inbox)["records_appended"])
        manifest = prepare_replay(Path(work), eval_fraction=0.1)
        rows = read_jsonl(Path(manifest["train_path"]))
        return rows, {
            "added_per_inbox": added,
            "train": len(rows),
            "eval": manifest["eval_count"],
            "sources": len(manifest["split"]["sources"]),
            "eval_sources": manifest["split"]["eval_sources"],
        }


def audit_suites(rows):
    exact = {r["instruction"] for r in rows}
    hashed = {prompt_hash(q) for q in exact}
    held_out, suites, suite_prompts = set(), {}, {}
    for path in HELD_OUT_FILES:
        cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
        prompts = [c["prompt"] for c in cases]
        suite_prompts[path.name] = set(prompts)
        held_out.update(prompts)
        calls = 0

        def decline(_prompt):
            nonlocal calls
            calls += 1
            return ""

        system = SzmAI(default_parts(model_backend=CallableBackend(decline)))
        if path.name.startswith("acceptance_"):
            result = run_benchmark(system, path)
        else:
            result = run_suite(path, system)
        suite_calls = calls
        # Repeat only cases where a final would be unwanted.
        for case in cases:
            if case["expected"] == "NO_FINAL":
                system.answer(case["prompt"])
        suites[path.name] = {
            "cases": len(cases),
            "passed": result["pass"],
            "false_release_count": result.get("false_release_count"),
            "fallback_calls": suite_calls,
            "fallback_calls_on_no_final": calls - suite_calls,
            "matching_cases": sum(q in exact for q in prompts),
            "distinct_matching_prompts": len(exact.intersection(prompts)),
            "normalized_matching_cases": sum(prompt_hash(q) in hashed for q in prompts),
        }
    held_hashes = {prompt_hash(q) for q in held_out}
    registry = json.loads((ROOT / "evaluation/blind_prompt_hashes.json").read_text(encoding="utf-8"))
    held_hashes.update(registry["hashes"])
    return held_hashes, {
        "suites": suites,
        "distinct_exact_overlaps": len(exact & held_out),
        "distinct_expanded_and_blind_shared": len(
            suite_prompts["benchmark_expanded.json"] & suite_prompts["blind_benchmark.json"]
        ),
        "exact_overlap_rows": sum(r["instruction"] in held_out for r in rows),
        "normalized_overlap_rows": sum(prompt_hash(r["instruction"]) in held_hashes for r in rows),
        "normalized_overlap_by_source": Counter(
            r["metadata"]["source"] for r in rows if prompt_hash(r["instruction"]) in held_hashes
        ),
    }


def language_probe():
    system = SzmAI()
    scores = {}
    for index, kind in enumerate(("informal", "rewritten")):
        answers = [system.answer(pair[index]) for pair in PAIRS]
        scores[kind] = {
            "answered_by": Counter(a.part for a in answers),
            "passed": sum(score_answer(a.render(), {"expected": p[2]}) for a, p in zip(answers, PAIRS)),
            "no_final": sum(a.final is None for a in answers),
        }
    return scores


def token_audit(rows, directory, held_hashes):
    from transformers import AutoTokenizer
    from continual_train import build_tokenized_examples

    files = ("tokenizer.json", "tokenizer_config.json", "config.json", "chat_template.jinja")
    hashes = {f: hashlib.sha256((directory / f).read_bytes()).hexdigest() for f in files}
    tokenizer = AutoTokenizer.from_pretrained(
        directory, local_files_only=True, trust_remote_code=False, fix_mistral_regex=False
    )

    keep = [prompt_hash(row["instruction"]) not in held_hashes for row in rows]

    def measure(records):
        # Deliberately above the largest row to observe length *before* clipping.
        items, skipped = build_tokenized_examples(records, tokenizer, 65536)
        if skipped or any(len(x["labels"]) >= 65536 for x in items):
            raise ValueError("Unmeasurable rows. Inspect the tokenizer and limits.")
        lengths = sorted(len(x["labels"]) for x in items)
        targets = [[t for t in x["labels"] if t != -100] for x in items]
        metrics = {
            "tokens": sum(lengths),
            "tokens_excluding_overlaps": sum(
                len(item["labels"]) for item, ok in zip(items, keep, strict=True) if ok
            ),
            "target_tokens": sum(map(len, targets)),
            "median": lengths[len(lengths) // 2],
            "p95": lengths[math.ceil(len(lengths) * 0.95) - 1],
            "max": lengths[-1],
            "rows_over_cap": {str(n): sum(k > n for k in lengths) for n in (192, 224, 256, 384)},
        }
        return metrics, targets

    baseline, targets = measure(rows)
    # Only the exact synthetic v6 label plus its auto-appended provenance.
    # Keep all other inputs and all metadata. No files are rewritten.
    label = "Curated SZM engineering seed drill v6\nSource: engineering_qa_seed_v6.jsonl | Type: curated_qa"
    variant = [dict(r, input="") if r["input"] == label else r for r in rows]
    reduced, new_targets = measure(variant)
    if targets != new_targets:
        raise ValueError("The target token sequences changed.")
    return {
        "sha256": hashes,
        "baseline": baseline,
        "v6_label_removed_in_memory": reduced,
        "changed_rows": sum(r["input"] == label for r in rows),
        "identical_target_sequences": True,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", type=Path, help="Directory of local tokenizer files")
    args = parser.parse_args()
    train, split = replay()
    hashes, findings = audit_suites(train)
    report = {"replay": split, **findings, "language_probe": language_probe()}
    if args.tokenizer:
        report["tokenization"] = token_audit(train, args.tokenizer.resolve(), hashes)
    print(json.dumps(report, indent=2, sort_keys=True))
