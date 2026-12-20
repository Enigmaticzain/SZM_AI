#!/usr/bin/env python3
"""Minimal MCP stdio bridge with a unix-socket control interface.

Why this exists: the opencode-managed `colab-local` MCP server failed to start
within the client timeout and stayed marked failed for the whole session. This
bridge spawns an MCP stdio server itself, keeps it alive, and exposes a tiny
JSON-over-unix-socket interface so shell commands can call MCP tools.

Usage:
    python3 tools/mcp_bridge.py serve --socket /tmp/opencode/mcp.sock \
        --log /tmp/opencode/mcp_bridge.log -- <server command...>

    python3 tools/mcp_bridge.py call --socket /tmp/opencode/mcp.sock \
        '{"method":"tools/list"}'

    python3 tools/mcp_bridge.py call --socket /tmp/opencode/mcp.sock \
        '{"method":"tools/call","name":"get_cells","arguments":{...}}'

Request JSON fields:
    method:  tools/list | tools/call | ping | initialize (default tools/call)
    name:    tool name (tools/call only)
    arguments: tool arguments (tools/call only)
    timeout: seconds to wait for the response (default 120)

Response: {"ok": true, "result": <mcp result>} or {"ok": false, "error": "..."}
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback

DEFAULT_TIMEOUT = 120.0


class StdioMcp:
    """Talks newline-delimited JSON-RPC to an MCP server over stdio."""

    def __init__(self, argv: list[str], env: dict[str, str] | None = None,
                 log=print) -> None:
        self.log = log
        self.proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,  # inherit -> goes to daemon log
            text=True,
            bufsize=1,
            env=env,
        )
        self._next_id = 0
        self._lock = threading.Lock()
        self._cond = threading.Condition()
        self._responses: dict[int, dict] = {}
        self._stderr_thread = None
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    # -- low level -------------------------------------------------------
    def _write(self, obj: dict) -> None:
        line = json.dumps(obj, separators=(",", ":"))
        assert self.proc.stdin is not None
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()

    def _read_loop(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                self.log(f"[bridge] non-json stdout: {line[:300]}")
                continue
            if isinstance(msg, dict) and "method" in msg:
                # server -> client request or notification
                if "id" in msg:
                    # answer pings / anything simple so the server does not stall
                    self.log(f"[bridge] server request {msg.get('method')!r}")
                    self._write({"jsonrpc": "2.0", "id": msg["id"],
                                 "result": {}})
                else:
                    self.log(f"[bridge] notification {msg.get('method')!r}")
                continue
            if isinstance(msg, dict) and "id" in msg:
                with self._cond:
                    self._responses[msg["id"]] = msg
                    self._cond.notify_all()
        self.log("[bridge] stdout closed (server exited?)")

    def request(self, method: str, params: dict | None = None,
                timeout: float = DEFAULT_TIMEOUT) -> dict:
        with self._lock:
            self._next_id += 1
            rid = self._next_id
        payload = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            payload["params"] = params
        self._write(payload)
        deadline = time.time() + timeout
        with self._cond:
            while rid not in self._responses:
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise TimeoutError(f"timeout waiting for {method} id={rid}")
                self._cond.wait(remaining)
            return self._responses.pop(rid)

    def notify(self, method: str, params: dict | None = None) -> None:
        payload = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._write(payload)

    def initialize(self) -> dict:
        res = self.request("initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "szm-bridge", "version": "1.0"},
        }, timeout=60)
        self.notify("notifications/initialized")
        return res


def serve(args: argparse.Namespace) -> int:
    log_path = args.log

    def log(msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        line = f"{stamp} {msg}"
        print(line, flush=True)
        try:
            with open(log_path, "a") as fh:
                fh.write(line + "\n")
        except Exception:
            pass

    log(f"[bridge] spawning: {' '.join(args.server)}")
    env = dict(os.environ)
    env.update(args.env or {})
    client = StdioMcp(args.server, env=env, log=log)
    init = client.initialize()
    log(f"[bridge] initialized: {json.dumps(init)[:300]}")

    if os.path.exists(args.socket):
        os.unlink(args.socket)
    os.makedirs(os.path.dirname(args.socket), exist_ok=True)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(args.socket)
    os.chmod(args.socket, 0o600)
    srv.listen(8)
    log(f"[bridge] listening on {args.socket}")

    def handle(conn: socket.socket) -> None:
        try:
            conn.settimeout(600)
            buf = b""
            while b"\n" not in buf:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buf += chunk
            req = json.loads(buf.split(b"\n", 1)[0].decode())
            method = req.get("method", "tools/call")
            timeout = float(req.get("timeout", DEFAULT_TIMEOUT))
            if method == "tools/list":
                res = client.request("tools/list", {}, timeout=timeout)
            elif method == "ping":
                res = client.request("ping", {}, timeout=timeout)
            elif method == "raw":
                res = client.request(req["rpc"], req.get("params") or {},
                                     timeout=timeout)
            else:
                res = client.request("tools/call", {
                    "name": req["name"],
                    "arguments": req.get("arguments") or {},
                }, timeout=timeout)
            out = {"ok": "error" not in res, "result": res.get("result"),
                   "error": res.get("error")}
        except Exception as exc:  # noqa: BLE001 - report everything to caller
            log(f"[bridge] handler error: {exc}")
            log(traceback.format_exc()[:2000])
            out = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        try:
            conn.sendall((json.dumps(out) + "\n").encode())
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass

    try:
        while True:
            conn, _ = srv.accept()
            threading.Thread(target=handle, args=(conn,), daemon=True).start()
    except KeyboardInterrupt:
        log("[bridge] interrupted")
    finally:
        try:
            client.proc.terminate()
        except Exception:
            pass
        try:
            os.unlink(args.socket)
        except Exception:
            pass
    return 0


def call(args: argparse.Namespace) -> int:
    req = json.loads(args.payload)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(float(req.get("timeout", 900)))
        sock.connect(args.socket)
        sock.sendall((json.dumps(req) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(1 << 20)
            if not chunk:
                break
            buf += chunk
    text = buf.decode().strip() or "{\"ok\": false, \"error\": \"no response\"}"
    print(text)
    try:
        return 0 if json.loads(text).get("ok") else 1
    except Exception:
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("serve")
    sp.add_argument("--socket", default="/tmp/opencode/mcp.sock")
    sp.add_argument("--log", default="/tmp/opencode/mcp_bridge.log")
    sp.add_argument("--env", action="append", default=[],
                    metavar="KEY=VALUE")
    sp.add_argument("server", nargs=argparse.REMAINDER)
    sp.set_defaults(func=serve)

    cp = sub.add_parser("call")
    cp.add_argument("--socket", default="/tmp/opencode/mcp.sock")
    cp.add_argument("payload")
    cp.set_defaults(func=call)

    args = parser.parse_args()
    if args.cmd == "serve":
        if args.server and args.server[0] == "--":
            args.server = args.server[1:]
        if not args.server:
            parser.error("serve requires a server command after --")
        args.env = dict(item.split("=", 1) for item in args.env)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
