#!/usr/bin/env python3
"""Thin CLI over the MCP bridge for the Colab notebook tools.

Examples:
    python3 tools/colab_exec.py list
    python3 tools/colab_exec.py exec --code-file /tmp/opencode/probe.py
    python3 tools/colab_exec.py exec "print(1)"
    python3 tools/colab_exec.py run-cell <cellId>
    python3 tools/colab_exec.py outputs <cellId>

Exit code is non-zero if the tool call fails or the cell errors.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys

SOCK = os.environ.get("SZM_MCP_SOCK", "/tmp/opencode/mcp.sock")


def call(name: str, arguments: dict, timeout: float = 300) -> dict:
    req = {"method": "tools/call", "name": name, "arguments": arguments,
           "timeout": timeout}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout + 60)
        sock.connect(SOCK)
        sock.sendall((json.dumps(req) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(1 << 20)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode() or '{"ok": false, "error": "no response"}')


def unwrap(resp: dict) -> dict:
    """Flatten the MCP tool result into plain python values."""
    if not resp.get("ok"):
        raise RuntimeError(resp.get("error") or "tool call failed")
    result = resp.get("result") or {}
    if result.get("structuredContent"):
        return result["structuredContent"]
    content = result.get("content") or []
    if content and content[0].get("type") == "text":
        try:
            return json.loads(content[0]["text"])
        except Exception:
            return {"text": content[0]["text"]}
    return result


def cell_text(out: dict) -> str:
    parts = []
    for item in out.get("outputs") or []:
        if isinstance(item, str):
            parts.append(item)
            continue
        text = item.get("text")
        if isinstance(text, list):
            text = "".join(text)
        if text:
            parts.append(str(text))
        data = item.get("data") or {}
        for key in ("text/plain",):
            if key in data:
                val = data[key]
                parts.append("".join(val) if isinstance(val, list) else str(val))
        if item.get("ename"):
            parts.append(f"{item.get('ename')}: {item.get('evalue')}")
    return "".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["list", "exec", "run-cell", "outputs",
                                       "clear", "delete"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--code-file")
    ap.add_argument("--index", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=600)
    args = ap.parse_args()

    if args.action == "list":
        cells = unwrap(call("get_cells", {"cellIndexStart": 0,
                                          "cellIndexEnd": 500,
                                          "includeOutputs": False}, 120)).get("cells", [])
        for i, c in enumerate(cells):
            src = c.get("source") or ""
            if isinstance(src, list):
                src = "".join(src)
            print(f"{i:3d} {c.get('id')} ec={c.get('execution_count')} "
                  f"{(src.splitlines() or [''])[0][:90]}")
        return 0

    if args.action == "exec":
        if args.code_file:
            code = open(args.code_file).read()
        elif args.arg:
            code = args.arg
        else:
            code = sys.stdin.read()
        added = unwrap(call("add_code_cell", {"cellIndex": args.index,
                                              "language": "python",
                                              "code": code}, 120))
        cid = added.get("newCellId")
        if not cid:
            print("no cell id:", added, file=sys.stderr)
            return 2
        out = unwrap(call("run_code_cell", {"cellId": cid}, args.timeout))
        text = cell_text(out)
        print(text, end="" if text.endswith("\n") else "\n")
        print(f"__CELL__ {cid} ec={out.get('execution_count')} "
              f"status={out.get('status')}")
        return 0 if not any(o.get("ename") for o in (out.get("outputs") or [])
                            if isinstance(o, dict)) else 1

    if args.action in ("run-cell", "outputs"):
        if not args.arg:
            print("cell id required", file=sys.stderr)
            return 2
        if args.action == "outputs":
            cells = unwrap(call("get_cells", {"cellIndexStart": 0,
                                              "cellIndexEnd": 500,
                                              "includeOutputs": True}, 180)).get("cells", [])
            for c in cells:
                if c.get("id") == args.arg:
                    print(cell_text(c))
                    return 0
            print("cell not found", file=sys.stderr)
            return 2
        out = unwrap(call("run_code_cell", {"cellId": args.arg}, args.timeout))
        print(cell_text(out))
        print(f"__CELL__ {args.arg} ec={out.get('execution_count')} "
              f"status={out.get('status')}")
        return 0

    if args.action == "delete":
        unwrap(call("delete_cell", {"cellId": args.arg}, 120))
        print("deleted", args.arg)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
