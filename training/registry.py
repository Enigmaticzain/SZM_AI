"""Additive adapter registry for SZM AI continual self-learning.

Rules:
- Adapter versions are append-only. Existing adapter directories are never
  overwritten or deleted, whether promoted, rejected, or left as candidates.
- Only registry metadata (status and gate evidence) is updated after training.
- `latest_promoted` is the only adapter `infer.py` will auto-load.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Optional

from selflearn_common import utc_now

SCHEMA_VERSION = 1
VALID_STATUSES = ("training", "candidate", "promoted", "rejected")


def registry_path(work_dir: Path) -> Path:
    return Path(work_dir) / "checkpoints" / "registry.json"


def load_registry(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        return {"schema": SCHEMA_VERSION, "adapters": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("adapters"), list):
        raise ValueError(f"Malformed adapter registry: {path}")
    if data.get("schema") != SCHEMA_VERSION:
        raise ValueError(f"Unsupported registry schema in {path}: {data.get('schema')!r}")
    return data


def save_registry(path: Path, registry: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic metadata write only. Adapter artifact directories are never touched.
    fd, tmp_name = tempfile.mkstemp(prefix=".registry.", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(registry, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def next_version(registry: dict, ckpt_root: Path) -> int:
    versions = [int(entry.get("version", 0)) for entry in registry.get("adapters", [])]
    for child in Path(ckpt_root).glob("adapters/v*"):
        suffix = child.name[1:].split("_", 1)[0]
        if suffix.isdigit():
            versions.append(int(suffix))
    return (max(versions) if versions else 0) + 1


def allocate_adapter_dir(ckpt_root: Path, registry: dict, corpus_sha256: str) -> tuple[int, Path]:
    """Reserve a fresh versioned adapter directory; never reuse an existing one."""
    version = next_version(registry, ckpt_root)
    short = (corpus_sha256 or "nocorpus")[:8]
    adapter_dir = Path(ckpt_root) / "adapters" / f"v{version:04d}_{short}"
    # exist_ok=False is the guard against overwriting an existing adapter.
    adapter_dir.mkdir(parents=True, exist_ok=False)
    return version, adapter_dir


def register_adapter(
    registry: dict,
    *,
    version: int,
    adapter_dir: Path,
    status: str,
    metadata: Optional[dict] = None,
) -> dict:
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid adapter status: {status}")
    adapters = registry.setdefault("adapters", [])
    if any(int(entry.get("version", 0)) == int(version) for entry in adapters):
        raise ValueError(f"Adapter version {version} is already registered; refusing to overwrite")
    entry = {
        "version": int(version),
        "status": status,
        "adapter_dir": str(Path(adapter_dir)),
        "created_at": utc_now(),
    }
    if metadata:
        entry.update(metadata)
    adapters.append(entry)
    return entry


def update_status(
    registry: dict,
    version: int,
    status: str,
    *,
    gate: Optional[dict] = None,
    note: Optional[str] = None,
) -> dict:
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid adapter status: {status}")
    for entry in registry.get("adapters", []):
        if int(entry.get("version", 0)) == int(version):
            entry["status"] = status
            entry["status_updated_at"] = utc_now()
            if gate is not None:
                entry["gate"] = gate
            if note:
                entry["note"] = note
            return entry
    raise KeyError(f"Adapter version {version} is not registered")


def get_adapter(registry: dict, version: int) -> Optional[dict]:
    for entry in registry.get("adapters", []):
        if int(entry.get("version", 0)) == int(version):
            return entry
    return None


def latest_promoted(registry: dict) -> Optional[dict]:
    promoted = [entry for entry in registry.get("adapters", []) if entry.get("status") == "promoted"]
    if not promoted:
        return None
    return max(promoted, key=lambda entry: int(entry.get("version", 0)))
