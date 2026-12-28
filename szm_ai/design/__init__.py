"""Optional multi-step path inside EngineeringPart, before single-rule dispatch."""
from .circuits import electrical, fit, gears, shaft, thermal
from .graph import Conflict, Inconclusive, Missing, Graph
from .model import Analysis
from .plate import plate
from .requirements import Requirements, family, parse

MODELS = {"plate": plate, "fit": fit, "dc": electrical, "gear": gears, "shaft": shaft, "thermal": thermal}


def analyze(request):
    key = family(request.context + " " + request.question)
    if not key:
        return None
    req = Requirements(request.metadata.get("project_id"), request.metadata.get("revision"), key, key)
    a = Analysis(req)
    try:
        parse(req, request.context, request.question)
        for name, q in req.known.items():
            if q.value < 0 or (q.value == 0 and name not in {
                "offset", "target", "clearance", "limit", "power", "current", "voltage", "weight_limit"
            }):
                raise ValueError(f"{name} outside physical domain")
        a.graph = Graph(req.known)
        return MODELS[key](a)
    except Missing as exc:
        req.missing.extend(exc.names)
        return a.result("insufficient_information", str(exc))
    except Conflict as exc:
        return a.result("conflicting_requirements", str(exc))
    except Inconclusive as exc:
        return a.result("search_inconclusive", str(exc))
    except (ArithmeticError, ValueError) as exc:
        return a.result("unsupported_analysis", str(exc))
