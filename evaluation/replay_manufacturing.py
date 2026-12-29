"""Offline comparison with a pinned public baseline, followed by all engineering gates."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FREEZE = "49479b5042567cea1b0a5f13ca869032cc357db5"
ENV = dict(os.environ, GIT_NO_LAZY_FETCH="1", PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")


def baseline():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, env=ENV)
    source = "evaluation/manufacturing_gate.py"
    before = "evaluation/manufacturing_before.json"
    with tempfile.TemporaryDirectory() as temp:
        paths = git("ls-tree", "-r", "--name-only", FREEZE, "szm_ai", "forge_integration").decode().splitlines()
        for path in [p for p in paths if p.endswith(".py")]+[source, before]:
            blob = git("show", FREEZE+":"+path)
            if path in (source, before) and blob != (ROOT/path).read_bytes():
                raise SystemExit("Frozen public benchmark changed at "+path)
            dest = Path(temp, path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(blob)
        r = subprocess.run([sys.executable, source], cwd=temp, env=ENV, stdout=subprocess.PIPE)
        if r.returncode != 1 or json.loads(r.stdout) != json.loads((ROOT/before).read_bytes()):
            raise SystemExit("Unexpected public baseline result")
        print("Reproduced unchanged #3 controls at", FREEZE, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--security", action="store_true", help="also apply pinned #2 to committed HEAD in isolation")
    args = parser.parse_args()
    baseline()
    for script, saved in [("manufacturing_gate", "manufacturing_after"),
                          ("verify_manufacturing", "manufacturing_verification")]:
        out = subprocess.check_output([sys.executable, "evaluation/"+script+".py"], cwd=ROOT, env=ENV)
        if json.loads(out) != json.loads((ROOT/"evaluation"/(saved+".json")).read_bytes()):
            raise SystemExit("Recorded evidence mismatch for "+script)
        print(script, "passed", flush=True)
    commands = [["evaluation/reproduce_design.py"], ["-m", "forge_integration.manufacturing_demo"]]
    if args.security:
        commands.append(["evaluation/combined_security.py"])
    for command in commands:
        subprocess.run([sys.executable, *command], cwd=ROOT, env=ENV, check=True)


if __name__ == "__main__":
    main()
