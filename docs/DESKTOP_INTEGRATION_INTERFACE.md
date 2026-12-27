# Desktop ↔ engineering-core integration interface

**Ownership:** engineering-intelligence workstream implements the channel;
the security agent owns Electron security policy/configuration and reviews
this interface. No security settings were changed by this integration
(`contextIsolation: true`, `nodeIntegration: false` untouched).

## Coherent execution path

```
Console input
  → src/utils/engineeringClient.ts  askEngineeringCore(question)
      1. Electron: window.desktop.askEngineering ──IPC──▶ main.cjs "engineering:ask"
      2. Web dev:  POST /api/engineering/ask  (relative URL, Vite proxy,
                   server-side) ──▶ szm_ai/desktop_bridge.py (127.0.0.1)
  → python3 -m szm_ai --json -- <question>     (szm_ai/assembly.py pipeline)
  → structured result (verification_status, part, calculations, evidence…)
```

Verified deterministic results are authoritative in the Console: when
`verification_status` starts with `deterministic-`, web search, Ollama and
the local statistical model are **not** consulted for that question.
Evidence-only/unanswered core results are shown and other sources may add
context, labelled by source. A language model never replaces a verified
deterministic result (assembly order guarantees this in Python too).

## IPC contract (`engineering:ask`)

| Aspect | Value |
|---|---|
| Renderer API | `window.desktop.askEngineering(question: string)` (preload.cjs) |
| Request | one string, trimmed, 1…2000 chars; anything else → `{ok:false}` |
| Executable | fixed in main process: `SZM_AI_PYTHON` env or `python3` (`python` on Windows); module fixed to `szm_ai` |
| Arguments | `["-m", "szm_ai", "--json", "--", question]` via `execFile` argv — **never a shell**, question cannot inject flags/commands |
| Working dir | `SZM_AI_CORE_DIR` env or app `__dirname` (repo root in dev) |
| Timeout / output cap | 15 s / 1 MiB; failure → `{ok:false, error}` (renderer shows core unavailable, never fabricates an answer) |
| Response | `{ok:true, result}` where `result` is `SzmAI.structured_answer()` JSON: `part, final, explanation, warnings, confidence, confidence_semantics, verification_status, model_participated, missing_inputs, applicability, calculations[{name,formula,result,unit,answer,inputs,assumptions}], evidence[{source,text,score}]` |

## Dev bridge (`szm_ai/desktop_bridge.py`)

Stdlib HTTP server on `127.0.0.1:${SZM_BRIDGE_PORT:-8765}` (loopback only,
developer tool). `POST /ask {"question": "..."}` → same structured result;
`GET /health` → parts list. Vite proxies `/api/engineering/*` to it
server-side; browser code uses only the relative URL. Not used by packaged
Electron (IPC instead).

## Roles of existing TS modules (audited)

| Module | Actual role today | Engineering-core role |
|---|---|---|
| `localLanguageModel.ts` | Statistical retrieval over user documents (term/chunk scoring in TS); no neural weights, no arithmetic | Unverified context source; must not override core |
| `ollamaIntegration.ts` | HTTP client for a local Ollama server; `trainWithData` only stores a prompt string in localStorage (simulated training) | Optional unverified model, last resort |
| `aiMultiplexer.ts` | AI-to-AI conversation plumbing | No engineering verification role |
| `learningEngine.ts` | Stores extracted text snippets as "candidate knowledge" with hard-coded confidence 0.8 | Candidate store only — see `docs/LEARNING_ARCHITECTURE.md` |
| `memorySystem.ts` | Conversation/interaction records in localStorage with hard-coded confidence 0.85 | History only, not knowledge |

## Verification

```bash
python3 scripts/test_desktop_engineering.py   # exact IPC subprocess + HTTP bridge
python3 -m unittest tests.test_desktop_bridge -v
npm run build                                  # renderer type/build check
```

`scripts/test_desktop_engineering.py` performs the identical subprocess
invocation main.cjs uses (argv, `--json --`) and asserts the genuine core
answers (engineering routing, including `10 N m`; inspection HOLD). It
does not launch the Electron GUI — GUI launch remains a manual/reviewer
step; no claim is made that it was run here.
