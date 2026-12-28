"""Run with python3 -m forge_integration.design_demo [--json]."""
import argparse
import json

from .client import ForgeIntelligenceClient
from .contract import ComponentRef, ProjectContext

PLATE = ("Aluminum plate 100 mm × 60 mm × 10 mm. Four 9 mm through-holes. "
         "Centered pattern 80 mm × 40 mm. Four nominal 8 mm cylindrical bolt shanks. ")
TASKS = {
    "A": "Only enlarge holes to at most 10 mm. Reduce plate mass by at least 5%.",
    "B": "Reduce mass by 1%. Only enlarge holes to at most 10 mm.",
    "C": "Reduce mass by 5%. Keep holes fixed. Only change thickness.",
    "D": "Change one hole to 7 mm. Check nominal fit.",
    "E": ("Do not change thickness. Everything fixed except hole diameter. Maximum diameter 1 cm. "
          "Reduce mass by 2%. Correction: target 0.75%."),
}


def demo():
    client = ForgeIntelligenceClient()
    project = ProjectContext("reference", 7)
    return {
        key: client.analyze_design(project, ComponentRef("mount"), task,
                                   context=PLATE, base_revision=project.revision)
        for key, task in TASKS.items()
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    if parser.parse_args().json:
        print(json.dumps(demo(), indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(PLATE)
        for key, response in demo().items():
            core = response["detail"]["core"]
            plan = core["analysis"]
            print(f"\n{key}  {TASKS[key]}\n{core['final']}  {core['explanation']}")
            print(*core["warnings"])
            print(" → ".join(plan["dependencies"]))
            print(f"{len(plan['verification'])} checks, Forge {response['status']}, "
                  f"mutation allowed = {response['may_mutate_project']}")
