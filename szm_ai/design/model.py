"""Shared constraints, independent checks and advisory result rendering."""
from decimal import Decimal
import math
from operator import eq, ge, le

from ..contracts import Evidence, PartResult
from .graph import Graph, Inconclusive


def dec(x):
    return Decimal(str(x))


def close(a, b):
    return math.isclose(a, b, rel_tol=2e-12, abs_tol=1e-12)


class Analysis:
    def __init__(self, req):
        self.req = req
        self.graph = Graph({})
        self.checks = []
        self.extra = {}
        self.constraints = []
        self.proof = None
        self.proposals = []
        self.alternatives = []
        self.predictions = {}
        self.evidence = []
        self.followup = ["Confirm input revision and dimensional tolerances before use."]

    def source(self, ref, scope, limit):
        self.evidence.append(Evidence(ref, scope))
        self.req.assumptions.append(scope)
        self.req.limits.append(limit)

    def verify(self, method, passed):
        self.checks.append(dict(method=method, passed=bool(passed)))
        if not passed:
            raise Inconclusive(f"Independent verification failed ({method}).")

    def constrain(self, parameter, value, op, bound, unit):
        passed = {"=": eq, ">=": ge, "<=": le}[op](value, bound)
        self.constraints.append(dict(parameter=parameter, actual=float(value), operator=op,
                                     bound=float(bound), unit=unit, satisfied=passed,
                                     margin=float({">=": value-bound, "<=": bound-value,
                                                   "=": -abs(value-bound)}[op])))
        return passed

    def change(self, name, value):
        old = self.req.known[name]
        if name not in self.req.adjustable:
            raise Inconclusive(f"Attempted change to fixed {name}")
        if old.value != value:
            self.proposals.append(dict(parameter=name, original=old.value, proposed=value, unit=old.unit))

    def finish(self, explanation, *, proof=None):
        if not self.checks or not self.graph.trace:
            raise Inconclusive("Missing independent calculation evidence.")
        failed = any(not row["satisfied"] for row in self.constraints)
        if failed:
            if not proof:
                raise Inconclusive("Candidate failed without a bound or a fixed-design proof.")
            self.proof = proof
        return self.result("proven_infeasible" if failed else "feasible", explanation)

    def result(self, status, explanation):
        accepted = status == "feasible"
        decided = accepted or status == "proven_infeasible"
        trace = self.graph.trace if decided else []
        predictions = {c.name: [c.result, c.unit] for c in trace}
        if decided:
            predictions.update(self.predictions)
        data = dict(**self.extra, status=status, infeasibility_proof=self.proof, requirements=self.req.record(),
                    dependencies={c.name: list(c.inputs) for c in trace},
                    constraints=self.constraints, predictions=predictions,
                    changes=self.proposals if accepted else [],
                    alternatives=self.alternatives if decided else [],
                    verification=self.checks, additional_verification=self.followup,
                    evidence_references=[e.source for e in self.evidence],
                    may_mutate_project=False, requires_forge_approval=True)
        return PartResult(
            part="engineering", final=status.upper() if decided else "INSUFFICIENT",
            explanation=explanation, calculations=tuple(trace), evidence=tuple(self.evidence),
            verification_status="deterministic-" + status.replace("_", "-"),
            confidence=.95 if decided else 0., warnings=tuple(self.req.limits + self.req.uncertainty),
            missing_inputs=tuple(self.req.missing), applicability=tuple(self.req.assumptions),
            analysis=data)
