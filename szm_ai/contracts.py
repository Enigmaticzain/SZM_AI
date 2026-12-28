"""Typed contracts shared by every SZM AI part.

The important design rule: a part never needs to know which other parts exist.
It receives an ``EngineeringRequest`` and either returns a ``PartResult`` or
``None`` (meaning "this is not my job").  The assembler owns routing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Protocol


@dataclass(frozen=True)
class EngineeringRequest:
    """One user question plus optional context from memory/UI."""

    question: str
    context: str = ""
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Evidence:
    """A traceable excerpt returned by a knowledge/retrieval part."""

    source: str
    text: str
    score: float = 0.0


#: Documented semantics for ``PartResult.confidence``.  These numbers are
#: *not* probabilities of correctness and must never be presented as such:
#: - deterministic parts (inspection/engineering): all required inputs were
#:   present and dimension-checked, and the governing rule was applied
#:   exactly (0.95) or, for interval dispositions, compared against the full
#:   uncertainty interval (0.95);
#: - knowledge: lexical retrieval strength only, capped at 0.6;
#: - model reasoning: unverified by construction (0.5) — a language model
#:   never overrides a deterministic result;
#: - assembly fallback: no part claimed the request (0.0).
CONFIDENCE_SEMANTICS: dict[str, str] = {
    "inspection": "deterministic rule applied to explicit evidence",
    "engineering": "deterministic calculation with dimension-checked inputs",
    "knowledge": "lexical retrieval score only; evidence, not a verified value",
    "reasoning": "unverified model output; never overrides deterministic parts",
    "assembly": "no part claimed the request",
}


@dataclass(frozen=True)
class Calculation:
    """A deterministic calculation with its inputs and assumptions."""

    name: str
    formula: str
    result: float
    unit: str
    inputs: Mapping[str, float | str] = field(default_factory=dict)
    assumptions: tuple[str, ...] = ()

    @property
    def answer(self) -> str:
        from .units import format_number

        return f"{format_number(self.result)} {self.unit}".strip()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "formula": self.formula,
            "result": self.result,
            "unit": self.unit,
            "answer": self.answer,
            "inputs": dict(self.inputs),
            "assumptions": list(self.assumptions),
        }


@dataclass(frozen=True)
class PartResult:
    """What a part returns to the assembler.

    ``final`` is the exact value/disposition that belongs on the strict
    ``FINAL:`` line.  It is optional for explanatory answers.
    """

    part: str
    final: Optional[str]
    explanation: str
    calculations: tuple[Calculation, ...] = ()
    evidence: tuple[Evidence, ...] = ()
    warnings: tuple[str, ...] = ()
    confidence: float = 0.0
    #: Verification status, e.g. "deterministic-verified",
    #: "deterministic-insufficient-evidence", "evidence-only",
    #: "model-unverified", "unanswered".  Derived by the assembler when a
    #: part leaves it empty; see SzmAI.structured_answer().
    verification_status: str = ""
    #: Inputs the part determined are missing (for INSUFFICIENT answers).
    missing_inputs: tuple[str, ...] = ()
    #: Applicability limits of the method used, when known.
    applicability: tuple[str, ...] = ()

    analysis: Optional[dict[str, Any]] = None

    @property
    def model_participated(self) -> bool:
        return self.part == "reasoning"

    def to_dict(self) -> dict[str, Any]:
        """Explainable, machine-readable form of this result.

        Distinguishes the final answer from method, inputs, assumptions,
        evidence, uncertainty (warnings), applicability, missing inputs and
        verification status, so a plausible explanation can never conceal
        which parts were actually verified.
        """
        return {
            **({"analysis": self.analysis} if self.analysis is not None else {}),
            "part": self.part,
            "final": self.final,
            "explanation": self.explanation,
            "warnings": list(self.warnings),
            "confidence": self.confidence,
            "confidence_semantics": CONFIDENCE_SEMANTICS.get(self.part, ""),
            "verification_status": self.verification_status,
            "model_participated": self.model_participated,
            "missing_inputs": list(self.missing_inputs),
            "applicability": list(self.applicability),
            "calculations": [calc.to_dict() for calc in self.calculations],
            "evidence": [
                {"source": item.source, "text": item.text, "score": item.score}
                for item in self.evidence
            ],
        }

    def render(self) -> str:
        """Render the shared answer format used by training and evaluation."""
        lines: list[str] = []
        if self.final is not None:
            lines.append(f"FINAL: {self.final}")
        if self.explanation.strip():
            lines.append(self.explanation.strip())
        for warning in self.warnings:
            lines.append(f"Note: {warning}")
        return "\n".join(lines).strip()


class Part(Protocol):
    """Minimal interface every SZM AI part implements."""

    name: str

    def handle(self, request: EngineeringRequest) -> Optional[PartResult]:
        ...
