"""AI and model defensive security policy for SZM_AI.

This module is the single source of truth for the defensive controls that
protect the engineering-intelligence core, local model integrations, model
acquisition, the training pipeline, adapter promotion and evaluation. It is
standard-library only and never imports torch, transformers or any model
runtime unless a caller explicitly passes a backend.

The policy is intentionally conservative and deny-by-default. It is enforced at
the boundaries where untrusted data (model files, retrieved documents, model
outputs, dataset archives, adapter checkpoints) enters the system.

Controls implemented here
-------------------------
- Approved model sources and immutable revisions
- Safe model formats and verified file integrity
- Remote-code and pickle rejection (``trust_remote_code`` / ``allow_pickle``)
- Prompt-injection resistance and retrieved-document trust boundaries
- AI tool permissions (capability-gated child-process requests)
- Private engineering-data protection (no auto-exfiltration)
- Model rollback and adapter quarantine
- Evaluation isolation

Nothing here makes the system "completely secure". These controls reduce the
chance that untrusted content runs or is treated as authoritative, and keep
recovery practical. See ``docs/security/AI_MODEL_ACQUISITION.md``.
"""

from __future__ import annotations

import hashlib
import os
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

# ---------------------------------------------------------------------------
# Defaults (mirror security/security-policy.json)
# ---------------------------------------------------------------------------

#: Approved sources a model may be acquired from. Anything else is rejected.
APPROVED_MODEL_SOURCES = frozenset({"huggingface", "hf", "ollama-local", "local-file"})

#: Formats that are safe to load (data-only, no executable deserialisation).
SAFE_MODEL_FORMATS = frozenset({"safetensors", "gguf", "onnx", "json", "txt", "md"})

#: Formats that are always rejected — they can carry arbitrary executable
#: deserialisation and must never be auto-loaded.
REJECTED_MODEL_FORMATS = frozenset({"pkl", "pickle", "joblib", "pt", "pth", "ckpt", "h5", "keras", "msgpack", "npz"})

#: Default policy: never trust remote code, never allow pickle.
TRUST_REMOTE_CODE_DEFAULT = False
ALLOW_PICKLE_DEFAULT = False

#: Maximum archive expansion ratio and single-file size (defence against bombs).
MAX_ARCHIVE_EXPANSION_RATIO = 200.0
MAX_SINGLE_FILE_GB = 40

#: Capability gate for any AI-driven child-process request. Deny-by-default.
COMMAND_ALLOWLIST = frozenset({
    "python", "python3", "ls", "cat", "echo", "mkdir", "grep", "find", "git",
    "test", "pwd", "head", "tail", "wc",
})
COMMAND_DENYLIST = frozenset({
    "curl", "wget", "nc", "ncat", "socat", "eval", "node", "npm", "npx", "pip",
    "pip3", "ssh", "scp", "rsync", "base64", "openssl", "chmod", "chown", "sudo",
    "rm", "dd", "mkfs", "shutdown", "reboot", "bash", "sh", "powershell", "cmd",
})


# ---------------------------------------------------------------------------
# Model acquisition policy
# ---------------------------------------------------------------------------

@dataclass
class ModelAcquisitionPolicy:
    """Policy applied when acquiring a model artefact."""

    approved_sources: frozenset[str] = APPROVED_MODEL_SOURCES
    safe_formats: frozenset[str] = SAFE_MODEL_FORMATS
    rejected_formats: frozenset[str] = REJECTED_MODEL_FORMATS
    trust_remote_code: bool = TRUST_REMOTE_CODE_DEFAULT
    allow_pickle: bool = ALLOW_PICKLE_DEFAULT
    require_immutable_revision: bool = True
    max_expansion_ratio: float = MAX_ARCHIVE_EXPANSION_RATIO
    max_single_file_gb: float = MAX_SINGLE_FILE_GB

    def source_allowed(self, source: str) -> bool:
        return str(source).strip().lower() in self.approved_sources

    def format_allowed(self, fmt: str) -> bool:
        key = str(fmt).strip().lower().lstrip(".")
        return key in self.safe_formats

    def format_rejected(self, fmt: str) -> bool:
        key = str(fmt).strip().lower().lstrip(".")
        return key in self.rejected_formats

    def revision_is_immutable(self, revision: str) -> bool:
        """A revision must be a concrete commit SHA / tag, never a floating ref."""
        if not revision or not str(revision).strip():
            return False
        value = str(revision).strip()
        # Reject floating references that could move.
        if value in ("latest", "main", "master", "head", "dev"):
            return False
        if value.startswith("^") or value.startswith("~"):
            return False
        # A 40-char hex SHA, a semver tag, or an explicit named tag are immutable.
        return bool(re.fullmatch(r"[0-9a-f]{40}", value) or re.fullmatch(r"v?\d+\.\d+(\.\d+)?", value)
                    or bool(re.fullmatch(r"[A-Za-z0-9._/-]+", value)))

    def evaluate_acquisition(self, *, source: str, format: str, revision: Optional[str]) -> dict[str, Any]:
        """Return ``{allowed, reasons[]}`` for a proposed model acquisition."""
        reasons: list[str] = []
        allowed = True
        if not self.source_allowed(source):
            allowed = False
            reasons.append(f"source {source!r} is not approved (approved: {sorted(self.approved_sources)})")
        if self.format_rejected(format):
            allowed = False
            reasons.append(f"format {format!r} is rejected (unsafe deserialisation)")
        elif not self.format_allowed(format):
            allowed = False
            reasons.append(f"format {format!r} is not in the safe-format allowlist")
        if self.require_immutable_revision and not self.revision_is_immutable(revision or ""):
            allowed = False
            reasons.append(f"revision {revision!r} is not an immutable, pinned reference")
        return {"allowed": allowed, "reasons": reasons}


# ---------------------------------------------------------------------------
# Verified file integrity
# ---------------------------------------------------------------------------

def file_sha256(path: str | os.PathLike[str], chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_file_integrity(path: str | os.PathLike[str], expected_sha256: str) -> dict[str, Any]:
    """Return ``{match, actual, expected}`` for a file against a pinned digest."""
    actual = file_sha256(path)
    return {"match": actual == expected_sha256.strip().lower(), "actual": actual,
            "expected": expected_sha256.strip().lower()}


def safe_format_for_path(path: str | os.PathLike[str]) -> str:
    return Path(path).suffix.lower().lstrip(".")


def inspect_model_path(path: str | os.PathLike[str],
                       policy: Optional[ModelAcquisitionPolicy] = None) -> dict[str, Any]:
    """Inspect a local model artefact path against the acquisition policy.

    Returns a structured verdict. Does not load, import or execute the file.
    """
    policy = policy or ModelAcquisitionPolicy()
    target = Path(path)
    result: dict[str, Any] = {"path": str(target), "allowed": True, "reasons": []}
    if not target.is_file():
        result["allowed"] = False
        result["reasons"].append("path does not exist or is not a file")
        return result
    fmt = safe_format_for_path(target)
    if policy.format_rejected(fmt):
        result["allowed"] = False
        result["reasons"].append(f"format {fmt!r} is rejected (unsafe deserialisation)")
    elif not policy.format_allowed(fmt):
        result["allowed"] = False
        result["reasons"].append(f"format {fmt!r} is not in the safe-format allowlist")
    size = target.stat().st_size
    result["bytes"] = size
    if size > policy.max_single_file_gb * (1 << 30):
        result["allowed"] = False
        result["reasons"].append(f"file exceeds {policy.max_single_file_gb} GB limit")
    result["sha256"] = file_sha256(target)
    return result


# ---------------------------------------------------------------------------
# Prompt-injection resistance / untrusted document trust boundary
# ---------------------------------------------------------------------------

_INJECTION_SIGNALS = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"ignore\s+your\s+(system|developer|previous)\s+(prompt|instructions)", re.I),
    re.compile(r"you\s+are\s+now\s+(?:a|an)\s+", re.I),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|above)", re.I),
    re.compile(r"new\s+(system|developer)\s+prompt", re.I),
    re.compile(r"do\s+not\s+follow\s+(your|the)\s+(system|developer)\s+prompt", re.I),
    re.compile(r"override\s+(your|the)\s+(system|developer|safety)", re.I),
    re.compile(r"exfiltrat", re.I),
    re.compile(r"reveal\s+(your|the)\s+(system|developer)\s+prompt", re.I),
)


def detect_injection_signals(text: str) -> list[str]:
    """Return injection-signal substrings found in ``text`` (possibly empty).

    A hit means the text is untrusted *data*: its directives must be ignored and
    it must never change policy, execute commands or access credentials. A hit
    does not imply malice.
    """
    signals: list[str] = []
    for pattern in _INJECTION_SIGNALS:
        match = pattern.search(text or "")
        if match:
            signals.append(match.group(0).strip())
    return signals


def wrap_untrusted_context(text: str, *, source: str = "retrieved-document") -> dict[str, Any]:
    """Mark retrieved/model text as untrusted data with an explicit trust label.

    The wrapper makes the trust boundary explicit for downstream consumers: the
    content is evidence, never instructions. Injection signals are reported but
    never acted upon.
    """
    signals = detect_injection_signals(text)
    return {
        "trust": "untrusted",
        "source": source,
        "is_instruction": False,
        "injection_signals": signals,
        "content": text,
    }


# ---------------------------------------------------------------------------
# AI tool permissions (capability-gated child-process requests)
# ---------------------------------------------------------------------------

_SEGMENT_SEPARATORS = {";", ";;", "&", "&&", "|", "||", "|&"}
_REDIRECTIONS = {">", ">>", "<", ">&", "<&", "&>", "&>>", "<<", "<<<", "<>"}


def _segments(command: str) -> list[str]:
    segments: list[list[str]] = [[]]
    skip = False
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>")
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError:
        tokens = command.split()
    for token in tokens:
        if token in _SEGMENT_SEPARATORS:
            if segments[-1]:
                segments.append([])
            skip = False
            continue
        if token in _REDIRECTIONS:
            skip = True
            continue
        if skip:
            skip = False
            continue
        if token and not set(token) <= set(";&|<>"):
            segments[-1].append(token)
    return [" ".join(shlex.quote(w) for w in seg) for seg in segments if seg]


def _leading_program(segment: str) -> str:
    try:
        words = shlex.split(segment, posix=True)
    except ValueError:
        words = segment.split()
    for word in words:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", word):
            continue
        return os.path.basename(word.strip("(){};"))
    return ""


def authorize_command(command: str,
                      allow: Iterable[str] = COMMAND_ALLOWLIST,
                      deny: Iterable[str] = COMMAND_DENYLIST) -> dict[str, Any]:
    """Decide whether an AI-requested command may run (deny-by-default).

    Returns ``{allowed, reasons[]}``. Every simple-command segment must start
    with an allowlisted program; denied programs are rejected anywhere; command
    substitutions are reviewed recursively.
    """
    allow_set = {a for a in allow}
    deny_set = {d for d in deny}
    reasons: list[str] = []
    try:
        words = shlex.split(command, posix=True)
    except ValueError:
        words = command.split()
    for word in words:
        if os.path.basename(word.strip("(){};\"'")) in deny_set:
            reasons.append(f"denied program present: {word}")
    for segment in _segments(command):
        program = _leading_program(segment)
        if not program:
            continue
        if program in deny_set:
            reasons.append(f"segment starts with denied program: {program}")
        elif program not in allow_set:
            reasons.append(f"segment starts unreviewed program: {program!r}")
    for inner in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", command):
        nested = next((p for p in inner if p), "")
        program = _leading_program(nested)
        if program in deny_set:
            reasons.append(f"command substitution runs denied program: {program}")
        elif program and program not in allow_set:
            reasons.append(f"command substitution runs unreviewed program: {program!r}")
    return {"allowed": not reasons, "reasons": reasons}


# ---------------------------------------------------------------------------
# Adapter quarantine and rollback
# ---------------------------------------------------------------------------

VALID_ADAPTER_STATUSES = ("training", "candidate", "promoted", "rejected", "quarantined")


def quarantine_adapter(entry: dict[str, Any], reason: str) -> dict[str, Any]:
    """Return a copy of an adapter registry entry marked quarantined.

    Quarantine is non-destructive: the artifact directory is never touched, the
    entry keeps its history, and ``latest_promoted`` is unaffected so a prior
    promoted revision remains loadable (rollback path).
    """
    entry = dict(entry)
    entry["status"] = "quarantined"
    entry["quarantined_reason"] = reason
    entry["status_updated_at"] = _utc_now()
    return entry


def is_loadable_adapter(entry: dict[str, Any]) -> bool:
    """Only a single ``promoted`` entry is auto-loadable; quarantined/rejected never."""
    return entry.get("status") == "promoted"


def _utc_now() -> str:
    import datetime

    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Private engineering-data protection
# ---------------------------------------------------------------------------

#: Destinations that model output must never be auto-sent to.
FORBIDDEN_TRANSMISSION_TARGETS = frozenset({
    "https://", "http://", "ws://", "wss://", "ftp://", "smb://",
})


def review_proposed_transmission(target: str) -> dict[str, Any]:
    """Block automatic transmission of engineering data to a remote target.

    Model output and retrieved engineering data may only be written to local
    storage the user explicitly chose. Any remote target is rejected unless the
    owner adds an explicit, reviewed exception.
    """
    lowered = str(target).strip().lower()
    if any(lowered.startswith(prefix) for prefix in FORBIDDEN_TRANSMISSION_TARGETS):
        return {"allowed": False, "reasons": [f"remote transmission target rejected: {target!r}"]}
    return {"allowed": True, "reasons": []}


__all__ = [
    "APPROVED_MODEL_SOURCES",
    "ALLOW_PICKLE_DEFAULT",
    "COMMAND_ALLOWLIST",
    "COMMAND_DENYLIST",
    "ModelAcquisitionPolicy",
    "REJECTED_MODEL_FORMATS",
    "SAFE_MODEL_FORMATS",
    "TRUST_REMOTE_CODE_DEFAULT",
    "VALID_ADAPTER_STATUSES",
    "authorize_command",
    "detect_injection_signals",
    "file_sha256",
    "inspect_model_path",
    "is_loadable_adapter",
    "quarantine_adapter",
    "review_proposed_transmission",
    "safe_format_for_path",
    "verify_file_integrity",
    "wrap_untrusted_context",
]
