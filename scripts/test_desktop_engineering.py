"""End-to-end desktop-integration check.

Performs exactly the subprocess invocation used by the Electron main
process handler ``engineering:ask`` (main.cjs):

    python3 -m szm_ai --json -- <question>

and asserts the question entered "through the desktop interface" reaches
the genuine deterministic core. Also exercises the dev HTTP bridge
(szm_ai/desktop_bridge.py) over a real socket.

    python3 scripts/test_desktop_engineering.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def ask_via_ipc_subprocess(question: str) -> dict:
    completed = subprocess.run(
        [sys.executable, "-m", "szm_ai", "--json", "--", question],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(f"core exited {completed.returncode}: {completed.stderr}")
    return json.loads(completed.stdout)


def ask_via_bridge(port: int, question: str) -> dict:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/ask",
        data=json.dumps({"question": question}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def main() -> int:
    cases = [
        ("A lab heater draws 180 W for 25 min. Energy in Wh?", "engineering", "75 Wh"),
        ("A shaft transmits 10 N m of torque at 100 rad/s. What is the shaft power in W?",
         "engineering", "1000 W"),
        ("A calibration ID is present but not valid. All checks pass. Release or hold?",
         "inspection", "HOLD"),
        ("A valid calibration ID is present and all checks pass. Release or hold?",
         "inspection", "RELEASE"),
    ]
    for question, part, final in cases:
        payload = ask_via_ipc_subprocess(question)
        assert payload["part"] == part, (question, payload)
        assert payload["final"] == final, (question, payload)
        assert payload["verification_status"].startswith("deterministic-"), payload
        assert payload["model_participated"] is False, payload
        print(f"IPC OK  {part} {final} :: {question[:60]}")

    sys.path.insert(0, str(REPO_ROOT))
    from szm_ai.desktop_bridge import make_server

    server = make_server(port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for question, part, final in cases[:2]:
            payload = ask_via_bridge(port, question)
            assert payload["ok"] is True, payload
            assert payload["result"]["part"] == part, payload
            assert payload["result"]["final"] == final, payload
            print(f"HTTP OK {part} {final} :: {question[:60]}")
    finally:
        server.shutdown()
        server.server_close()
    print("desktop engineering integration: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
