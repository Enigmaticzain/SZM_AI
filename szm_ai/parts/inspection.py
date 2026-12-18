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
    # Negative evidence always wins: missing, expired or invalid calibration
    # evidence blocks release even if the rest of the record looks complete.
    if re.search(
        r"\b(missing|lacks?|lacking|absent|expired|invalid|stale|uncalibrated|"
        r"without\s+(?:a\s+)?(?:required\s+)?(?:traceable\s+)?calibration)\b",
        low,
    ):
        if "expired" in low or "stale" in low:
            reason = "Expired or stale calibration is not valid traceable evidence for release."
        elif "invalid" in low:
            reason = "Invalid calibration evidence is not acceptable for release."
        else:
            reason = (
                "The mandatory traceable calibration ID is missing, so release is blocked."
            )
        return PartResult(
            part="inspection",
            final="HOLD",
            explanation=f"{reason} Disposition: HOLD until traceability is restored.",
            confidence=0.95,
        )
    positive = re.search(r"\b(valid|current|up-to-date)\b", low) is not None and re.search(
        r"\b(includes?|present|provided|attached|available|contains?)\b", low
    ) is not None
    checks_pass = "checks pass" in low or "checks all pass" in low or "all checks pass" in low
    if positive and checks_pass:
        return PartResult(
            part="inspection",
            final="RELEASE",
            explanation=(
                "A valid, current traceable calibration ID is present and all checks "
                "pass. Disposition: RELEASE."
            ),
            confidence=0.90,
        )
    return PartResult(
        part="inspection",
        final="HOLD",
        explanation=(
            "Traceability is not demonstrated as valid and current in the record, "
            "so release is blocked. Disposition: HOLD."
        ),
        confidence=0.85,
    )


def _insufficient(text: str) -> Optional[PartResult]:
    low = text.lower()
    if "unknown" not in low:
        return None
    if not any(cue in low for cue in ("comput", "calculat", "determin", "can the", "can ")):
        return None

    missing: Optional[str] = None
    needs = ""

    def says_unknown(subject: str) -> bool:
        return (
            re.search(
                rf"(?:unknown|missing)\s+(?:[a-z0-9.\-]+\s+){{0,3}}(?:{subject})\b",
                low,
            )
            is not None
            or re.search(
                rf"\b(?:{subject})\s+(?:is|are|remains?)\s+(?:unknown|missing)\b",
                low,
            )
            is not None
        )

    if "stiffness" in low or "spring constant" in low:
        needs = "Stiffness needs both the force and the deflection"
        if says_unknown(r"deflect\w*|extension|compression"):
            missing = "deflection"
        else:
            missing = "applied force (load)"
    elif "shaft power" in low or (
        "torque" in low and ("angular speed" in low or "speed" in low or "shaft power" in low)
    ):
        needs = "Shaft power = torque x angular speed needs both torque and angular speed"
        if says_unknown(r"torque"):
            missing = "torque"
        elif says_unknown(r"angular\s+speed|speed|rpm|rad/s"):
            missing = "angular speed"
        else:
            missing = "torque or angular speed"
    elif "stress" in low:
        needs = "Axial stress = force / area needs both the force and the cross-sectional area"
        if says_unknown(r"area"):
            missing = "cross-sectional area"
        elif says_unknown(r"force|load"):
            missing = "applied force (load)"
        else:
            missing = "cross-sectional area or applied force (load)"
    elif "energy" in low and ("power" in low or "time" in low or "duration" in low or "watt" in low):
        needs = "Energy = power x time needs both the power and the time"
        if says_unknown(r"time|duration"):
            missing = "time duration"
        elif says_unknown(r"power"):
            missing = "power"
        else:
            missing = "power or time"

    if missing is None:
        return None
    return PartResult(
        part="inspection",
        final="INSUFFICIENT",
        explanation=(
            f"The {missing} is unknown. {needs}, so the calculation cannot be "
            "completed with the given inputs."
        ),
        confidence=0.95,
    )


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
