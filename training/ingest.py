"""Ingest useful engineering notes into the cumulative SZM AI corpus.

Safety properties:
- Append-only: existing corpus records are never rewritten or deleted.
- Content-hash deduplication makes reruns idempotent.
- Heuristic quality gates reject placeholder text, link dumps and notes without
  engineering terms plus a quantitative/formula/disposition cue.
- Every record carries source metadata for traceability.

Usage:
    python training/ingest.py --work-dir /content/szm_ai_training \
        --inbox /content/szm_ai_training/inbox
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Optional

from selflearn_common import normalize_text, record_hash, sha256_file, utc_now

MIN_CHUNK_CHARS = 60
MAX_CHUNK_CHARS = 1200
SUPPORTED_TEXT_SUFFIXES = {".txt", ".md", ".log"}
SUPPORTED_JSONL_SUFFIXES = {".jsonl"}

DOMAIN_TERMS = (
    "drone", "uav", "quadcopter", "motor", "rotor", "propeller", "prop ", "battery",
    "lipo", "bms", "esc", "voltage", "current", "resistance", "circuit", "sensor",
    "imu", "gyro", "accelerometer", "barometer", "gps", "calibration", "control",
    "pid", "filter", "ekf", "aerodynamic", "airfoil", "thrust", "lift", "drag",
    "torque", "shaft", "gear", "bearing", "force", "pressure", "energy", "power",
    "thermal", "temperature", "heat", "stress", "strain", "torque", "material",
    "composite", "carbon fiber", "aluminum", "fastener", "bolt", "inspection",
    "tolerance", "specification", "measurement", "uncertainty", "clearance",
    "frequency", "sampling", "nyquist", "mass flow", "stiffness", "deflection",
    "flow", "density", "volt", "ohm", "newton", "conduct", "spring", "moment",
    "lever", "pipe", "fluid", "resistor",
    "young", "modulus", "reynolds", "bernoulli", "viscosity", "cantilever",
    "capacitance", "inductance", "inertia",
)

JUNK_PATTERNS = (
    r"\blorem ipsum\b",
    r"\btest\s+test\b",
    r"\btest123\b",
    r"\basdf\b",
    r"\bfoo\s*bar\b",
    r"\bhello\s+world\b",
    r"<\s*script\b",
    r"\bplaceholder\b",
)

# A quantitative cue: number with an engineering unit, an explicit formula,
# or a required engineering disposition.
UNIT_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:wh/kg|wh|w|kw|mw|mv|kv|v|ma|a|mah|ah|khz|hz|mhz|mm|cm|km|m|kg|g|"
    r"kn|n|nm|gpa|mpa|kpa|pa|k|°c|c|ms|us|s|min|h|rpm|ohm|ω|j|mj|wh|m/s\^2|m/s²|m/s|"
    r"kg/m\^3|kg/m3|kg/s|wh|%)\b",
    re.IGNORECASE,
)
DISPOSITION_RE = re.compile(r"\b(PASS|FAIL|REVIEW|HOLD|INSUFFICIENT|SUFFICIENT|RELEASE)\b", re.IGNORECASE)
LINK_RE = re.compile(r"(https?://|\[[^\]]+\]\([^)]+\))")


def _link_line_ratio(text: str) -> float:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return 0.0
    linked = sum(1 for line in lines if LINK_RE.search(line))
    return linked / len(lines)


def quality_reasons(text: str) -> list[str]:
    """Return reasons the text fails the engineering-knowledge gate ([] = pass)."""
    text = normalize_text(text)
    reasons: list[str] = []
    lowered = text.lower()
    if len(text) < MIN_CHUNK_CHARS:
        reasons.append(f"too short ({len(text)} < {MIN_CHUNK_CHARS} chars)")
    if len(re.findall(r"[A-Za-z]", text)) < 30:
        reasons.append("insufficient prose/letter content")
    for pattern in JUNK_PATTERNS:
        if re.search(pattern, lowered):
            reasons.append(f"placeholder/junk pattern: {pattern}")
    if _link_line_ratio(text) > 0.34:
        reasons.append("link-heavy resource list, not engineering knowledge")
    domain_hits = [term.strip() for term in DOMAIN_TERMS if term.strip() in lowered]
    if not domain_hits:
        reasons.append("no engineering domain term")
    has_unit = bool(UNIT_RE.search(text))
    has_formula = "=" in text
    has_disposition = bool(DISPOSITION_RE.search(text))
    if not (has_unit or has_formula or has_disposition):
        reasons.append("no quantitative unit, formula, or disposition cue")
    return reasons


def is_useful_engineering(text: str) -> bool:
    return not quality_reasons(text)


def _extract_title_and_body(text: str, fallback_name: str) -> tuple[str, str]:
    raw = normalize_text(text)
    lines = raw.split("\n")
    headings: list[str] = []
    body_lines: list[str] = []
    in_fence = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        heading = re.match(r"^(#{1,6})\s+(.*\S)\s*$", stripped)
        if heading and not in_fence:
            title_text = heading.group(2).strip()
            if not headings:
                headings.append(title_text)
                body_lines.append("")
            else:
                body_lines.append(title_text + ":")
                body_lines.append("")
            continue
        body_lines.append(line.rstrip())

    title = headings[0] if headings else ""
    if not headings:
        nonempty = [i for i, line in enumerate(body_lines) if line.strip()]
        if len(nonempty) > 1:
            first = body_lines[nonempty[0]].strip()
            if len(first) <= 120 and first.endswith(":"):
                title = first.rstrip(":").strip()
                body_lines[nonempty[0]] = ""
    if not title:
        title = Path(fallback_name).stem.replace("_", " ").replace("-", " ").strip()
    return title, "\n".join(body_lines)


def _split_large_block(block: str, max_chars: int) -> list[str]:
    if len(block) <= max_chars:
        return [block]
    sentences = re.split(r"(?<=[.!?;])\s+", block)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > max_chars:
            # Hard-wrap an extremely long unbroken fragment without dropping text.
            for start in range(0, len(sentence), max_chars):
                piece = sentence[start : start + max_chars].strip()
                if current:
                    chunks.append(current)
                    current = ""
                if piece:
                    chunks.append(piece)
            continue
        candidate = (current + " " + sentence).strip() if current else sentence
        if len(candidate) > max_chars:
            if current:
                chunks.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def chunk_engineering_text(text: str, fallback_name: str = "note") -> tuple[str, list[str]]:
    """Return (title, chunks) with paragraph-aware merging and size limits."""
    title, body = _extract_title_and_body(text, fallback_name)
    paragraphs = [re.sub(r"\s+", " ", part).strip() for part in re.split(r"\n\s*\n+", body)]
    paragraphs = [part for part in paragraphs if part]
    pieces: list[str] = []
    for paragraph in paragraphs:
        pieces.extend(_split_large_block(paragraph, MAX_CHUNK_CHARS))
    merged: list[str] = []
    current = ""
    for piece in pieces:
        candidate = (current + " " + piece).strip() if current else piece
        if len(candidate) >= MIN_CHUNK_CHARS:
            merged.append(candidate)
            current = ""
        else:
            current = candidate
    if current:
        if merged and len(merged[-1]) + 1 + len(current) <= MAX_CHUNK_CHARS:
            merged[-1] = merged[-1] + " " + current
        elif len(current) >= MIN_CHUNK_CHARS:
            merged.append(current)
    return title, merged


def _record_from_chunk(rel_source: str, title: str, chunk_index: int, total: int, chunk: str) -> dict:
    if total == 1:
        instruction = (
            f'According to the SZM engineering note "{title}", state the key facts, '
            "formulas, values, and conditions."
        )
    else:
        instruction = (
            f'According to section {chunk_index + 1} of the SZM engineering note "{title}", '
            "state the key facts, formulas, values, and conditions."
        )
    return {
        "instruction": instruction,
        "input": f"Source: {rel_source} | Type: note_recall | Chunk: {chunk_index + 1}/{total}",
        "output": chunk,
        "metadata": {
            "record_type": "note_recall",
            "source": rel_source,
            "chunk_index": chunk_index + 1,
            "chunk_count": total,
        },
    }


def records_from_text_file(path: Path, rel_source: str) -> tuple[list[dict], list[dict]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    title, chunks = chunk_engineering_text(text, fallback_name=path.name)
    accepted: list[dict] = []
    rejected: list[dict] = []
    if not chunks:
        rejected.append({"source": rel_source, "reason": "no usable engineering chunks"})
        return accepted, rejected
    for index, chunk in enumerate(chunks):
        reasons = quality_reasons(chunk)
        if reasons:
            rejected.append({"source": rel_source, "chunk": index + 1, "reasons": reasons})
            continue
        accepted.append(_record_from_chunk(rel_source, title, index, len(chunks), chunk))
    return accepted, rejected


def records_from_jsonl_file(path: Path, rel_source: str) -> tuple[list[dict], list[dict]]:
    """Accept curated Q/A JSONL rows: instruction, optional input, output."""
    accepted: list[dict] = []
    rejected: list[dict] = []
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                rejected.append({"source": rel_source, "line": line_number, "reasons": [f"invalid JSON: {exc}"]})
                continue
            if not isinstance(row, dict):
                rejected.append({"source": rel_source, "line": line_number, "reasons": ["not a JSON object"]})
                continue
            instruction = normalize_text(row.get("instruction", ""))
            output = normalize_text(row.get("output", ""))
            input_text = normalize_text(row.get("input", ""))
            if not instruction or not output:
                rejected.append(
                    {"source": rel_source, "line": line_number, "reasons": ["missing instruction or output"]}
                )
                continue
            if len(instruction) > 600 or len(output) > 3000:
                rejected.append(
                    {"source": rel_source, "line": line_number, "reasons": ["instruction/output too long"]}
                )
                continue
            reasons = quality_reasons(instruction + " " + input_text + " " + output)
            if reasons:
                rejected.append({"source": rel_source, "line": line_number, "reasons": reasons})
                continue
            source_input = f"Source: {rel_source} | Type: curated_qa"
            combined_input = f"{input_text}\n{source_input}" if input_text else source_input
            accepted.append(
                {
                    "instruction": instruction,
                    "input": combined_input,
                    "output": output,
                    "metadata": {
                        "record_type": "curated_qa",
                        "source": rel_source,
                        "line": line_number,
                    },
                }
            )
    return accepted, rejected


def ingest_inbox(
    work_dir: Path,
    inbox_dir: Optional[Path] = None,
    *,
    dry_run: bool = False,
) -> dict:
    """Scan inbox_dir and append accepted new records to the cumulative corpus.

    Returns a report dict with counts and rejection details. Existing corpus
    bytes are never modified; only new records are appended.
    """
    work_dir = Path(work_dir)
    inbox_dir = Path(inbox_dir) if inbox_dir is not None else work_dir / "inbox"
    data_dir = work_dir / "data"
    corpus_path = data_dir / "engineering_corpus.jsonl"
    data_dir.mkdir(parents=True, exist_ok=True)
    inbox_dir.mkdir(parents=True, exist_ok=True)

    existing_hashes: set[str] = set()
    existing_count = 0
    if corpus_path.exists():
        with open(corpus_path, "r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    existing_record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{corpus_path}:{line_number}: corrupt corpus line: {exc}") from exc
                existing_hashes.add(record_hash(existing_record))
                existing_count += 1

    report = {
        "run_at": utc_now(),
        "work_dir": str(work_dir),
        "inbox": str(inbox_dir),
        "dry_run": dry_run,
        "files_scanned": 0,
        "files_used": 0,
        "records_accepted": 0,
        "records_appended": 0,
        "duplicates_skipped": 0,
        "rejected": [],
        "ignored_files": [],
        "existing_corpus_records": existing_count,
        "new_corpus_records": existing_count,
    }
    new_records: list[dict] = []
    seen_hashes = set(existing_hashes)

    for path in sorted(inbox_dir.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel_source = str(path.relative_to(inbox_dir))
        suffix = path.suffix.lower()
        if suffix not in SUPPORTED_TEXT_SUFFIXES | SUPPORTED_JSONL_SUFFIXES:
            report["ignored_files"].append({"source": rel_source, "reason": f"unsupported suffix {suffix}"})
            continue
        report["files_scanned"] += 1
        if suffix in SUPPORTED_JSONL_SUFFIXES:
            accepted, rejected = records_from_jsonl_file(path, rel_source)
        else:
            accepted, rejected = records_from_text_file(path, rel_source)
        report["rejected"].extend(rejected)
        if accepted:
            report["files_used"] += 1
        for record in accepted:
            record["metadata"].update(
                {
                    "source_sha256": sha256_file(path),
                    "ingested_at": report["run_at"],
                    "pipeline": "ingest.py",
                }
            )
            digest = record_hash(record)
            if digest in seen_hashes:
                report["duplicates_skipped"] += 1
                continue
            seen_hashes.add(digest)
            record["metadata"]["record_sha256"] = digest
            new_records.append(record)

    report["records_accepted"] = len(new_records)
    if not dry_run and new_records:
        # Append mode only: previous corpus bytes remain untouched.
        with open(corpus_path, "a", encoding="utf-8") as handle:
            for record in new_records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
        report["records_appended"] = len(new_records)
    report["new_corpus_records"] = existing_count + report["records_appended"]
    report["corpus_path"] = str(corpus_path)
    report["corpus_sha256"] = sha256_file(corpus_path) if corpus_path.exists() else None

    if not dry_run:
        # Additive source manifest, kept for provenance/troubleshooting.
        sources_path = data_dir / "ingested_sources.json"
        sources: dict = {}
        if sources_path.exists():
            try:
                sources = json.loads(sources_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                sources = {}
        for path in sorted(inbox_dir.rglob("*")):
            if not path.is_file():
                continue
            rel_source = str(path.relative_to(inbox_dir))
            sources[rel_source] = {
                "sha256": sha256_file(path),
                "last_seen_at": report["run_at"],
            }
        sources_path.write_text(json.dumps(sources, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        report_path = data_dir / "ingestion_last_report.json"
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, default=Path("/content/szm_ai_training"))
    parser.add_argument("--inbox", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    report = ingest_inbox(args.work_dir, args.inbox, dry_run=args.dry_run)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
