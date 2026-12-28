# SZM_AI threat model and defensive implementation matrix

Phase 1 of the SZM_AI defensive security programme. A prioritized threat model
and the defensive controls implemented for every component. References: OWASP
Electron security guidance, the OWASP Top 10 for LLM Applications (2025),
CISA/Microsoft Shai-Hulud supply-chain guidance, and the SZM Forge security
programme (PR #227), which this programme reuses.

Severity: **C**ritical · **H**igh · **M**edium · **L**ow. Controls are marked
✅ implemented+tested, 🔧 enforced in CI, 🛡️ admin-only, 🔜 future.

## Priority ranking

1. **Supply-chain compromise** (Critical) — a compromised dependency executes
   in the build or the running app. Mitigated by lockfiles, integrity hashes,
   lifecycle review, indicator detection, isolated CI, least-privilege Actions.
2. **Renderer → main privilege escalation** (High) — a renderer compromise
   reaching Node/IPC. Mitigated by context isolation, sandbox, no node
   integration, typed IPC, sender validation, navigation/permission gating.
3. **Untrusted model output → command execution / data exfiltration** (High) —
   model or retrieved-document content driving privileged actions. Mitigated by
   capability-gated executor, advisory-only enforcement, prompt-injection
   guard, transmission review.
4. **Model/dataset acquisition & poisoning** (High) — malicious weights,
   pickle payloads, tampered revisions. Mitigated by approved sources,
   immutable revisions, safe formats, integrity verification, quarantine.
5. **Credential & secret exposure** (High) — committed secrets, leaked tokens.
   Mitigated by secret scanning, allowlist discipline, credential management.
6. **Local service exposure** (Medium) — loopback bridges exposed to the
   network. Mitigated by loopback binding, CORS review.
7. **Release tampering** (Medium) — modified release artifacts. Mitigated by
   manifests, inventory, signing (staging), protected releases.

## Component matrix

### Electron desktop application

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Renderer runs Node / reaches main process | H | `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`, `webSecurity: true` in `main.cjs` | ✅ |
| Renderer navigates to attacker origin / opens windows | M | `setNavigationPolicy`, `setWindowOpenHandler` restrict to bundled/loopback origins | ✅ |
| Renderer requests privileged permissions | M | `setPermissionRequestHandler` denies by default | ✅ |
| Devtools exposed to untrusted content | L | Devtools only in dev; CSP applied in all cases | ✅ |
| Insecure content in secure context | M | `allowRunningInsecureContent: false` | ✅ |

### Main process

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Untrusted IPC payload reaches privileged handler | H | Typed JSON-schema validation (`security/ipc-schemas/`) + bounded messages in `main.cjs` | ✅ |
| Non-bundled renderer calls privileged channels | H | `isTrustedSender` sender-frame validation on every handler | ✅ |
| Shell injection via IPC-supplied arguments | H | `execFile` argv vector, `shell: false`; fixed executable/module | ✅ |
| Arbitrary file write via export path | M | Export name sanitized to `^[A-Za-z0-9._-]{1,128}$`; save dialog user-driven | ✅ |

### Renderer

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Renderer obtains Node access | H | `nodeIntegration: false`, `sandbox: true`, minimal preload surface | ✅ |
| Preload exposes excessive API | M | Preload exposes only 4 bound IPC methods; no raw `require` leakage | ✅ |

### Preload bridge

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Preload used to exfiltrate or widen access | M | Preload is sandboxed; only typed `ipcRenderer.invoke` calls | ✅ |

### IPC interfaces

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Injected fields forwarded to native handler | H | `additionalProperties: false` schemas; validator rejects unknown fields | ✅ |
| Oversized IPC payloads | L | `load_bounded_json` byte caps; schema `maxLength`/`maxItems` | ✅ |

### Python engineering intelligence core

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Model output overrides deterministic refusal | H | Assembly order: inspection first; model runs last, labelled `model-unverified` | ✅ (preserved) |
| False RELEASE from model arithmetic/disposition | H | Deterministic calculators + inspection HOLD/INSUFFICIENT cannot be overridden | ✅ (preserved) |
| Core invoked with untrusted question | M | Question bounded to 2000 chars; argv vector; JSON output parsed strictly | ✅ |

### Local model integrations

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Arbitrary remote code via model loading | H | `trust_remote_code=False`, `allow_pickle=False` defaults in `szm_ai/security.py` | ✅ |
| Unsafe deserialization (pickle) | H | `REJECTED_MODEL_FORMATS`; `inspect_model_file` rejects pickle opcodes | ✅ |

### AI memory and knowledge storage

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Memory/knowledge contains credentials | H | Secret scanning; localStorage-only storage; no auto-transmission | ✅ |
| Retrieved documents issue instructions | M | `wrap_untrusted_context` / `guard_untrusted_text` treat content as data | ✅ |

### Model acquisition

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Model from unapproved source | H | `APPROVED_MODEL_SOURCES` allowlist | ✅ |
| Floating/moving revision | M | `require_immutable_revision`; SHA-pinned revisions | ✅ |
| Tampered download | H | `verify_file_integrity` + sealed `files[]` sha256 in `security/models/` | ✅ |

### Training pipeline

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Training data poisoning / held-out leakage | H | Provenance checks in `training/learning_pipeline.py` (preserved) | ✅ |
| Unauthorized large-model training | M | No paid training; resource estimates recorded; authorization gate | ✅ |

### Dataset acquisition

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Malicious archive (zip bomb, traversal, links) | H | `inspect_archive`: bomb, traversal, symlink, exec-suffix checks | ✅ |
| Embedded commands in project files | H | `inspect_project_bundle` rejects `command`/`exec` keys, external refs, traversal | ✅ |

### Adapter promotion

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Unvetted adapter auto-loaded | H | Append-only registry; only `promoted` auto-loads; gate evidence required | ✅ (preserved) |
| Poisoned adapter promoted | H | Strict acceptance gate (zero false RELEASE, expanded-suite parity) | ✅ (preserved) |
| Quarantined adapter resurrected | M | `quarantine_adapter` non-destructive; `is_loadable_adapter` | ✅ |

### Engineering evaluation

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Evaluation isolation broken | M | Evaluation runs against pinned benchmarks in CI; synthetic fixtures only | ✅ |
| Blind benchmark contamination | M | Blind prompt hashes preserved (`evaluation/blind_prompt_hashes.json`) | ✅ (preserved) |

### Forge integration interface

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| SZM AI mutates Forge project state | H | Contract enforces `may_mutate_project: False`; mutation denied | ✅ (preserved) |
| Stale evidence used for fresh interpretation | M | Evidence revision-bound; staleness enforced | ✅ (preserved) |

### npm dependencies

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Compromised npm package / Shai-Hulud | C | Lockfile + integrity; lifecycle allowlist; indicator scan; dependency diff | ✅ 🔧 |
| Install-script execution | H | `dependency_lifecycle_allowlist`; NPM004 gate | ✅ 🔧 |
| Floating version drift | M | Lockfile pins; Dependabot PRs labelled security | ✅ 🔧 |

### Python dependencies

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Compromised PyPI package | C | `trusted_pypi_indexes`; pinned requirements; pip-audit on schedule | ✅ 🔧 |
| Untrusted index / TLS bypass | H | PY001 gate rejects untrusted indexes and `--trusted-host` | ✅ 🔧 |

### GitHub workflows

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Unpinned/third-party Actions | H | SHA-pinning + `approved_actions` registry; WF002–WF004 gate | ✅ 🔧 |
| `pull_request_target` running untrusted code | H | WF001 gate; no untrusted checkout with secrets | ✅ 🔧 |
| Excessive Actions permissions | H | `contents: read` default; WF006 gate | ✅ 🔧 |
| Secret interpolation into shell | H | WF009 gate | ✅ 🔧 |

### Developer and AI agent environments

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Agent hook runs untrusted/remote content | H | Hook command allow/deny lists; `review_command` | ✅ 🔧 |
| MCP server downloads/executes at runtime | M | MCP command allowlist; AG002 gate | ✅ 🔧 |
| Instructions in downloaded files treated as commands | H | Policy: untrusted data, never commands; documented | ✅ |

### Release packaging

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Tampered release artifacts | M | Manifest + inventory + detached signature (staging) via `release_integrity.py` | ✅ |
| Unreviewed generated bundles | M | No unreviewed artifact execution; SBOM/inventory recorded | ✅ |

### Application updates

| Threat | Severity | Defensive control | Status |
|---|---|---|---|
| Unsigned/modified update | M | Signed manifests; verified before apply (staging) | 🔜 future release qualification |
| Update rollback failure | M | Append-only registry; rollback path recorded | ✅ |

## Controls that are NOT in scope of this software programme

- Physical/OS-level protections (verified boot, encrypted storage) — see
  [DEPLOYMENT_REQUIREMENTS.md](DEPLOYMENT_REQUIREMENTS.md).
- Administrator GitHub settings — see
  [ADMIN_SETUP_CHECKLIST.md](ADMIN_SETUP_CHECKLIST.md).
