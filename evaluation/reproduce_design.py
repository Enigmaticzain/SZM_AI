"""Run the CPU-only evaluation from the repository root, without network access."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = "c20b31108c1f391883ab7baaf2bfb444311dbb68"
ENV = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", GIT_NO_LAZY_FETCH="1")


def python(*args, capture=False):
    result = subprocess.run([sys.executable, *args], cwd=ROOT, text=True, env=ENV,
                            stdout=subprocess.PIPE if capture else None)
    if not capture:
        result.check_returncode()
    return result


def baseline():
    saved = json.loads((ROOT / "evaluation/design_before.json").read_text())
    # Limit historical execution to the pinned Python package. No checkout, fetch or install.
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, env=ENV, stderr=subprocess.PIPE)
    with tempfile.TemporaryDirectory() as directory:
        try:
            paths = git("ls-tree", "-r", "--name-only", BASE, "szm_ai").decode().splitlines()
            for name in paths:
                if name.endswith(".py"):
                    dest = Path(directory, name)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(git("show", f"{BASE}:{name}"))
        except (FileNotFoundError, subprocess.CalledProcessError):
            print("Historical Git objects unavailable. Using the recorded baseline only.")
            return saved
        replay = python("evaluation/design_benchmark.py", "--root", directory, capture=True)
        result = json.loads(replay.stdout)  # nonzero is expected on the pre-engine baseline
        if any(result[k] != saved[k] for k in ("totals", "splits", "failures", "suite_sha256")):
            raise SystemExit("Baseline changed. Inspect the runner, cases and Python version.")
        return result


def main():
    before = baseline()
    replay = python("evaluation/design_benchmark.py", capture=True)
    after = json.loads(replay.stdout)
    if before["suite_sha256"] != after["suite_sha256"]:
        raise SystemExit("Inconsistent benchmark suites")
    print(json.dumps(dict(before=before, after=after), indent=2), flush=True)
    replay.check_returncode()
    for folder in ("tests", "training/tests"):
        python("-m", "unittest", "discover", "-s", folder, "-q")
    for version in (1, 2, 3):
        python("-m", "szm_ai", "--benchmark", f"training/acceptance_benchmark_v{version}.json")
    for suite in ("expanded", "blind", "critical"):
        python("evaluation/run_evaluation.py", "--suite", suite, "--min-accuracy", "1")
    python("scripts/test_desktop_engineering.py")
    python("-m", "forge_integration.design_demo")


if __name__ == "__main__":
    main()
