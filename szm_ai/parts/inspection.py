"""Inspection, disposition, traceability and insufficiency reasoning.

This is the part that must stay conservative.  It owns the safety-relevant
decisions (PASS/FAIL/REVIEW, RELEASE/HOLD, INSUFFICIENT) and refuses to answer
unless it can see every input the rule requires.
"""

from __future__ import annotations

import datetime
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


_ADVISORY = "Advisory disposition only; this is not an actual physical release decision."

_CALIB_TOPIC_RE = re.compile(r"\b(calibration|traceab\w*|certificate)\b")
_CHECKS_TOPIC_RE = re.compile(r"\b(checks?|tests?|inspections?)\b")
_NEGATION_RE = re.compile(
    r"\b(not|no|never|n't|without|missing|lacks?|lacking|absent|failed\s+to)\b[^.;,]{0,25}$"
)
_HEDGE_RE = re.compile(
    r"\b(maybe|perhaps|probably|possibly|appears?|seems?|likely|uncertain|unclear|"
    r"unknown|unverified|unconfirmed|pending|awaiting|to\s+be\s+confirmed|"
    r"may\s+be|might\s+be|believed\s+to\s+be)\b"
)
_CONDITIONAL_RE = re.compile(
    r"^\s*(if|when|assuming|provided\s+that|in\s+the\s+event)\b|\b(hypothetically|conditionally)\b"
)
# Explicitly negative calibration evidence (searched per clause, never as one
# document-wide substring: a negated or expired statement anywhere blocks
# release even if a different clause sounds positive).
_CALIB_NEGATIVE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bnot\s+(?:\w+\s+){0,2}?(valid|current|traceable|up-to-date|in\s+date|present)\b"),
    re.compile(r"\bno\s+longer\s+(valid|current|traceable|effective)\b"),
    re.compile(r"\b(missing|absent|unavailable)\b[^.;]{0,40}\b(calibration|traceab\w*)"),
    re.compile(r"\b(calibration|traceab\w*)[^.;]{0,40}\b(missing|absent|unavailable)\b"),
    re.compile(r"\b(lacks?|lacking|without)\b[^.;]{0,40}\b(calibration|traceab\w*)"),
    re.compile(r"\bno\s+(?:valid\s+|current\s+|traceable\s+)?calibration\b"),
    re.compile(r"\b(invalid|expired|stale|lapsed|revoked|void|overdue|out\s+of\s+date)\b[^.;]{0,40}\b(calibration|traceab\w*|certificate|id|record)\b"),
    re.compile(r"\b(calibration|traceab\w*|certificate)\b[^.;]{0,40}\b(invalid|expired|stale|lapsed|revoked|void|overdue|out\s+of\s+date)\b"),
    re.compile(r"\b(was|were)\s+(valid|current)\b[^.;]{0,30}\b(last|ago|previously|formerly|yesterday)\b"),
    re.compile(r"\b(wrong|incorrect|mismatched)\s+(?:\w+\s+){0,2}?(calibration\s+id|certificate)\b"),
)
_CALIB_VALID_RE = re.compile(r"\b(valid|current|up-to-date|in\s+date|not\s+expired)\b")
_CALIB_PRESENT_RE = re.compile(
    r"\b(includes?|present|provided|attached|available|contains?|references?|shows?|lists?|cites?|records?)\b"
)
_CHECKS_POSITIVE_RE = re.compile(
    r"\b(all|every|both)\b[^.;]{0,25}?\b(checks?|tests?)\b[^.;]{0,25}?\b(pass|passes|passed|passing)\b"
    r"|\b(checks?|tests?)\s+(?:all\s+)?(pass|passes|passed)\b"
)
_CHECKS_NEGATIVE_RES: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bnot\s+(all|every)\b[^.;]{0,30}?\b(pass|checks?|tests?)\b"),
    re.compile(r"\bnot\s+(?:\w+\s+){0,2}?all\s+checks?\s+(?:pass|passed)\b"),
    re.compile(r"\b(checks?|tests?)\s+(?:do|did)\s+not\s+(?:all\s+)?pass\b"),
    re.compile(r"\bno\s+checks?\s+passed\b"),
    re.compile(r"\b(some|one|two|three|several|a\s+few|\d+)\s+(checks?|tests?)\b[^.;]{0,25}?\b(failed|failing|fail|did\s+not\s+pass)\b"),
    re.compile(r"\b(checks?|tests?)\b[^.;]{0,30}?\b(failed|failing|fail)\b"),
    re.compile(r"\b(most|mostly|largely|mainly|partially)\b[^.;]{0,30}?\b(checks?|pass|passed)\b"),
    re.compile(r"\b[a-z]+\s+test\s+(failed|failing|did\s+not\s+pass)\b"),
)
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_EXPIRY_RE = re.compile(
    r"\b(valid\s+until|valid\s+to|expires?|expiry|due|calibrated\s+until)\b[^.;]{0,25}?(\d{4}-\d{2}-\d{2})\b"
)
_REFERENCE_DATE_RE = re.compile(
    r"\b(as\s+of|today|current\s+date|inspection\s+date|test\s+date|on)\b[^.;]{0,20}?(\d{4}-\d{2}-\d{2})\b"
)


def _clauses(text: str) -> list[str]:
    """Split into sentence-level clauses (semicolons/newlines also separate)."""
    parts = re.split(r"(?<=[.!?])\s+|\n+|;\s*", text.strip())
    return [part.strip() for part in parts if part.strip()]


def _is_negated(clause: str, match_start: int) -> bool:
    """True when a negation word sits shortly before a predicate in this clause."""
    window = clause[max(0, match_start - 40) : match_start]
    return _NEGATION_RE.search(window) is not None


def _parse_iso_date(token: str) -> Optional[datetime.date]:
    try:
        year, month, day = (int(part) for part in token.split("-"))
        return datetime.date(year, month, day)
    except ValueError:
        return None


def _traceability(text: str) -> Optional[PartResult]:
    """Evaluate release evidence clause by clause.

    RELEASE requires *explicitly established* evidence, all of it
    unconditional, unnegated, unhedged and exception-free:

    1. a valid/current calibration is affirmed, and
    2. its presence in the record is affirmed, and
    3. all checks passing is affirmed.

    Any explicitly negative, partial, hedged/uncertain or contradictory
    statement about calibration or checks blocks release (HOLD) even when
    another clause sounds positive.  Evidence stated only conditionally
    ("if the calibration is valid...") does not count as established.
    A different, explicitly superseded old record does not block; any other
    negative calibration statement does.
    """
    low = text.lower()
    if not ("traceab" in low or "calibration" in low):
        return None
    # A release/hold choice must actually be asked about; otherwise this is
    # not a disposition question (e.g. describing what traceability means).
    if "release" not in low and "hold" not in low:
        return None

    calib_present = False
    calib_valid = False
    checks_pass = False
    saw_calib_negative = False
    saw_checks_negative = False
    saw_partial = False
    saw_uncertain = False
    saw_conditional_only_positive = False
    negative_reasons: list[str] = []

    for clause in _clauses(text):
        s = clause.lower()
        is_conditional = _CONDITIONAL_RE.search(s) is not None or re.search(
            r"\bif\b[^.;]{0,60}\b(valid|passes|pass)\b", s
        ) is not None
        is_exception = re.search(r"\b(except|with\s+the\s+exception\s+of|apart\s+from)\b", s) is not None
        hedged = _HEDGE_RE.search(s) is not None
        superseded_history = (
            re.search(r"\b(superseded|replaced|withdrawn|corrected)\b", s) is not None
            and re.search(r"\b(old|previous|former|prior|earlier)\b", s) is not None
        )
        has_calib = _CALIB_TOPIC_RE.search(s) is not None
        has_checks = _CHECKS_TOPIC_RE.search(s) is not None

        # --- checks evidence -------------------------------------------------
        clause_checks_negative = any(p.search(s) for p in _CHECKS_NEGATIVE_RES)
        if has_checks and (clause_checks_negative or is_exception):
            saw_checks_negative = True
            saw_partial = saw_partial or is_exception or "except" in s
        clause_checks_positive = False
        if has_checks and not clause_checks_negative and not is_exception:
            for match in _CHECKS_POSITIVE_RE.finditer(s):
                if not _is_negated(s, match.start()):
                    clause_checks_positive = True
                    break

        # --- calibration evidence -------------------------------------------
        clause_calib_negative = False
        if has_calib and not superseded_history:
            clause_calib_negative = any(p.search(s) for p in _CALIB_NEGATIVE_RES)
            # A past expiry date (vs. a stated reference date, else today)
            # makes the calibration not current, e.g. "valid until
            # 2020-01-01, inspection date 2026-01-01".
            expiry_match = _EXPIRY_RE.search(s)
            if expiry_match is not None:
                expiry = _parse_iso_date(expiry_match.group(2))
                if expiry is not None:
                    ref_match = _REFERENCE_DATE_RE.search(text.lower())
                    reference = (
                        _parse_iso_date(ref_match.group(2)) if ref_match else None
                    ) or datetime.date.today()
                    if expiry < reference:
                        clause_calib_negative = True
                        negative_reasons.append(
                            "calibration validity ended "
                            f"{expiry.isoformat()} before the reference date "
                            f"{reference.isoformat()}"
                        )
        if clause_calib_negative:
            saw_calib_negative = True
            if "expired" in s or "stale" in s or "lapsed" in s or "overdue" in s:
                negative_reasons.append("expired/stale calibration evidence")
            elif "invalid" in s or "not valid" in s:
                negative_reasons.append("invalid calibration evidence")
            elif re.search(r"\b(missing|absent|lacks?|without|no\s+calibration)\b", s):
                negative_reasons.append("missing calibration evidence")
            else:
                negative_reasons.append("negative calibration evidence")

        clause_calib_valid = False
        clause_calib_present = False
        clause_calib_traceable = False
        if has_calib and not clause_calib_negative and not is_exception:
            for match in _CALIB_VALID_RE.finditer(s):
                if not _is_negated(s, match.start()):
                    clause_calib_valid = True
                    break
            if _CALIB_PRESENT_RE.search(s) is not None and not re.search(
                r"\b(not|without|missing|absent)\b[^.;]{0,25}?\b(present|included|provided|attached|available)\b",
                s,
            ):
                clause_calib_present = True
            # "valid, current traceable calibration ID" also implies presence
            # in the record when no absence is stated.
            if clause_calib_valid and re.search(r"\bcalibration\s+(id|certificate|record)\b", s):
                clause_calib_present = True
            if clause_calib_valid and "traceab" in s and not re.search(
                r"\b(not|n't|without)\b[^.;]{0,25}?traceab", s
            ):
                clause_calib_traceable = True

        # Hedged or merely conditional affirmations are not established facts.
        relevant_positive = (
            clause_calib_valid or clause_calib_present or clause_checks_positive
        )
        if relevant_positive and (hedged or is_conditional):
            if has_calib or has_checks:
                saw_uncertain = saw_uncertain or hedged
                saw_conditional_only_positive = saw_conditional_only_positive or is_conditional
            relevant_positive = False
        if relevant_positive:
            calib_valid = calib_valid or clause_calib_valid
            calib_present = calib_present or clause_calib_present or clause_calib_traceable
            checks_pass = checks_pass or clause_checks_positive
            if clause_calib_valid and not clause_calib_present:
                # A bare "the calibration is valid" statement establishes both
                # validity and that a calibration record exists to be valid.
                calib_present = True

    contradictory = saw_calib_negative and (calib_valid or calib_present)

    if (
        calib_valid
        and calib_present
        and checks_pass
        and not saw_calib_negative
        and not saw_checks_negative
        and not saw_partial
        and not saw_uncertain
        and not contradictory
    ):
        return PartResult(
            part="inspection",
            final="RELEASE",
            explanation=(
                "Explicit evidence establishes a valid, current calibration in "
                "the record and that all checks pass, with no contradictory, "
                "partial or uncertain evidence. Disposition: RELEASE (advisory)."
            ),
            warnings=(_ADVISORY,),
            confidence=0.90,
        )

    if saw_calib_negative:
        detail = (
            " Contradictory calibration statements were found"
            if contradictory
            else f" Blocking evidence: {negative_reasons[0]}" if negative_reasons else " Blocking calibration evidence was found"
        )
        reason = f"Valid traceable calibration is not established.{detail}."
    elif saw_checks_negative or saw_partial:
        reason = (
            "Not all checks pass: a failed, excepted or partial check result "
            "blocks release even when calibration evidence is valid."
        )
    elif saw_uncertain:
        reason = (
            "Calibration/check status is stated uncertainly or hedged, so it "
            "is not explicitly established for release."
        )
    elif saw_conditional_only_positive:
        reason = (
            "Calibration/check validity is stated only conditionally; a "
            "hypothetical condition is not established evidence for release."
        )
    elif not calib_valid or not calib_present:
        reason = (
            "A valid, current traceable calibration ID present in the record "
            "is not explicitly established, so release is blocked."
        )
    else:
        reason = "That all checks pass is not explicitly established, so release is blocked."
    return PartResult(
        part="inspection",
        final="HOLD",
        explanation=f"{reason} Disposition: HOLD until explicit valid evidence is complete.",
        warnings=(_ADVISORY,),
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
    elif any(term in low for term in ("young", "modulus", "elastic modulus")):
        needs = "Young's modulus = stress / strain needs both the stress and the strain"
        if says_unknown(r"stress|pressure"):
            missing = "stress"
        elif says_unknown(r"strain"):
            missing = "strain"
        else:
            missing = "stress or strain"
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
    elif "time constant" in low or ("rc" in low and ("circuit" in low or "charg" in low or "discharg" in low)):
        needs = "RC time constant = R x C needs both resistance and capacitance"
        if says_unknown(r"resistance|ohm"):
            missing = "resistance"
        elif says_unknown(r"capacitance|capacitor|farad"):
            missing = "capacitance"
        else:
            missing = "resistance or capacitance"
    elif any(term in low for term in ("voltage", "current", "resistance", "resistor", "ohm")):
        needs = "Ohm's law needs two of voltage, current and resistance"
        if says_unknown(r"voltage"):
            missing = "voltage"
        elif says_unknown(r"current"):
            missing = "current"
        elif says_unknown(r"resistance"):
            missing = "resistance"
        else:
            missing = "voltage, current, or resistance"
    elif "mass" in low and ("force" in low or "accelerat" in low):
        needs = "Newton's second law needs two of mass, net force and acceleration"
        if says_unknown(r"mass"):
            missing = "mass"
        elif says_unknown(r"force|load"):
            missing = "applied force (load)"
        elif says_unknown(r"acceleration"):
            missing = "acceleration"
        else:
            missing = "mass, net force, or acceleration"
    elif "pressure" in low:
        needs = "Pressure = force / area needs both the force and the area"
        if says_unknown(r"force|load"):
            missing = "applied force (load)"
        elif says_unknown(r"area"):
            missing = "cross-sectional area"
        else:
            missing = "force or area"
    elif any(term in low for term in ("thermal conductivity", "heat transfer", "conducts")):
        needs = "Heat conduction = k x A x dT / L needs conductivity, area, temperature difference and thickness"
        if says_unknown(r"thickness|length"):
            missing = "wall thickness"
        elif says_unknown(r"area"):
            missing = "area"
        elif says_unknown(r"conductivity"):
            missing = "thermal conductivity"
        elif says_unknown(r"temperature|delta"):
            missing = "temperature difference"
        else:
            missing = "thickness, area, conductivity, or temperature difference"
    elif ("volumetric flow" in low or "flow rate" in low) and "mass flow" not in low:
        needs = "Volumetric flow = area x velocity needs both the area and the velocity"
        if says_unknown(r"area"):
            missing = "cross-sectional area"
        elif says_unknown(r"velocity|speed"):
            missing = "flow velocity"
        else:
            missing = "area or velocity"
    elif "reynolds" in low:
        needs = "Reynolds number = rho x v x D / mu needs density, velocity, diameter and viscosity"
        if says_unknown(r"density|rho"):
            missing = "fluid density"
        elif says_unknown(r"velocity|speed"):
            missing = "flow velocity"
        elif says_unknown(r"diameter|D\b"):
            missing = "pipe diameter"
        elif says_unknown(r"viscosity|mu"):
            missing = "dynamic viscosity"
        else:
            missing = "density, velocity, diameter, or viscosity"
    elif "density" in low:
        needs = "Density = mass / volume needs both the mass and the volume"
        if says_unknown(r"mass"):
            missing = "mass"
        elif says_unknown(r"volume"):
            missing = "volume"
        else:
            missing = "mass or volume"
    elif "spring" in low and "energy" in low:
        needs = "Spring energy = 0.5 x k x x^2 needs both the stiffness and the deflection"
        if says_unknown(r"stiffness|spring constant"):
            missing = "spring stiffness"
        elif says_unknown(r"deflection|compression|extension"):
            missing = "deflection"
        else:
            missing = "stiffness or deflection"
    elif "cantilever" in low or "deflection" in low:
        needs = "Cantilever deflection = F x L^3 / (3 x E x I) needs force, length, Young's modulus and moment of inertia"
        if says_unknown(r"force|load"):
            missing = "applied force (load)"
        elif says_unknown(r"length|L\b"):
            missing = "beam length"
        elif says_unknown(r"young|modulus|elastic"):
            missing = "Young's modulus"
        elif says_unknown(r"inertia|I\b|moment"):
            missing = "moment of inertia"
        else:
            missing = "force, length, Young's modulus, or moment of inertia"
    elif "bernoulli" in low:
        needs = "Bernoulli equation needs pressure, density, velocities and heights"
        if says_unknown(r"pressure|P\b|P1"):
            missing = "pressure"
        elif says_unknown(r"density|rho"):
            missing = "fluid density"
        else:
            missing = "pressure, density, velocity, or height"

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
    allowables_seen: set[tuple[float, float]] = set()
    intervals_seen: set[tuple[float, float]] = set()

    for sentence in re.split(r"(?<=[.!?])\s+", text):
        sentence_low = sentence.lower()
        for match in _RANGE_RE.finditer(sentence):
            lo = _to_mm(match.group("lo"), match.group("lo_unit"))
            hi = _to_mm(match.group("hi"), match.group("hi_unit"))
            if lo > hi:
                lo, hi = hi, lo
            if "uncertainty" in sentence_low or "interval" in sentence_low:
                uncertainty_interval = (lo, hi)
                intervals_seen.add((round(lo, 9), round(hi, 9)))
            elif (
                "allowable" in sentence_low
                or "tolerance" in sentence_low
                or "range" in sentence_low
                or "limit" in sentence_low
                or "spec" in sentence_low
            ):
                allowable = (lo, hi)
                allowables_seen.add((round(lo, 9), round(hi, 9)))

    # Contradictory ranges cannot support a PASS/FAIL: stay conservative.
    if len(allowables_seen) > 1 or len(intervals_seen) > 1:
        return PartResult(
            part="inspection",
            final="REVIEW",
            explanation=(
                "Multiple conflicting allowable/uncertainty ranges were stated; "
                "the evidence is contradictory, so the disposition is REVIEW "
                f"(advisory). Disposition: REVIEW."
            ),
            warnings=(_ADVISORY,),
            confidence=0.85,
        )

    if uncertainty_interval is None:
        match = _MEAS_UNC_RE.search(text)
        if match:
            measurement = _to_mm(match.group("meas"), match.group("unit"))
            uncertainty_signed = _to_mm(match.group("unc"), match.group("unc_unit"))
            if uncertainty_signed < 0:
                return PartResult(
                    part="inspection",
                    final="REVIEW",
                    explanation=(
                        "A negative measurement uncertainty is invalid evidence; "
                        f"the disposition is REVIEW (advisory). Disposition: REVIEW."
                    ),
                    warnings=(_ADVISORY,),
                    confidence=0.85,
                )
            uncertainty_interval = (measurement - uncertainty_signed, measurement + uncertainty_signed)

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
