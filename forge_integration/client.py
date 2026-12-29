"""Reference client: SZM Forge requests -> SZM AI deterministic core.

This is an in-process reference implementation of contract 1.0. A real
Forge integration would call the same operations over SzmAI's structured
answer (see docs/DESKTOP_INTEGRATION_INTERFACE.md for the transport
pattern) and apply proposals through Forge's permissioned commands.
SZM Forge itself is not modified by this package.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
import hashlib
import math
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from szm_ai import SzmAI  # noqa: E402
from szm_ai.units import convert, format_number  # noqa: E402

from .contract import (  # noqa: E402
    ComponentRef,
    ContractResponse,
    DesignProposal,
    EvidenceRef,
    MaterialRef,
    ProjectContext,
    QuantityValue,
    permission_decision,
)
from .materials import MATERIALS, MATERIAL_SOURCE  # noqa: E402


def _literal(value: float) -> str:
    """Plain, round-trip decimal for the controlled grammar, even for tiny inputs."""
    text = format(Decimal(str(value)), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _fmt(value: float, unit: str) -> str:
    return f"{format_number(value)} {unit}".strip()


class ForgeIntelligenceClient:
    def __init__(self, system: Optional[SzmAI] = None) -> None:
        self.system = system or SzmAI()

    # -- validation helpers ----------------------------------------------------
    @staticmethod
    def _quantity(
        name: str,
        quantity: Optional[QuantityValue],
        canonical_unit: str,
        *,
        positive: bool = False,
        nonnegative: bool = False,
    ) -> tuple[Optional[float], Optional[str]]:
        """Return (value in canonical unit, None) or (None, error)."""
        if quantity is None:
            return None, f"missing:{name}"
        try:
            value = convert(float(quantity.value), quantity.unit, canonical_unit)
        except (ValueError, TypeError, OverflowError) as exc:
            return None, f"invalid:{name}: {exc}"
        if not math.isfinite(value) or isinstance(quantity.value, bool):
            return None, f"invalid:{name}: expected a finite quantity"
        if positive and value <= 0:
            return None, f"invalid:{name}: must be positive, got {value}"
        if nonnegative and value < 0:
            return None, f"invalid:{name}: must be nonnegative, got {value}"
        return value, None

    @staticmethod
    def _classify(errors: list[str]) -> ContractResponse:
        missing = [e for e in errors if e.startswith("missing:")]
        status = "missing-input" if missing else "invalid"
        return ContractResponse(
            operation="",
            status=status,
            errors=errors,
            detail={"missing_inputs": [e.split(":", 1)[1] for e in missing]},
        )

    def _ask(self, operation: str, prompt: str) -> ContractResponse:
        result = self.system.structured_answer(prompt)
        if result["final"] is None or result["final"] == "INSUFFICIENT":
            return ContractResponse(
                operation=operation,
                status="missing-input",
                detail={"core": result},
                errors=result["missing_inputs"] or ["core-could-not-establish-inputs"],
            )
        return ContractResponse(operation=operation, status="ok", detail={"core": result})

    # -- operations ------------------------------------------------------------
    def fastener_question(
        self,
        project: ProjectContext,
        component: ComponentRef,
        preload: Optional[QuantityValue] = None,
        diameter: Optional[QuantityValue] = None,
    ) -> dict:
        """Axial (preload) stress of a fastener shank from preload + diameter."""
        errors: list[str] = []
        force_n, err = self._quantity("preload", preload, "N", nonnegative=True)
        if err: errors.append(err)
        diameter_mm, err = self._quantity("diameter", diameter, "mm", positive=True)
        if err: errors.append(err)
        if errors:
            resp = self._classify(errors); resp.operation = "fastener_question"
            return resp.to_dict()
        area_mm2 = math.pi * diameter_mm * diameter_mm / 4.0
        if not math.isfinite(area_mm2) or area_mm2 <= 0:
            return ContractResponse("fastener_question", "invalid", errors=["Unrepresentable area"]).to_dict()
        prompt = (
            f"A {_literal(force_n)} N axial load acts on a {_literal(area_mm2)} "
            "mm^2 cross-section. What is the axial stress in MPa?"
        )
        resp = self._ask("fastener_question", prompt)
        resp.detail.update({
            "project_id": project.project_id,
            "project_revision": project.revision,
            "component_id": component.component_id,
            "inputs": {"preload_N": force_n, "diameter_mm": diameter_mm,
                       "shank_area_mm2": area_mm2},
        })
        return resp.to_dict()

    def gearbox_calculation(
        self,
        project: ProjectContext,
        component: ComponentRef,
        *,
        gear_ratio: Optional[float] = None,
        input_speed: Optional[QuantityValue] = None,
        input_torque: Optional[QuantityValue] = None,
    ) -> dict:
        """Ideal gearbox output speed (from input speed) or torque."""
        errors: list[str] = []
        if gear_ratio is None:
            errors.append("missing:gear_ratio")
        elif isinstance(gear_ratio, bool) or not math.isfinite(gear_ratio) or gear_ratio <= 0:
            errors.append(f"invalid:gear_ratio: must be positive, got {gear_ratio}")
        speed_rpm, err = self._quantity("input_speed", input_speed, "rpm", nonnegative=True) \
            if input_speed is not None else (None, None)
        torque_nm, err2 = self._quantity("input_torque", input_torque, "N.m", nonnegative=True) \
            if input_torque is not None else (None, None)
        if input_speed is None and input_torque is None:
            errors.append("missing:input_speed-or-input_torque")
        if err: errors.append(err)
        if err2: errors.append(err2)
        if errors:
            resp = self._classify(errors); resp.operation = "gearbox_calculation"
            return resp.to_dict()
        if speed_rpm is not None:
            prompt = (
                f"A gearbox has gear ratio {_literal(gear_ratio)}:1. "
                f"Input speed is {_literal(speed_rpm)} rpm. "
                "What is the output speed in rpm?"
            )
        else:
            prompt = (
                f"A gearbox has gear ratio {_literal(gear_ratio)}:1. "
                f"Input torque is {_literal(torque_nm)} N.m. "
                "What is the output torque in N.m?"
            )
        resp = self._ask("gearbox_calculation", prompt)
        resp.detail.update({"project_id": project.project_id,
                            "component_id": component.component_id})
        return resp.to_dict()

    def material_property_request(
        self,
        project: ProjectContext,
        material: MaterialRef,
        property_name: str,
    ) -> dict:
        operation = "material_property_request"
        props = MATERIALS.get(material.material_id)
        if props is None:
            return ContractResponse(
                operation=operation, status="invalid",
                errors=[f"unknown material_id:{material.material_id}"],
                detail={"known_materials": sorted(MATERIALS)},
            ).to_dict()
        if property_name not in props:
            return ContractResponse(
                operation=operation, status="missing-input",
                errors=[f"missing:property:{property_name}"],
                detail={"available_properties": sorted(props),
                        "missing_inputs": [property_name]},
            ).to_dict()
        value, unit, note = props[property_name]
        return ContractResponse(
            operation=operation, status="ok",
            detail={
                "material_id": material.material_id,
                "property": property_name,
                "value": _fmt(value, unit),
                "value_number": value,
                "unit": unit,
                "note": note,
                "evidence": {"source": MATERIAL_SOURCE},
                "project_revision": project.revision,
            },
        ).to_dict()

    def validate_evidence(self, project: ProjectContext, evidence: EvidenceRef) -> dict:
        reason = evidence.staleness(project)
        return {
            "evidence_id": evidence.evidence_id,
            "project_revision": project.revision,
            "usable": reason is None,
            "stale_reason": reason,
        }

    def interpret_thermal_result(
        self,
        project: ProjectContext,
        component: ComponentRef,
        evidence: EvidenceRef,
        *,
        power: Optional[QuantityValue] = None,
        thermal_resistance: Optional[QuantityValue] = None,
        limit_rise: Optional[QuantityValue] = None,
    ) -> dict:
        operation = "interpret_thermal_result"
        stale_reason = evidence.staleness(project)
        if stale_reason is not None:
            return ContractResponse(
                operation=operation, status="stale-evidence",
                errors=[stale_reason],
                detail={"evidence": evidence.to_dict(),
                        "validation": self.validate_evidence(project, evidence)},
            ).to_dict()
        errors: list[str] = []
        power_w, err = self._quantity("power", power, "W", nonnegative=True)
        if err: errors.append(err)
        rth, err = self._quantity("thermal_resistance", thermal_resistance, "K/W", positive=True)
        if err: errors.append(err)
        limit_k = None
        if limit_rise is not None:
            limit_k, err = self._quantity("limit_rise", limit_rise, "K", positive=True)
            if err: errors.append(err)
        if errors:
            resp = self._classify(errors); resp.operation = operation
            return resp.to_dict()
        prompt = (
            f"A component dissipates {_literal(power_w)} W through a thermal "
            f"resistance of {_literal(rth)} K/W. What is the temperature rise in K?"
        )
        resp = self._ask(operation, prompt)
        if resp.status == "ok":
            rise = resp.detail["core"]["calculations"][0]["result"]
            if not math.isfinite(rise):
                return ContractResponse(operation, "invalid", errors=["Temperature rise overflow"]).to_dict()
            with localcontext() as ctx:
                ctx.prec = 50
                exact_rise = Decimal(str(power_w))*Decimal(str(rth))
            if float(exact_rise) == 0 and exact_rise:
                return ContractResponse(operation, "invalid", errors=["Temperature rise underflow"]).to_dict()
            interpretation = (
                f"Temperature rise {_literal(exact_rise)} K above ambient "
                f"(advisory; ambient and limits are Forge-side inputs)."
            )
            if limit_k is not None:
                verdict = "within" if exact_rise <= Decimal(str(limit_k)) else "above"
                interpretation += (
                    f" Rise is {verdict} the supplied {_literal(limit_k)} K limit."
                )
            resp.detail.update({
                "component_id": component.component_id,
                "evidence": evidence.to_dict(),
                "interpretation": interpretation,
                "temperature_rise": _literal(exact_rise)+" K",
            })
        return resp.to_dict()

    def analyze_design(
        self,
        project: ProjectContext,
        component: ComponentRef,
        question: str,
        *,
        base_revision: int,
        context: str = "",
        evidence: Optional[EvidenceRef] = None,
        manufacturing: Optional[dict] = None,
    ) -> dict:
        """Route through the normal assistant and preserve the 1.0 approval boundary."""
        operation = "analyze_design"
        if (not all(isinstance(k, str) and k.strip() for k in (project.project_id, component.component_id))
                or type(project.revision) is not int or type(base_revision) is not int
                or min(project.revision, base_revision) < 0):
            return ContractResponse(operation, "invalid", errors=["Invalid identity or revision"]).to_dict()
        permission = permission_decision(operation, project, base_revision)
        if not permission["allowed"]:
            return ContractResponse(operation, "denied", errors=[permission["reason"]]).to_dict()
        if evidence is not None:
            stale = evidence.staleness(project)
            if stale or evidence.revision != base_revision:
                return ContractResponse(operation, "stale-evidence",
                                        errors=[stale or "Evidence revision mismatch"]).to_dict()
        metadata = {"project_id": project.project_id, "revision": base_revision}
        if manufacturing is not None:
            metadata["manufacturing"] = manufacturing
        core = self.system.structured_answer(question, context=context, metadata=metadata)
        plan = core.get("analysis")
        if not plan or core["model_participated"] or core["part"] != "engineering":
            return ContractResponse(operation, "invalid",
                                    errors=["No deterministic design analysis"]).to_dict()
        detail = dict(project_id=project.project_id, component_id=component.component_id,
                      base_revision=base_revision, project_revision=project.revision, core=core)
        if evidence:
            detail["evidence"] = evidence.to_dict()
        decision = plan["status"]
        requirements = plan["requirements"]
        if (requirements["project_id"] != project.project_id
                or requirements["revision"] != base_revision or type(requirements["revision"]) is not int):
            return ContractResponse(operation, "invalid", errors=["Result identity mismatch"]).to_dict()
        study = plan.get("study")
        eligible = (decision == "feasible" and bool(plan["verification"])
                    and all(check["passed"] for check in plan["verification"])
                    and all(row["satisfied"] for row in plan["constraints"]))
        if manufacturing is not None and not study and decision == "feasible":
            eligible = False
        if study:
            eligible = eligible and study["selected"] is not None and (
                study["selected"] == study["best_guaranteed"] if study["bounded"]
                else study["selected"] == study["best_nominal"] or study["continuous"] is not None)
        if decision == "feasible" and not eligible:
            return ContractResponse(operation, "invalid", errors=["Unverified engineering decision"]).to_dict()
        # Contract 1.0 retains 'ok' for completed proofs. Always surface the engineering decision.
        detail.update(engineering_status=decision, feasible=eligible, approved=False)
        flags = dict(engineering_status=decision, feasible=eligible, approved=False, requires_forge_approval=True)
        if eligible and plan["changes"]:
            detail["engineering_proposal"] = dict(
                schema="szm-engineering-proposal/1.0", project_id=project.project_id,
                component_id=component.component_id, base_revision=base_revision,
                original=requirements["inputs"], proposed=plan["changes"],
                manufacturing=requirements["manufacturing"], assumptions=core["applicability"],
                predicted=plan["predictions"], alternatives=plan["alternatives"],
                study=study, constraints=plan["constraints"], verification=plan["verification"],
                evidence=detail.get("evidence"), source_references=plan["evidence_references"],
                limitations=core["warnings"], further_checks=plan["additional_verification"],
                approved=False, may_mutate_project=False)
            summary = ", ".join(
                f"{row['parameter']} = {row['proposed']} {row['unit']}" for row in plan["changes"])
            reply = self.design_change_proposal(project, DesignProposal(
                component.component_id, summary, core["explanation"], plan["predictions"], base_revision))
            reply["detail"].update(detail)
            return {**reply, **flags}
        status = {"feasible": "ok", "proven_infeasible": "ok",
                  "insufficient_information": "missing-input"}.get(decision, "invalid")
        errors = [] if status == "ok" else [core["explanation"]]
        return {**ContractResponse(operation, status, detail, errors).to_dict(), **flags}

    def design_change_proposal(
        self,
        project: ProjectContext,
        proposal: DesignProposal,
    ) -> dict:
        operation = "design_change_proposal"
        permission = permission_decision(operation, project, proposal.base_revision)
        if not isinstance(proposal.component_id, str) or not proposal.component_id.strip():
            permission = {"allowed": False, "reason": "Invalid component identity", "may_mutate_project": False}
        proposal_id = hashlib.sha256(
            f"{proposal.component_id}|{proposal.change_summary}|{project.project_id}|{proposal.base_revision}"
            .encode("utf-8")
        ).hexdigest()[:12]
        return {
            "contract": "szm-forge-intelligence/1.0",
            "contract_version": "1.0",
            "operation": operation,
            "status": "proposal" if permission["allowed"] else "denied",
            "may_mutate_project": False,
            "requires_forge_approval": True,
            "permission": permission,
            "detail": {
                "proposal_id": proposal_id,
                "component_id": proposal.component_id,
                "change_summary": proposal.change_summary,
                "rationale": proposal.rationale,
                "predicted_result": proposal.predicted_result,
                "base_revision": proposal.base_revision,
                "project_revision": project.revision,
            },
            "errors": [] if permission["allowed"] else [permission["reason"]],
        }

    def request_mutation(self, project: ProjectContext, operation: str) -> dict:
        """Direct mutation requests are always denied (advisory boundary)."""
        permission = permission_decision(operation, project)
        return {
            "contract": "szm-forge-intelligence/1.0",
            "contract_version": "1.0",
            "operation": operation,
            "status": "denied",
            "may_mutate_project": False,
            "permission": permission,
            "detail": {},
            "errors": [permission["reason"]],
        }
