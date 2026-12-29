"""Profile complete in-process structured answers in isolated CPython processes."""
from decimal import Decimal
import json
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from forge_integration.manufacturing_demo import CASES
from szm_ai import SzmAI


def measure(name):
    if name.startswith("stock-"):
        n = int(name.split("-")[1])
        task = CASES["A"][0]
        opts = {"choices": {"hole": [f"{Decimal(9)+Decimal(i)/n} mm" for i in range(1, n+1)]},
                "tolerances": {"hole": "±0.01 mm"}}
    else:
        task, opts = CASES[name]
    core = SzmAI()
    def call():
        start = time.perf_counter_ns()
        result = core.structured_answer(task, metadata={"manufacturing": opts} if opts is not None else {})
        elapsed = (time.perf_counter_ns()-start)/1e6
        return elapsed, result["analysis"]
    first, plan = call()
    study = plan.get("study", {})
    count = study.get("evaluated", 1)
    if plan["status"] not in {"feasible", "proven_infeasible"}:
        raise ValueError(plan["status"])
    expected = plan["changes"]
    del plan
    repeats = 5 if count >= 256 else 100
    samples = []
    for _ in range(repeats):
        ms, decision = call()
        if decision["changes"] != expected:
            raise ValueError("Inconsistent repeat")
        samples.append(ms)
        del decision
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return dict(name=name, candidates=count, solver_calls=study.get("solver_calls", 1),
                first_ms=round(first, 4), repeats=repeats, median_ms=round(statistics.median(samples), 4),
                max_ms=round(max(samples), 4), peak_rss_mib=round(rss/(2**20 if sys.platform == "darwin" else 1024), 2))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(measure(sys.argv[1])))
    else:
        rows = [json.loads(subprocess.check_output([sys.executable, __file__, key]))
                for key in ("A", "B", "C", "D", "E", "G", "fit", "dc", "stock-256", "stock-4096")]
        print(json.dumps(dict(python=platform.python_version(), os=platform.system(),
                              architecture=platform.machine(), workloads=rows), indent=2))
