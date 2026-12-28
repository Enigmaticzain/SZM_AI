# Security automation

The tools, when they run, and why. All automation is **read-only** or
**isolated** — it never executes untrusted artifacts or changes administrator
settings.

## Repository security gate — `scripts/security/security_check.py`

The single entry point for repository-level checks. Standard library only
(PyYAML used when available; its absence is reported as insufficient evidence,
never a pass). Nothing is executed, imported or installed.

Checks:

| Check | What it reviews |
|---|---|
| `workflows` | Action pinning, permissions, `pull_request_target`, secret/expression injection, self-hosted runners |
| `npm` | Lockfile presence, integrity hashes, install-script allowlist, registry sources, floating ranges |
| `python` | Requirements pins, trusted indexes, URL/VCS installs |
| `electron` | `webPreferences` flags, `--no-sandbox`, navigation/permission policies, sender validation |
| `ipc` | Typed schema presence and `additionalProperties: false` |
| `ai-model` | `szm_ai/security.py` defaults, executor capability gate, model registry, false-release controls |
| `agent` | Hook/MCP command allowlists, secrets in agent config |
| `secrets` | Credential patterns in tracked files (allowlisted fixtures reported as info) |
| `supply-chain` | Shai-Hulud / CHAINDROP indicator families |
| `local-services` | Loopback binding, CORS review |
| `governance` | Exception register expiry |

Sub-commands: `inspect-archive`, `inspect-project`, `inspect-model`,
`validate-ipc`, `write-manifest`, `verify-manifest`, `shai-hulud`.

## Dependency diff — `scripts/security/dependency_diff.py`

Runs offline against git objects (no registry calls, no package execution) so a
PR cannot influence what it inspects. Flags newly introduced: new package
sources, new install scripts, watch-list/compromised namespaces, newly unpinned
requirements.

## Model registry — `scripts/security/model_registry.py`

`seal` (hash a staged asset into an entry) and `verify` (re-hash and inspect
before load). No import/execution of the asset.

## Release integrity — `scripts/security/release_integrity.py`

`keygen`, `seal` (manifest + inventory + detached signature, staging key),
`verify`. See [SECURE_BUILD_RELEASE.md](SECURE_BUILD_RELEASE.md).

## Admin verification — `scripts/security/admin_verify.py`

Read-only `gh api` checks of GitHub protections for SZM_AI and SZM Forge.
Reports `active`/`inactive`/`unavailable`/`not_applicable`. Never changes
settings.

## Workflow schedule

| Job | Trigger | Tooling |
|---|---|---|
| Repository security policy | PR, main push, weekly | `security_check.py scan` |
| Security regression tests | PR | `tests/security/` |
| Dependency diff | PR | `dependency_diff.py` |
| Dependency audit | weekly | `pip-audit`, `npm audit` |
| CodeQL | weekly | `github/codeql-action` |

## Evaluated tools (not yet active in CI)

These established tools are evaluated and documented; full CI integration is a
separate reviewed PR to keep automation pinned:

- **OSV-Scanner** — OSV-based dependency vulnerability scanning.
- **Syft / Grype** — SBOM generation and vulnerability matching.
- **Sigstore** — keyless signing and transparency (complements
  `release_integrity.py` staging).
- **OpenSSF Scorecard** — repository security posture scoring.

They are **not** claimed as active today.
