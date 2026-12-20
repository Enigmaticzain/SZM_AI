#!/usr/bin/env python3
"""Tiny sampler run inside the Colab VM to diagnose why runtimes get swapped.

Every few seconds appends uptime, memory, cgroup OOM counter, GPU usage and
top-RSS processes to /content/diag-<host>.log, and mirrors that file to Drive
so the last state before a runtime vanishes is preserved.
"""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import time

RUN_DEST = "szm-drive:SZM/AI/Runs/v6_20261218"


def sh(cmd: str) -> str:
    try:
        return subprocess.run(
            ["bash", "-lc", cmd], capture_output=True, text=True, timeout=15
        ).stdout.strip()
    except Exception as exc:  # pragma: no cover
        return f"err:{type(exc).__name__}"


def main() -> None:
    host = os.uname().nodename
    log_path = pathlib.Path(f"/content/diag-{host}.log")
    while True:
        try:
            uptime = open("/proc/uptime").read().split()[0]
            mem = {}
            for line in open("/proc/meminfo").read().splitlines():
                key, _, rest = line.partition(":")
                mem[key] = rest.strip()
            mem_txt = (
                f"avail={mem.get('MemAvailable', '?')} "
                f"free={mem.get('MemFree', '?')} "
                f"cache={mem.get('Cached', '?')}"
            )
            cg = ""
            try:
                cur = int(open("/sys/fs/cgroup/memory.current").read().strip())
                events = dict(
                    line.split(" ", 1)
                    for line in open("/sys/fs/cgroup/memory.events").read().splitlines()
                    if " " in line
                )
                cg = (
                    f"cg={cur // (1024 * 1024)}MB "
                    f"oom={events.get('oom', '0').strip()} "
                    f"oom_kill={events.get('oom_kill', '0').strip()}"
                )
            except Exception:
                pass
            gpu = sh(
                "nvidia-smi --query-gpu=memory.used,utilization.gpu "
                "--format=csv,noheader 2>/dev/null | head -1"
            )
            top = sh(
                "ps -eo rss,comm --sort=-rss | sed -n '2,4p' | tr '\\n' ';'"
            )
            line = (
                f"{time.strftime('%H:%M:%S', time.gmtime())} UTC "
                f"up={float(uptime):.0f}s host={host} | {mem_txt} | {cg} | "
                f"gpu={gpu} | top={top}\n"
            )
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(line)
            subprocess.run(
                ["rclone", "copyto", str(log_path),
                 f"{RUN_DEST}/diag-{host}.log"],
                capture_output=True, timeout=60,
            )
        except Exception:
            pass
        time.sleep(10)


if __name__ == "__main__":
    main()
