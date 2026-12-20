#!/usr/bin/env python3
"""Keep the v6 self-learning round alive across Colab runtime resets.

Polls the small Drive state files written by the launcher (v6_run.log,
train_progress.log, run_status.json).  When those go stale, it probes the
connected Colab VM through the MCP bridge:

- launcher process alive on the VM  -> nothing to do (sync may be catching up)
- GPU missing (CPU runtime)        -> logs NEEDS_T4_SWITCH, keeps polling
- no GPU + launcher dead            -> re-runs tools/v6_launch.py (the launcher
                                       resumes from the newest complete Drive
                                       checkpoint and skips finished work)
- Drive v6_final_status.json exists -> run is complete, exit

Run detached:

    setsid nohup python3 -u tools/v6_watchdog.py \
        >/tmp/opencode/v6_watchdog.log 2>&1 &
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
from colab_exec import call, cell_text, unwrap  # noqa: E402

RUN_DEST = "szm-drive:SZM/AI/Runs/v6_20261218"
V6_ADAPTER = "szm-drive:SZM/AI/Adapters/selflearn-v6_20261218"
STAGE = pathlib.Path("/tmp/opencode/v6_watchdog_stage")
STATE_FILES = ("v6_run.log", "train_progress.log", "run_status.json")
POLL_SECONDS = 20
STALE_SECONDS = 120
LAUNCH_COOLDOWN = 45

REMOTE_PROBE = r"""
import json, os, pathlib, subprocess, time
gpu = subprocess.run(
    ["bash", "-lc", "nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -1"],
    capture_output=True, text=True,
).stdout.strip()
ps = subprocess.run(
    ["bash", "-lc", "ps -eo pid,cmd | grep -v grep | grep colab_v6_long_run.py | head -3"],
    capture_output=True, text=True,
).stdout.strip()
ck = pathlib.Path("/content/szm_ai_training_v6/checkpoints/adapters")
local_ckpts = sorted(p.name for p in ck.glob("*/checkpoint-*")) if ck.exists() else []
log = pathlib.Path("/content/v6_run.log")
info = {
    "host": os.uname().nodename,
    "uptime": round(float(open("/proc/uptime").read().split()[0]), 1),
    "gpu_env": os.environ.get("COLAB_GPU"),
    "gpu": gpu,
    "launcher_procs": [l.strip() for l in ps.splitlines() if l.strip()],
    "local_ckpts": local_ckpts[-6:],
    "log_exists": log.exists(),
}
if log.exists():
    info["log_age"] = round(time.time() - log.stat().st_mtime)
print("PROBE_JSON " + json.dumps(info))
"""


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def rclone(*args: str, timeout: int = 90) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["rclone", *args], capture_output=True, text=True, timeout=timeout
        )
    except Exception as exc:  # pragma: no cover - network dependent
        return subprocess.CompletedProcess(args, 1, "", f"{type(exc).__name__}: {exc}")


def pull_state() -> float | None:
    """Copy small Drive state files locally and return newest mtime age."""
    STAGE.mkdir(parents=True, exist_ok=True)
    rclone("copy", RUN_DEST, str(STAGE), "--exclude", "adapters/**", "--exclude", "eval/**",
           timeout=120)
    now = time.time()
    ages = []
    for name in STATE_FILES:
        path = STAGE / name
        if path.is_file():
            ages.append(now - path.stat().st_mtime)
    return min(ages) if ages else None


def is_final() -> bool:
    if (STAGE / "v6_final_status.json").is_file():
        return True
    for remote in (RUN_DEST, V6_ADAPTER):
        listing = rclone("lsf", remote, timeout=60)
        if listing.returncode == 0 and "v6_final_status.json" in listing.stdout.split():
            return True
    return False


def probe_vm(timeout: float = 150) -> dict:
    added = unwrap(call("add_code_cell", {
        "cellIndex": 0, "language": "python", "code": REMOTE_PROBE,
    }, 120))
    cid = added.get("newCellId") or added.get("cellId")
    if not cid:
        raise RuntimeError(f"add_code_cell returned no cell id: {added}")
    out = unwrap(call("run_code_cell", {"cellId": cid}, timeout))
    text = cell_text(out)
    for line in reversed(text.splitlines()):
        if line.startswith("PROBE_JSON "):
            return json.loads(line[len("PROBE_JSON "):])
    raise RuntimeError(f"probe cell produced no PROBE_JSON: {text[-300:]}")


def launch() -> bool:
    proc = subprocess.run(
        [sys.executable, str(TOOLS_DIR / "v6_launch.py")],
        capture_output=True, text=True, timeout=290,
    )
    tail = "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-12:])
    log(f"launch output:\n{tail}")
    return "LAUNCH_PID" in proc.stdout and "launcher_alive True" in proc.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--poll", type=float, default=POLL_SECONDS)
    ap.add_argument("--stale", type=float, default=STALE_SECONDS)
    args = ap.parse_args()

    log(f"watchdog start poll={args.poll}s stale={args.stale}s")
    last_launch = 0.0
    launched_once = False
    while True:
        if is_final():
            log("V6_FINAL_STATUS present on Drive - run complete, watchdog exiting")
            return 0

        age = pull_state()
        if age is not None and age < args.stale:
            if launched_once or age > 30:
                pass
            time.sleep(args.poll)
            continue

        # State looks stale (or missing): probe the VM before acting.
        log(f"state stale (newest age={None if age is None else round(age, 1)}s) - probing VM")
        try:
            info = probe_vm()
        except Exception as exc:
            log(f"PROBE_FAIL {type(exc).__name__}: {exc}")
            time.sleep(args.poll)
            continue
        log("probe: " + json.dumps(info))

        if info.get("launcher_procs"):
            log("launcher process alive on VM; Drive sync behind temporarily, not relaunching")
            time.sleep(args.poll)
            continue

        gpu_ok = info.get("gpu_env") == "1" and "Tesla T4" in (info.get("gpu") or "")
        if not gpu_ok:
            log("NEEDS_T4_SWITCH: runtime has no Tesla T4; switch runtime type to T4 GPU")
            time.sleep(args.poll)
            continue

        if time.time() - last_launch < LAUNCH_COOLDOWN:
            log("launch cooldown active; waiting")
            time.sleep(args.poll)
            continue

        log(f"no launcher on GPU VM {info.get('host')} - relaunching v6")
        last_launch = time.time()
        launched_once = True
        try:
            ok = launch()
        except Exception as exc:
            log(f"LAUNCH_FAIL {type(exc).__name__}: {exc}")
            ok = False
        if ok:
            log("relaunch succeeded")
        else:
            log("relaunch did not confirm launcher_alive; will re-probe")
        time.sleep(args.poll)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("watchdog stopped (KeyboardInterrupt)")
        sys.exit(0)
