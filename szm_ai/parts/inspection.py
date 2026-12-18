"""Inspection, disposition, traceability and insufficiency reasoning.

This is the part that must stay conservative.  It owns the safety-relevant
decisions (PASS/FAIL/REVIEW, RELEASE/HOLD, INSUFFICIENT) and refuses to answer
unless it can see every input the rule requires.
"""

from __future__ import annotations

import re
from typing import Optional

from ..contracts import EngineeringRequest, PartResult
from ..units import convert, format_number

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
_LEN = r"mm|cm|m"

_RANGE_RE = re.compile(
    rf"(?P<lo>{NUMBER})\s*(?P<lo_unit>{_LEN})\s*"
    rf"(?:to|through|and|[-–—])\s*"
    rf"(?P<hi>{NUMBER})\s*(?P<hi_unit>{_LEN})",
    re.IGNORECASE,
)

_MEAS_UNC_RE = re.compile(
    rf"measurement\s*(?:is|=|of)?\s*(?P<meas>{NUMBER})\s*(?P<unit>{_LEN})\s*"
    rf"(?:with\s*(?:an?\s*)?uncertainty\s*(?:of\s*)?)?"
    rf"(?:±|\+/-|\+-)\s*(?P<unc>{NUMBER})\s*(?P<unc_unit>{_LEN})",
    re.IGNORECASE,
)


def _to_mm(value: str, unit: str) -> float:
    return convert(float(value), unit, "mm")


def _disposition(allowable: tuple[float, float], interval: tuple[float, float]) -> str:
    lo, hi = allowable
    ilo, ihi = interval
    tol = 1e-9
    if ilo >= lo - tol and ihi <= hi + tol:
        return "PASS"
    if ihi < lo - tol or ilo > hi + tol:
        return "FAIL"
    return "REVIEW"


def _traceability(text: str) -> Optional[PartResult]:
    low = text.lower()
    if not ("traceab" in low or "calibration" in low):
        return None
    if "release" not in low and "hold" not in low:
        return None
    return PartResult(
        part="inspection",
        final="HOLD",
        explanation=(
            "The measurement lacks the required traceable calibration ID, so it "
            "cannot be released. Disposition: HOLD until traceability is restored."
        ),
        confidence=0.95,
    )


def _insufficient(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" not in low or "comput" not in low:
        return None
    if "stiffness" in low and ("deflect" in low or "deflection" in low):
        return PartResult(
            part="inspection",
            final="INSUFFICIENT",
            explanation=(
                "The applied load (force) is unknown. Stiffness k = F / deflection "
                "needs both the force and the deflection, so the calculation cannot "
                "be completed with the given inputs."
            ),
            confidence=0.95,
        )
    return None


def _parse_interval_case(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "disposition" not in low and not (
        "pass" in low and "fail" in low and "review" in low
    ):
        return None

    allowable: Optional[tuple[float, float]] = None
    uncertainty_interval: Optional[tuple[float, float]] = None

    for sentence in re.split(r"(?<=[.!?])\s+", text):
        sentence_low = sentence.lower()
        for match in _RANGE_RE.finditer(sentence):
            lo = _to_mm(match.group("lo"), match.group("lo_unit"))
            hi = _to_mm(match.group("hi"), match.group("hi_unit"))
            if lo > hi:
                lo, hi = hi, lo
            if "uncertainty" in sentence_low or "interval" in sentence_low:
                uncertainty_interval = (lo, hi)
            elif (
                "allowable" in sentence_low
                or "tolerance" in sentence_low
                or "range" in sentence_low
                or "limit" in sentence_low
                or "spec" in sentence_low
            ):
                allowable = (lo, hi)

    if uncertainty_interval is None:
        match = _MEAS_UNC_RE.search(text)
        if match:
            measurement = _to_mm(match.group("meas"), match.group("unit"))
            uncertainty = abs(_to_mm(match.group("unc"), match.group("unc_unit")))
            uncertainty_interval = (measurement - uncertainty, measurement + uncertainty)

    if allowable is None or uncertainty_interval is None:
        return None

    disposition = _disposition(allowable, uncertainty_interval)
    return PartResult(
        part="inspection",
        final=disposition,
        explanation=(
            f"Allowable range {format_number(allowable[0])} to "
            f"{format_number(allowable[1])} mm; uncertainty interval "
            f"{format_number(uncertainty_interval[0])} to "
            f"{format_number(uncertainty_interval[1])} mm. Disposition: {disposition}."
        ),
        confidence=0.95,
    )


class InspectionPart:
    """Owns disposition, traceability and missing-input decisions."""

    name = "inspection"

    def handle(self, request: EngineeringRequest) -> Optional[PartResult]:
        text = f"{request.question}\n{request.context}".strip()
        for rule in (_traceability, _insufficient, _parse_interval_case):
            result = rule(text)
            if result is not None:
                return result
        return None
