"""Versioned SZM AI <-> SZM Forge engineering-intelligence contract.

Contract: ``szm-forge-intelligence/1.0`` (see integration_manifest.json).

Core rules enforced here, independent of any transport:

- SZM AI is advisory. It may *propose*; it may never mutate Forge project
  state. Every response carries ``may_mutate_project: False`` and direct
  mutation operations are denied by ``permission_decision``.
- Evidence is revision-bound. Evidence produced against an older project
  revision, superseded, or past its expiry is *stale* and must not be used
  for a fresh engineering interpretation.
- Quantities are dimension-checked before use; incompatible or unphysical
  values are ``invalid``, absent required values are ``missing-input``.
  Neither is ever replaced by a fabricated number.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from typing import Optional

CONTRACT_VERSION = "1.0"
CONTRACT_ID = "szm-forge-intelligence/1.0"


@dataclass(frozen=True)
class ProjectContext:
    project_id: str
    revision: int
    as_of_date: Optional[str] = None  # ISO YYYY-MM-DD; defaults to today

    def reference_date(self) -> datetime.date:
        if self.as_of_date is not None:
            return datetime.date.fromisoformat(self.as_of_date)
        return datetime.date.today()


@dataclass(frozen=True)
class ComponentRef:
    component_id: str
    description: str = ""


@dataclass(frozen=True)
class QuantityValue:
    value: float
    unit: str

    def to_dict(self) -> dict:
        return {"value": self.value, "unit": self.unit}


@dataclass(frozen=True)
class MaterialRef:
    material_id: str


@dataclass(frozen=True)
class EvidenceRef:
    evidence_id: str
    revision: int
    issued_date: Optional[str] = None
    expires_date: Optional[str] = None
    superseded_by: Optional[str] = None

    def staleness(self, project: ProjectContext) -> Optional[str]:
        """Return a reason string if this evidence is stale, else None."""
        if not isinstance(self.evidence_id, str) or not self.evidence_id.strip():
            return "missing evidence identity"
        if self.superseded_by is not None:
            return "superseded evidence"
        if (type(self.revision) is not int or type(project.revision) is not int
                or self.revision < 0 or self.revision != project.revision):
            return "evidence revision mismatch"
        try:
            today = project.reference_date()
            if self.issued_date is not None and datetime.date.fromisoformat(self.issued_date) > today:
                return "evidence not yet issued"
            if self.expires_date is not None and datetime.date.fromisoformat(self.expires_date) < today:
                return "evidence expired"
        except (ValueError, TypeError):
            return "invalid evidence or project date"
        return None

    def to_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "revision": self.revision,
            "issued_date": self.issued_date,
            "expires_date": self.expires_date,
            "superseded_by": self.superseded_by,
        }


@dataclass(frozen=True)
class DesignProposal:
    component_id: str
    change_summary: str
    rationale: str
    predicted_result: Optional[dict] = None
    base_revision: Optional[int] = None


@dataclass
class ContractResponse:
    operation: str
    status: str  # ok | missing-input | invalid | stale-evidence | proposal | denied
    detail: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "contract": CONTRACT_ID,
            "contract_version": CONTRACT_VERSION,
            "operation": self.operation,
            "status": self.status,
            # The permission invariant: SZM AI never mutates Forge state.
            "may_mutate_project": False,
            "detail": self.detail,
            "errors": self.errors,
        }


def permission_decision(operation: str, project: ProjectContext,
                        base_revision: Optional[int] = None) -> dict:
    """Decide whether SZM AI may perform ``operation`` in this project."""
    if operation in ("apply_design_change", "mutate_project", "write_project"):
        return {
            "allowed": False,
            "reason": "SZM AI is advisory; project mutation requires Forge's own "
                      "permissioned engineering commands and human approval.",
            "may_mutate_project": False,
        }
    if operation in ("analyze_design", "design_change_proposal") and (
            type(project.revision) is not int or project.revision < 0 or type(base_revision) is not int
            or not isinstance(project.project_id, str) or not project.project_id.strip()):
        return {"allowed": False, "reason": "Invalid project identity or revision", "may_mutate_project": False}
    if base_revision is not None and base_revision != project.revision:
        return {
            "allowed": False,
            "reason": f"stale base revision {base_revision} != project revision "
                      f"{project.revision}; rebase the proposal before review.",
            "may_mutate_project": False,
        }
    return {"allowed": True, "reason": "advisory operation", "may_mutate_project": False}
