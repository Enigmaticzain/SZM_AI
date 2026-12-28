# Local service security

SZM_AI exposes a small number of local services. The rule: **loopback only,
developer-facing, never a network-facing service.**

## `szm_ai/desktop_bridge.py`

The optional HTTP bridge lets the Vite dev/preview server reach the deterministic
Python core through the Vite proxy (`/api/engineering`). It is a developer tool.

- Binds `127.0.0.1` only (loopback). The security gate flags any `0.0.0.0`
  binding (SRV003).
- Request bodies are bounded (`Content-Length` ≤ 16 KiB) and parsed as strict
  JSON.
- Only `POST /ask` and `GET /health` are served; everything else is 404.
- The question is validated (non-empty string, ≤ 2000 chars) before reaching the
  core.
- Browser code never talks to a hard-coded localhost port directly — it uses a
  relative URL proxied server-side.

## Electron IPC (production path)

The packaged Electron app uses IPC (`engineering:ask`) rather than the HTTP
bridge. The main process validates the sender and the typed payload before
invoking the core. See [GITHUB_ACTIONS_HARDENING.md](GITHUB_ACTIONS_HARDENING.md)
and `docs/DESKTOP_INTEGRATION_INTERFACE.md`.

## Rules

- Never bind a service to `0.0.0.0` without an explicit, reviewed override.
- Never enable CORS wildcard with credentials.
- Never expose a local service to the network; use the Electron IPC path or the
  loopback-only dev bridge.
- Treat any local service as a trust boundary: validate and bound all input.
