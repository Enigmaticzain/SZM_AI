"""Assemble independent parts into one routed engineering assistant.

The assembler is intentionally dumb: it holds an ordered list of parts and
returns the first part that claims the request.  All engineering judgement
lives inside the parts, so any part can be tested, replaced or disabled without
touching the others.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Iterable, Optional, Sequence

from .contracts import EngineeringRequest, Part, PartResult
from .parts.engineering import EngineeringPart
from .parts.inspection import InspectionPart
from .parts.knowledge import KnowledgePart
from .parts.reasoning import ModelBackend, ModelReasoningPart


def default_parts(
    *,
    model_backend: Optional[ModelBackend] = None,
    include_knowledge: bool = True,
    include_reasoning: bool = True,
) -> list[Part]:
    """Build the standard part stack in priority order.

    Inspection runs before arithmetic so disposition questions are never
    answered by a numeric coincidence.  The model, when supplied, runs last and
    only sees questions the deterministic parts declined.
    """
    parts: list[Part] = [InspectionPart(), EngineeringPart()]
    if include_knowledge:
        parts.append(KnowledgePart())
    if include_reasoning and model_backend is not None:
        parts.append(ModelReasoningPart(model_backend))
    return parts


class SzmAI:
    """The assembled assistant: an ordered, inspectable part pipeline."""

    def __init__(self, parts: Optional[Sequence[Part]] = None) -> None:
        self.parts: list[Part] = list(parts) if parts is not None else default_parts()

    def route(self, request: EngineeringRequest) -> Optional[PartResult]:
        for part in self.parts:
            result = part.handle(request)
            if result is not None:
                return result
        return None

    def answer(
        self,
        question: str,
        *,
        context: str = "",
        metadata: Optional[dict] = None,
    ) -> PartResult:
        request = EngineeringRequest(
            question=question,
            context=context,
            metadata=dict(metadata or {}),
        )
        result = self.route(request)
        if result is not None:
            return result
        return PartResult(
            part="assembly",
            final=None,
            explanation=(
                "No part could answer this request. Add the missing inputs or "
                "enable a model reasoning backend."
            ),
            warnings=("no part claimed the request",),
            confidence=0.0,
        )

    def answer_text(
        self,
        question: str,
        *,
        context: str = "",
        metadata: Optional[dict] = None,
    ) -> str:
        return self.answer(question, context=context, metadata=metadata).render()

    def structured_answer(
        self,
        question: str,
        *,
        context: str = "",
        metadata: Optional[dict] = None,
    ) -> dict[str, Any]:
        """Explainable response contract for desktop/Forge consumers.

        ``verification_status`` is derived from the handling part so a
        caller can always tell a deterministic verified result from
        evidence-only retrieval and from unverified model output.  A model
        part is only ever reached when every deterministic part declined,
        so it can never override a deterministic refusal (e.g. HOLD).
        """
        result = self.answer(question, context=context, metadata=metadata)
        return self.structured_result(result)

    def structured_result(self, result: PartResult) -> dict[str, Any]:
        """Structured dict for an already-computed result (no re-routing)."""
        if not result.verification_status:
            if result.part in ("inspection", "engineering"):
                status = (
                    "deterministic-insufficient-evidence"
                    if result.final == "INSUFFICIENT"
                    else "deterministic-verified"
                )
            elif result.part == "knowledge":
                status = "evidence-only"
            elif result.part == "reasoning":
                status = "model-unverified"
            else:
                status = "unanswered"
            result = replace(result, verification_status=status)
        return result.to_dict()

    def part_names(self) -> list[str]:
        return [getattr(part, "name", type(part).__name__) for part in self.parts]


def assemble(parts: Optional[Iterable[Part]] = None) -> SzmAI:
    """Convenience constructor used by the CLI and integrations."""
    return SzmAI(list(parts) if parts is not None else default_parts())
