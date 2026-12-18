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
