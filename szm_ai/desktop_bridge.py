"""Optional dev HTTP bridge from the Vite dev server to the Python core.

The Electron app uses IPC (``engineering:ask`` in main.cjs) — that is the
primary desktop path.  This bridge exists only so the same deterministic
core can be reached in the browser dev/preview server through the Vite
proxy (``/api/engineering`` -> this process, server-side).  Browser code
never talks to a hard-coded localhost port directly.

Stdlib only.  Bind loopback only; this is a developer tool, not a service.

    python3 -m szm_ai.desktop_bridge                # 127.0.0.1:8765
    SZM_BRIDGE_PORT=9000 python3 -m szm_ai.desktop_bridge

POST /ask  {"question": "..."}  ->  structured SzmAI answer (JSON)
GET  /health                    ->  {"ok": true, "parts": [...]}
"""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Optional

from .assembly import SzmAI

MAX_QUESTION_LENGTH = 2000

_SYSTEM: Optional[SzmAI] = None


def system() -> SzmAI:
    global _SYSTEM
    if _SYSTEM is None:
        _SYSTEM = SzmAI()
    return _SYSTEM


def handle_ask(payload: Any) -> dict[str, Any]:
    """Validate a request payload and answer it.  Pure/directly testable."""
    if not isinstance(payload, dict):
        return {"ok": False, "error": "request body must be a JSON object"}
    question = payload.get("question")
    if not isinstance(question, str) or not question.strip():
        return {"ok": False, "error": "question must be a non-empty string"}
    if len(question) > MAX_QUESTION_LENGTH:
        return {"ok": False, "error": f"question exceeds {MAX_QUESTION_LENGTH} characters"}
    result = system().structured_answer(question.strip())
    return {"ok": True, "result": result}


class _Handler(BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        if self.path in ("/health", "/ask/health"):
            self._send_json(200, {"ok": True, "parts": system().part_names()})
        else:
            self._send_json(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802 (http.server API)
        if self.path not in ("/ask", "/api/engineering/ask"):
            self._send_json(404, {"ok": False, "error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 16384:
            self._send_json(400, {"ok": False, "error": "invalid content length"})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_json(400, {"ok": False, "error": "invalid JSON body"})
            return
        response = handle_ask(payload)
        self._send_json(200 if response["ok"] else 400, response)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


def make_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), _Handler)


def main() -> int:
    port = int(os.environ.get("SZM_BRIDGE_PORT", "8765"))
    server = make_server(port=port)
    print(f"SZM AI desktop bridge on http://127.0.0.1:{port} (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
