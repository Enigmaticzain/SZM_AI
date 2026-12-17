"""Build deterministic, source-grouped replay splits from the cumulative corpus.

- Full cumulative replay: every accepted record is eligible for training, so
  older knowledge is not forgotten when new notes are ingested.
- Eval split is grouped by source file so near-duplicate chunks from the same
  note cannot leak across train/eval.
- Splits are versioned by corpus hash under data/replay_<hash>/ and are never
  used to delete corpus data.
- The acceptance benchmark is a separate, fixed file outside ingestion.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

from selflearn_common import (
    canonical_record,
    read_jsonl,
    record_hash,
    sha256_file,
    utc_now,
    write_jsonl,
)


def _source_of(record: dict) -> str:
    metadata = record.get("metadata")
    if isinstance(metadata, dict) and metadata.get("source"):
        return str(metadata["source"])
    input_text = str(record.get("input", ""))
    if "Source:" in input_text:
        return input_text.split("Source:", 1)[1].split("|", 1)[0].strip() or "unknown"
    return "unknown"


def _stable_source_rank(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def split_by_source(records: list[dict], eval_fraction: float = 0.2) -> tuple[list[dict], list[dict], dict]:
    """Group records by source and assign whole source groups to eval."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        groups[_source_of(record)].append(record)

    sources = sorted(groups, key=lambda name: (_stable_source_rank(name), name))
    source_count = len(sources)
    if source_count < 2 or eval_fraction <= 0:
        eval_sources: set[str] = set()
    else:
        eval_count = max(1, min(source_count - 1, int(math.ceil(source_count * eval_fraction))))
        # Smallest hash ranks go to eval; deterministic and independent of insertion order.
        eval_sources = set(sources[:eval_count])

    train_records: list[dict] = []
    eval_records: list[dict] = []
    for source in sorted(groups):
        target = eval_records if source in eval_sources else train_records
        target.extend(groups[source])
    split_info = {
        "sources": sorted(groups),
        "eval_sources": sorted(eval_sources),
        "train_sources": sorted(set(groups) - eval_sources),
        "eval_fraction_requested": eval_fraction,
    }
    return train_records, eval_records, split_info


def prepare_replay(
    work_dir: Path,
    *,
    corpus_path: Path | None = None,
    eval_fraction: float = 0.2,
) -> dict:
    work_dir = Path(work_dir)
    data_dir = work_dir / "data"
    corpus_path = Path(corpus_path) if corpus_path is not None else data_dir / "engineering_corpus.jsonl"
    if not corpus_path.exists():
        raise FileNotFoundError(f"Cumulative corpus not found: {corpus_path}")

    raw_records = read_jsonl(corpus_path)
    deduped: list[dict] = []
    seen: set[str] = set()
    duplicates = 0
    for raw in raw_records:
        record = canonical_record(raw)
        if not all(record.values()):
            raise ValueError("Corpus record missing instruction/input/output after normalization")
        digest = record_hash(record)
        if digest in seen:
            duplicates += 1
            continue
        seen.add(digest)
        # Preserve metadata and exact fields (normalized) for downstream provenance.
        enriched = dict(raw)
        enriched.update(record)
        enriched["metadata"] = dict(raw.get("metadata", {})) if isinstance(raw.get("metadata"), dict) else {}
        enriched["metadata"]["record_sha256"] = digest
        deduped.append(enriched)
    if not deduped:
        raise ValueError(f"Corpus has no usable records: {corpus_path}")

    train_records, eval_records, split_info = split_by_source(deduped, eval_fraction=eval_fraction)
    corpus_sha = sha256_file(corpus_path)
    replay_dir = data_dir / f"replay_{corpus_sha[:12]}"
    replay_dir.mkdir(parents=True, exist_ok=True)
    train_path = replay_dir / "train.jsonl"
    eval_path = replay_dir / "eval.jsonl"
    write_jsonl(train_path, train_records)
    write_jsonl(eval_path, eval_records)
    manifest = {
        "created_at": utc_now(),
        "corpus_path": str(corpus_path),
        "corpus_sha256": corpus_sha,
        "corpus_records_raw": len(raw_records),
        "corpus_records_deduped": len(deduped),
        "duplicates_removed_in_view": duplicates,
        "replay_dir": str(replay_dir),
        "train_path": str(train_path),
        "eval_path": str(eval_path),
        "train_count": len(train_records),
        "eval_count": len(eval_records),
        "train_sha256": sha256_file(train_path),
        "eval_sha256": sha256_file(eval_path),
        "split": split_info,
        "note": "Replay view is regenerated from the cumulative corpus; corpus records are never deleted.",
    }
    manifest_path = replay_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=Path("/content/szm_ai_training"))
    parser.add_argument("--corpus", type=Path, default=None)
    parser.add_argument("--eval-fraction", type=float, default=0.2)
    args = parser.parse_args()
    manifest = prepare_replay(args.work_dir, corpus_path=args.corpus, eval_fraction=args.eval_fraction)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
