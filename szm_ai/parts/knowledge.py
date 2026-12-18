"""Dependency-free retrieval over a small, curated engineering knowledge base.

This part never invents a numeric answer.  It returns traceable excerpts with a
source label so the assembler can ground an explanation in something reviewable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Sequence

from ..contracts import EngineeringRequest, Evidence, PartResult


@dataclass(frozen=True)
class KnowledgeDoc:
    source: str
    text: str
    keywords: tuple[str, ...]


DEFAULT_DOCS: tuple[KnowledgeDoc, ...] = (
    KnowledgeDoc(
        source="metrology/calibration-traceability",
        text=(
            "A measurement is only traceable when it is linked by an unbroken "
            "chain of calibrations to a recognised reference, and each link is "
            "documented with a calibration ID. A missing calibration ID blocks "
            "release; the disposition is HOLD."
        ),
        keywords=("calibration", "traceab", "release", "hold", "metrology"),
    ),
    KnowledgeDoc(
        source="signal-processing/nyquist",
        text=(
            "The Nyquist frequency is half the sampling rate. For a sample "
            "period dt the sampling rate is 1/dt, so f_N = 1/(2*dt). Sampling "
            "below 2x the highest signal frequency causes aliasing."
        ),
        keywords=("nyquist", "sampling", "alias", "frequency", "sample"),
    ),
    KnowledgeDoc(
        source="mechanical/tolerance-stackup",
        text=(
            "Diametral clearance is the difference between a bore and its mating "
            "pin. When measurement uncertainty is present, compare the full "
            "uncertainty interval against the allowable range: PASS only if "
            "fully inside, FAIL if disjoint, otherwise REVIEW."
        ),
        keywords=("clearance", "tolerance", "uncertainty", "interval", "review", "bore"),
    ),
    KnowledgeDoc(
        source="mechanical/beam-reactions",
        text=(
            "For a weightless, simply supported beam carrying a central point "
            "load, the two reactions are equal and each is half the total load."
        ),
        keywords=("beam", "reaction", "simply", "supported", "support", "load"),
    ),
    KnowledgeDoc(
        source="thermodynamics/thermal-resistance",
        text=(
            "Temperature rise across a thermal resistance follows dT = P * R_th, "
            "where P is dissipated power in watts and R_th is in kelvin per watt."
        ),
        keywords=("thermal", "temperature", "resistance", "dissipat", "kelvin"),
    ),
    KnowledgeDoc(
        source="fluids/continuity",
        text=(
            "Mass flow rate is density times volumetric flow rate: m_dot = rho * Q. "
            "Keep density and volumetric flow in consistent SI units before "
            "multiplying."
        ),
        keywords=("mass", "flow", "density", "continuity", "volumetric"),
    ),
    KnowledgeDoc(
        source="energy/power-time",
        text=(
            "Electrical energy is power multiplied by time, E = P * t. Convert "
            "time to hours to report watt-hours, or keep seconds to report joules."
        ),
        keywords=("energy", "power", "watt", "joule", "consumed"),
    ),
)


class KnowledgePart:
    """Keyword-overlap retrieval that returns evidence, never a bare number."""

    name = "knowledge"

    def __init__(
        self,
        docs: Sequence[KnowledgeDoc] = DEFAULT_DOCS,
        threshold: int = 1,
    ) -> None:
        self.docs = tuple(docs)
        self.threshold = threshold

    def search(self, question: str) -> list[tuple[int, KnowledgeDoc]]:
        low = question.lower()
        tokens = set(re.findall(r"[a-z0-9]+", low))
        scored: list[tuple[int, KnowledgeDoc]] = []
        for doc in self.docs:
            score = 0
            for keyword in doc.keywords:
                if keyword in low or keyword in tokens:
                    score += 1
            if score >= self.threshold:
                scored.append((score, doc))
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored

    def handle(self, request: EngineeringRequest) -> Optional[PartResult]:
        scored = self.search(request.question)
        if not scored:
            return None
        score, doc = scored[0]
        evidence = (Evidence(source=doc.source, text=doc.text, score=float(score)),)
        return PartResult(
            part="knowledge",
            final=None,
            explanation=doc.text,
            evidence=evidence,
            confidence=min(0.6, 0.2 * score),
        )
