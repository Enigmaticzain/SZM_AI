"""Controlled knowledge-improvement pipeline for SZM AI (stdlib only).

Separates what earlier UI code conflated:

    conversation history ──▶ candidate material (UNVERIFIED)
    web/model output     ──▶ candidate material (UNVERIFIED)
    candidate            ──▶ validated (deterministic core or human review)
    validated            ──▶ approved (named approver, recorded revision)
    approved             ──▶ promoted verified corpus (revisioned, rollback-able)
    promoted corpus      ──▶ training-example export (dataset prep only;
                             no weight training happens here)

Ingesting text never establishes engineering truth. Promotion requires:
source provenance + recognised license, duplicate detection, blind/
held-out contamination rejection (by prompt hash), contradiction checks
against the verified corpus, deterministic engineering validation where
the core can recompute the claim, and a recorded human approval.

Usage:
    python3 training/learning_pipeline.py --work-dir data/learn status
    python3 training/learning_pipeline.py --work-dir data/learn submit \
        --prompt "..." --answer "..." --source "URL/title" \
        --license CC-BY --origin web
    python3 training/learning_pipeline.py --work-dir data/learn validate <id>
    python3 training/learning_pipeline.py --work-dir data/learn approve <id> --approver zain
    python3 training/learning_pipeline.py --work-dir data/learn promote
    python3 training/learning_pipeline.py --work-dir data/learn rollback 1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

STATE_NAME = "learning_pipeline_state.json"
ALLOWED_LICENSES = {
    "cc0", "cc-by", "cc-by-sa", "cc-by-nc", "mit", "apache-2.0",
    "bsd-2-clause", "bsd-3-clause", "public-domain", "authored-szm",
}
HELD_OUT_FILES = [
    REPO_ROOT / "evaluation" / "design_cases.json",
    REPO_ROOT / "training" / "acceptance_benchmark_v1.json",
    REPO_ROOT / "training" / "acceptance_benchmark_v2.json",
    REPO_ROOT / "training" / "acceptance_benchmark_v3.json",
    REPO_ROOT / "evaluation" / "benchmark_expanded.json",
    REPO_ROOT / "evaluation" / "critical_release_suite.json",
    REPO_ROOT / "evaluation" / "blind_benchmark.json",
]


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def normalize_prompt(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9.]+", text.lower()))


def prompt_hash(text: str) -> str:
    return hashlib.sha256(normalize_prompt(text).encode("utf-8")).hexdigest()


def _held_out_hashes() -> set[str]:
    hashes: set[str] = set()
    for path in HELD_OUT_FILES:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for case in data.get("cases", []):
            if case.get("prompt"):
                hashes.add(prompt_hash(str(case["prompt"])))
    blind_hashes = REPO_ROOT / "evaluation" / "blind_prompt_hashes.json"
    if blind_hashes.exists():
        try:
            hashes.update(json.loads(blind_hashes.read_text(encoding="utf-8")).get("hashes", []))
        except (OSError, ValueError):
            pass
    return hashes


def _answers_match(claimed: str, actual: str) -> bool:
    claimed = claimed.strip()
    actual = actual.strip()
    if claimed.lower() == actual.lower():
        return True
    def parse(value: str) -> Optional[tuple[float, str]]:
        m = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(.*)", value)
        if not m:
            return None
        return float(m.group(1)), m.group(2).strip().lower()

    parsed_claim, parsed_actual = parse(claimed), parse(actual)
    if parsed_claim and parsed_actual:
        return (
            parsed_claim[1] == parsed_actual[1]
            and math.isclose(parsed_claim[0], parsed_actual[0], rel_tol=0, abs_tol=1e-6)
        )
    return False


class LearningPipeline:
    """Append-only candidate store with gated, reversible promotion."""

    def __init__(self, work_dir: Path) -> None:
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.work_dir / STATE_NAME
        self.state = self._load()
        self._held_out = _held_out_hashes()

    # -- persistence ---------------------------------------------------------
    def _load(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {"candidates": {}, "promotions": [], "current_revision": 0}

    def _save(self) -> None:
        fd, tmp = tempfile.mkstemp(prefix=".lp-", suffix=".json", dir=str(self.work_dir))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.state, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp, self.state_path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    # -- ingestion ------------------------------------------------------------
    def submit(
        self,
        *,
        prompt: str,
        answer: str = "",
        source: str = "",
        license_id: str = "",
        origin: str = "conversation",
    ) -> dict:
        """Register candidate material. Never marks it verified."""
        record_id = prompt_hash(prompt)[:16]
        if record_id in self.state["candidates"]:
            # Exact duplicate: never overwrite the existing record (it may
            # already be validated/approved/promoted). Return it unchanged.
            return self.state["candidates"][record_id]
        record = {
            "id": record_id,
            "prompt": prompt,
            "claimed_answer": answer,
            "source": source,
            "license": license_id,
            "origin": origin,
            "state": "candidate",
            "reasons": [],
            "created_at": utc_now(),
            "revision": None,
            "validated_by": None,
            "approved_by": None,
        }
        normalized = normalize_prompt(prompt)
        tokens = set(normalized.split())

        # Contamination: held-out/blind prompts can never become training data.
        if prompt_hash(prompt) in self._held_out:
            record["state"] = "rejected"
            record["reasons"].append("held-out-or-blind-benchmark-contamination")
            self.state["candidates"][record_id] = record
            self._save()
            return record

        # Exact + near duplicate detection.
        for existing in self.state["candidates"].values():
            if existing["id"] == record_id:
                record["state"] = "rejected"
                record["reasons"].append("exact-duplicate")
                break
            other_tokens = set(normalize_prompt(existing["prompt"]).split())
            if tokens and other_tokens:
                jaccard = len(tokens & other_tokens) / len(tokens | other_tokens)
                if jaccard >= 0.9:
                    record["state"] = "rejected"
                    record["reasons"].append(f"near-duplicate-of:{existing['id']}")
                    break

        # Provenance + license.
        if not source.strip():
            record["reasons"].append("missing-source-provenance")
        if license_id.strip().lower() not in ALLOWED_LICENSES:
            record["reasons"].append("unrecognised-or-missing-license")
        if record["reasons"] and record["state"] == "candidate":
            # Keep as candidate with blocking reasons (fixable by resubmission
            # is not allowed due to hash id; a human may still inspect it).
            record["state"] = "candidate-blocked"

        # Contradiction vs the currently promoted verified corpus.
        for verified in self.verified_corpus():
            if normalize_prompt(verified["prompt"]) == normalized and verified.get(
                "claimed_answer", ""
            ).strip().lower() != answer.strip().lower():
                record["state"] = "candidate-blocked"
                record["reasons"].append(f"contradicts-verified:{verified['id']}")
                break

        self.state["candidates"][record_id] = record
        self._save()
        return record

    # -- validation -----------------------------------------------------------
    def validate(self, record_id: str) -> dict:
        """Recompute calculable claims with the deterministic core.

        Deterministic match → ``validated``. Mismatch → ``rejected``.
        Not deterministically answerable → stays ``candidate`` with reason
        ``unverifiable-by-deterministic-core`` (human review required).
        Model/web origin never validates itself.
        """
        record = self.state["candidates"][record_id]
        if record["state"] in ("promoted", "approved"):
            return record
        blocking = [r for r in record["reasons"] if not r.startswith("unverifiable")]
        if blocking:
            record["validated_by"] = None
            self._save()
            return record

        from szm_ai import SzmAI

        result = SzmAI().answer(record["prompt"])
        record["reasons"] = [r for r in record["reasons"] if not r.startswith("unverifiable")]
        if result.part in ("engineering", "inspection") and result.final is not None:
            if record["claimed_answer"].strip() and _answers_match(
                record["claimed_answer"], result.final
            ):
                record["state"] = "validated"
                record["validated_by"] = f"deterministic-core:{result.part}"
            elif record["claimed_answer"].strip():
                record["state"] = "rejected"
                record["reasons"].append(
                    f"deterministic-mismatch:claimed={record['claimed_answer']!r}:core={result.final!r}"
                )
            else:
                record["state"] = "candidate"
                record["reasons"].append("unverifiable-by-deterministic-core:no-claimed-answer")
        else:
            record["state"] = "candidate"
            record["reasons"].append("unverifiable-by-deterministic-core:human-review-required")
        self._save()
        return record

    def approve(self, record_id: str, approver: str, *, allow_unverifiable: bool = False) -> dict:
        record = self.state["candidates"][record_id]
        if record["state"] == "validated":
            record["state"] = "approved"
        elif allow_unverifiable and record["state"] == "candidate" and any(
            r.startswith("unverifiable") for r in record["reasons"]
        ) and not [r for r in record["reasons"] if not r.startswith("unverifiable")]:
            record["state"] = "approved"
            record["validated_by"] = "human-override-unverifiable"
        else:
            raise ValueError(f"cannot approve {record_id} in state {record['state']}")
        record["approved_by"] = approver
        record["approved_at"] = utc_now()
        self._save()
        return record

    # -- promotion (reversible) -------------------------------------------------
    def promote(self) -> dict:
        """Snapshot all approved records as a new verified revision."""
        approved = [
            dict(r) for r in self.state["candidates"].values() if r["state"] == "approved"
        ]
        revision = len(self.state["promotions"]) + 1
        for record in approved:
            record["state"] = "promoted"
            record["revision"] = revision
            self.state["candidates"][record["id"]] = record
        entry = {
            "revision": revision,
            "created_at": utc_now(),
            "candidate_ids": [r["id"] for r in approved],
            "count": len(approved),
        }
        self.state["promotions"].append(entry)
        self.state["current_revision"] = revision
        self._save()
        return entry

    def rollback(self, revision: int) -> dict:
        """Point the verified corpus back to an earlier revision (no deletion)."""
        known = {p["revision"] for p in self.state["promotions"]}
        if revision not in known and revision != 0:
            raise ValueError(f"unknown revision {revision}")
        self.state["current_revision"] = revision
        self._save()
        return {"current_revision": revision, "corpus": self.verified_corpus()}

    def verified_corpus(self) -> list[dict]:
        revision = self.state.get("current_revision", 0)
        if revision == 0:
            return []
        entry = next(p for p in self.state["promotions"] if p["revision"] == revision)
        return [self.state["candidates"][cid] for cid in entry["candidate_ids"]]

    def export_training_examples(self) -> list[dict[str, str]]:
        """Dataset preparation only: promoted verified Q/A → prompt/response."""
        return [
            {"prompt": r["prompt"], "response": r["claimed_answer"]}
            for r in self.verified_corpus()
            if r.get("claimed_answer", "").strip()
        ]

    def status(self) -> dict:
        counts: dict[str, int] = {}
        for record in self.state["candidates"].values():
            counts[record["state"]] = counts.get(record["state"], 0) + 1
        return {
            "candidates_by_state": counts,
            "total": len(self.state["candidates"]),
            "current_revision": self.state.get("current_revision", 0),
            "promotions": self.state["promotions"],
            "verified_count": len(self.verified_corpus()),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    p_submit = sub.add_parser("submit")
    p_submit.add_argument("--prompt", required=True)
    p_submit.add_argument("--answer", default="")
    p_submit.add_argument("--source", required=True)
    p_submit.add_argument("--license", dest="license_id", required=True)
    p_submit.add_argument("--origin", default="conversation")
    p_validate = sub.add_parser("validate")
    p_validate.add_argument("record_id")
    p_approve = sub.add_parser("approve")
    p_approve.add_argument("record_id")
    p_approve.add_argument("--approver", required=True)
    p_approve.add_argument("--allow-unverifiable", action="store_true")
    sub.add_parser("promote")
    p_rb = sub.add_parser("rollback")
    p_rb.add_argument("revision", type=int)
    sub.add_parser("export")

    args = parser.parse_args()
    pipeline = LearningPipeline(args.work_dir)
    if args.command == "status":
        print(json.dumps(pipeline.status(), indent=2))
    elif args.command == "submit":
        record = pipeline.submit(
            prompt=args.prompt, answer=args.answer, source=args.source,
            license_id=args.license_id, origin=args.origin,
        )
        print(json.dumps(record, indent=2))
    elif args.command == "validate":
        print(json.dumps(pipeline.validate(args.record_id), indent=2))
    elif args.command == "approve":
        try:
            print(json.dumps(pipeline.approve(
                args.record_id, args.approver,
                allow_unverifiable=args.allow_unverifiable,
            ), indent=2))
        except ValueError as exc:
            print(json.dumps({"error": str(exc)}))
            return 1
    elif args.command == "promote":
        print(json.dumps(pipeline.promote(), indent=2))
    elif args.command == "rollback":
        print(json.dumps(pipeline.rollback(args.revision), indent=2))
    elif args.command == "export":
        print(json.dumps(pipeline.export_training_examples(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
