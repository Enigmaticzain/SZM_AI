"""Run the eight Forge integration demonstrations from fixtures/.

    python3 -m forge_integration.examples

Demonstrates: fastener question, gearbox calculation, material property,
thermal interpretation, stale-evidence rejection, design-change proposal,
missing-input response, and mathematically invalid request.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from forge_integration.client import ForgeIntelligenceClient  # noqa: E402
from forge_integration.contract import (  # noqa: E402
    ComponentRef,
    DesignProposal,
    EvidenceRef,
    MaterialRef,
    ProjectContext,
    QuantityValue,
)


def _project(doc: dict) -> ProjectContext:
    return ProjectContext(**doc["project"])


def _q(doc: dict, key: str) -> QuantityValue | None:
    raw = doc.get(key)
    return QuantityValue(raw["value"], raw["unit"]) if raw else None


def run_fixture(client: ForgeIntelligenceClient, doc: dict) -> dict:
    op = doc["operation"]
    project = _project(doc)
    if op == "fastener_question":
        return client.fastener_question(
            project, ComponentRef(**doc["component"]),
            preload=_q(doc, "preload_N"), diameter=_q(doc, "diameter_mm"))
    if op == "gearbox_calculation":
        return client.gearbox_calculation(
            project, ComponentRef(**doc["component"]),
            gear_ratio=doc.get("gear_ratio"),
            input_speed=_q(doc, "input_speed_rpm"),
            input_torque=_q(doc, "input_torque_Nm"))
    if op == "material_property_request":
        return client.material_property_request(
            project, MaterialRef(doc["material_id"]), doc["property"])
    if op == "interpret_thermal_result":
        return client.interpret_thermal_result(
            project, ComponentRef(**doc["component"]), EvidenceRef(**doc["evidence"]),
            power=_q(doc, "power_W"),
            thermal_resistance=_q(doc, "thermal_resistance_K_per_W"),
            limit_rise=_q(doc, "limit_rise_K"))
    if op == "design_change_proposal":
        return client.design_change_proposal(
            project,
            DesignProposal(
                component_id=doc["component_id"],
                change_summary=doc["change_summary"],
                rationale=doc["rationale"],
                base_revision=doc.get("base_revision")))
    raise ValueError(f"unknown fixture operation {op!r}")


def run_all() -> list[dict]:
    client = ForgeIntelligenceClient()
    fixtures = sorted(Path(__file__).resolve().parent.glob("fixtures/*.json"))
    return [
        run_fixture(client, json.loads(path.read_text(encoding="utf-8")))
        for path in fixtures
    ]


def main() -> int:
    for response in run_all():
        print(json.dumps(response, indent=2, ensure_ascii=False))
        print("-" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
