# Validation and tested revisions

Phase 7. Actual implementation, tests executed, exact tested revisions and the
remaining-risk register for the SZM_AI defensive security programme.

## Tested revision

- **Branch:** `arena/69b16d65-szm-ai`
- **Base:** `c20b31108c1f391883ab7baaf2bfb444311dbb68` (`main`)
- **Programme PR:** the reviewable security PR opened from this branch.

All checks below were executed in the sandbox at the time of this work. The
exact commit SHA is recorded in the PR description and in the merge commit.

## Test results (actual)

### Security gate

```
python3 scripts/security/security_check.py scan --fail-on error
```

- **Result:** PASS, exit code **0**.
- Errors: **0** · Warnings: **0** · Info: 3 (floating npm ranges in
  `package.json`, pinned by `package-lock.json`).
- Checks executed: workflows, npm, python, electron, ipc, ai-model, agent,
  secrets, supply-chain (shai-hulud), local-services, exceptions.

### Defensive regression tests

```
python3 -m unittest discover -s tests/security -p 'test_*.py'
```

- **Result:** **84 tests, OK.**
- Coverage: shared primitives (archives, project bundles, model files, message
  validation, manifests, secret scanning, capability-gated command review,
  Electron config review, prompt-injection guard), the repository security
  gate, AI/model security policy, and Electron/IPC hardening.

### Existing functional tests (regression)

```
python3 -m unittest discover -s tests -p 'test_*.py'        # 192 tests, OK
python3 -m unittest discover -s training/tests -p 'test_*.py'  # 63 tests, OK
python3 scripts/test_desktop_engineering.py                    # PASS (IPC + HTTP)
python3 -m unittest tests.test_evaluation_suite                # 3 tests, OK
```

- The 192 root tests are the original 108 plus the 84 new security tests; all
  pass, confirming normal intelligence, desktop, learning, engineering, unit
  conversion and Forge interoperability operations remain functional.
- The hardened legacy executor still executes `echo 'test'` (legitimate
  workflow preserved) and blocks shell-injection and inline-code attempts.

### Read-only admin verification

```
python3 scripts/security/admin_verify.py
```

- Runs successfully against `Enigmaticzain/SZM_AI` and
  `Enigmaticzain/szm_forge`.
- Reports: repository access **active**; default branch protection
  **unavailable** (token lacks admin read); required status checks
  **unavailable**; repository rulesets **inactive**; secret scanning
  **inactive**; actions permissions **unavailable**; review requirements
  **inactive**.
- This confirms the task finding: **branch protection and required status
  enforcement are not active** on GitHub. The tool is read-only and changed
  nothing.

### Pre-existing environment limitation

- `scripts/test_sim_loop.py` requires `torch` (GPU RL dependency from
  `pyproject.toml`), which is not installed in this sandbox. This is a
  pre-existing environment limitation, **not** a security regression.

## What was implemented (summary)

- **Phase 1 — Security inventory:** `docs/security/THREAT_MODEL.md`
  (prioritized threat model + defensive matrix for all listed components).
- **Phase 2 — Supply-chain:** lockfile/integrity/lifecycle enforcement,
  Shai-Hulud indicator detection, `dependency_diff.py`, Dependabot config,
  scheduled pip-audit/npm audit/CodeQL, evaluated OSV-Scanner/Syft/Grype/
  Sigstore/OpenSSF Scorecard (documented, not yet active).
- **Phase 3 — Electron hardening:** `main.cjs` (sandbox, navigation policy,
  permission handler, CSP, IPC sender validation, typed schemas), `preload.cjs`
  minimal surface, launcher scripts without `--no-sandbox`.
- **Phase 4 — AI/model security:** `szm_ai/security.py` (approved sources,
  immutable revisions, safe formats, integrity, prompt-injection guard,
  capability-gated tool permissions, quarantine, rollback, transmission
  review); hardened legacy executor (argv-only, capability gate, no shell).
- **Phase 5 — GitHub security:** `SECURITY.md`, `security-gate.yml` workflow,
  CODEOWNERS, PR template, `admin_verify.py` read-only verifier, exact admin
  config in `ADMIN_SETUP_CHECKLIST.md` + reviewed branch-protection JSON.
- **Phase 6 — Deployment:** `docs/security/DEPLOYMENT_REQUIREMENTS.md`
  (verified boot, encryption, signed updates, isolated model execution,
  sandboxing, rollback, offline operation).
- **Phase 7 — Validation:** this document + 84 defensive regression tests.

## Remaining-risk register

| # | Risk | Status | Mitigation / note |
|---|---|---|---|
| 1 | GitHub branch protection & required checks inactive | 🛡️ admin-only | Not changed by this programme. Exact config in ADMIN_SETUP_CHECKLIST.md; `admin_verify.py` reports state. Owner authorization required. |
| 2 | Secret scanning / push protection inactive | 🛡️ admin-only | Admin setting; not changed here. |
| 3 | Legacy `LegendaryAI_Assistant` prototype surface | ⚠️ residual | Executor hardened (argv + capability gate). Prototype is not the primary app path; do not expose to untrusted model output. |
| 4 | Model runtime outside `szm_ai/security.py` | ⚠️ residual | Any manual Ollama/HF load is outside programme control. Desktop app uses deterministic core via IPC only. |
| 5 | Supply-chain indicators are point-in-time | ⚠️ residual | Intel verified 2026-12-27. Absence of a match is not proof of safety. Continuous scanning required. |
| 6 | Production release signing | 🔜 future | `release_integrity.py` is staging (disposable key). Production OIDC/hardware signing is future qualification. |
| 7 | OS-level deployment protections | 🔜 future | Verified boot, encryption, signed updates are requirements in DEPLOYMENT_REQUIREMENTS.md; not active until the workstation is built. |
| 8 | `torch`-dependent RL tests not run | ⚠️ env | `test_sim_loop.py` needs `torch`; not installed in sandbox. Pre-existing, not a regression. |

## Honesty statement

This programme implements and tests the software controls that are independently
achievable in this repository. It does **not** claim complete protection or
universal immunity. Administrator GitHub settings, OS-level protections and
production release signing are documented as owner-only or future
qualification and are clearly separated from the completed software controls and
CI enforcement above. No credentials or confidential diagnostics are included
in this report.
