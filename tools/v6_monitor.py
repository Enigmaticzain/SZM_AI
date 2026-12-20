#!/usr/bin/env python3
"""Pull v6 run state from Drive via rclone and print a compact status."""
from __future__ import annotations

import subprocess
import sys
import time

DEST = "szm-drive:SZM/AI/Runs/v6_20261218"
STAGE = "/tmp/opencode/v6state"


def rclone(*args: str, timeout: int = 90) -> subprocess.CompletedProcess:
    return subprocess.run(["rclone", *args], capture_output=True, text=True,
                          timeout=timeout)


def main() -> int:
    subprocess.run(["mkdir", "-p", STAGE], check=True)
    r = rclone("copy", DEST, STAGE, "--exclude", "adapters/**", timeout=120)
    if r.returncode != 0 and "directory not found" in (r.stderr or ""):
        pass
    print(time.strftime("%H:%M:%S IST"))
    for name in ("run_status.json",):
        try:
            print(name + ":", open(f"{STAGE}/{name}").read().strip()[:600])
        except OSError:
            print(name + ": (absent)")
    try:
        lines = open(f"{STAGE}/train_progress.log").read().strip().splitlines()
        print("train_progress tail:")
        for line in lines[-4:]:
            print("  " + line[:300])
    except OSError:
        print("train_progress.log: (absent)")
    try:
        raw = open(f"{STAGE}/v6_run.log").read()
        keep = [l for l in raw.replace("\r", "\n").splitlines()
                if any(k in l for k in ("TRAIN_", "SCORE ", "EVAL ", "PROMOTE",
                                        "BACKUP", "ERROR", "FAILED", "Exit",
                                        "restored", "V6_FINAL"))]
        print("v6_run markers:")
        for line in keep[-8:]:
            print("  " + line[:300])
    except OSError:
        print("v6_run.log: (absent)")
    ls = rclone("lsf", "-R", f"{DEST}/adapters", timeout=60)
    if ls.returncode == 0 and ls.stdout.strip():
        entries = ls.stdout.split()
        ckpts = sorted({e for e in entries if "checkpoint-" in e})
        print("checkpoints on drive:", ckpts[-6:])
        print("adapter files:", [e for e in entries
                                 if "checkpoint-" not in e][:12])
    else:
        print("checkpoints on drive: (none yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
