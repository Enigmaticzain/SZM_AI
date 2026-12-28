# SZM_AI security dashboard

Status of the SZM_AI defensive security programme. This dashboard separates
**completed software controls**, **CI enforcement**, **administrator-only
settings**, **laptop-only verification** and **future release qualification**.
It never claims complete protection or universal immunity.

Reviewed revision: the security PR that introduces this programme (branch
`arena/69b16d65-szm-ai`). Tested revisions are listed in
[VALIDATION.md](VALIDATION.md).

## Status legend

| Symbol | Meaning |
|---|---|
| ✅ | Implemented in software and covered by a regression test |
| 🔧 | Implemented in software; enforced by the CI security gate |
| 🛡️ | Administrator-only GitHub setting; exact config in [ADMIN_SETUP_CHECKLIST.md](ADMIN_SETUP_CHECKLIST.md) |
| 💻 | Laptop-only / manual verification step |
| 🔜 | Future release qualification; not yet active |

## Summary

| Area | Status | Notes |
|---|---|---|
| Supply-chain (lockfiles, integrity, lifecycle review, SBOM, isolated testing) | ✅ 🔧 | `scripts/security/` + security-gate workflow |
| Shai-Hulud / supply-chain indicator detection | ✅ 🔧 | `security_check.py shai-hulud`, intel verified 2026-12-27 |
| Electron hardening (context isolation, sandbox, navigation, permissions, CSP, IPC) | ✅ 🔧 | `main.cjs`, `preload.cjs`, launcher scripts |
| Typed IPC schemas + sender validation | ✅ 🔧 | `security/ipc-schemas/`, `main.cjs` |
| AI/model security (sources, revisions, formats, prompt injection, tool permissions) | ✅ 🔧 | `szm_ai/security.py` |
| Capability-gated command execution (legacy executor) | ✅ 🔧 | `LegendaryAI_Assistant/executor/task_runner.py` |
| False-release prevention controls | ✅ | Preserved in `szm_ai/assembly.py` (inspection first) |
| Secret scanning | 🛡️ | GitHub secret scanning + push protection (admin) |
| Dependabot, OSV-Scanner, pip-audit, npm audit, CodeQL | 🔧 🛡️ | Dependabot config committed; audit/CodeQL run on schedule |
| Branch protection + required status checks | 🛡️ | **Inactive on GitHub today** — see ADMIN_SETUP_CHECKLIST |
| Rulesets, Actions permissions, protected releases, review requirements | 🛡️ | Admin-only; exact config in ADMIN_SETUP_CHECKLIST |
| Read-only admin verification tool | ✅ | `scripts/security/admin_verify.py` |
| Linux workstation deployment requirements | 🔜 | [DEPLOYMENT_REQUIREMENTS.md](DEPLOYMENT_REQUIREMENTS.md) |

## What is actually active today

- The security gate (`scripts/security/security_check.py scan`) runs in CI on
  every pull request and on a weekly schedule, and fails on errors.
- Security regression tests run in CI on every pull request.
- Dependency diff runs on every pull request; dependency audit and CodeQL run
  on the weekly schedule.
- All GitHub Actions are SHA-pinned and restricted to `contents: read` by
  default; the gate rejects unpinned or unapproved actions.

## What is NOT yet active (administrator-only)

GitHub **branch protection, required status checks, rulesets, secret scanning,
Actions permissions, protected releases and review requirements** are **not
active** on either `Enigmaticzain/SZM_AI` or `Enigmaticzain/szm_forge` as of
this review. These are owner decisions. The read-only verifier
(`admin_verify.py`) reports their actual state; exact, reviewed configuration
instructions are in [ADMIN_SETUP_CHECKLIST.md](ADMIN_SETUP_CHECKLIST.md).
No administrator settings were changed by this programme.

## Remaining risk register (summary)

See [THREAT_MODEL.md](THREAT_MODEL.md) for the full prioritized matrix and
[VALIDATION.md](VALIDATION.md) for tested revisions. Key residual risks:

1. **Administrator settings inactive** — branch protection and required checks
   are not enforced on GitHub until the owner applies them.
2. **Legacy prototype surface** — `LegendaryAI_Assistant` is an older
   prototype; its executor is hardened, but the prototype is not the primary
   application path and should not be exposed to untrusted model output.
3. **Model runtime risk** — any model loaded outside `szm_ai/security.py`
   (e.g. a manual Ollama or Hugging Face load) is outside this programme's
   control. The desktop app only uses the deterministic core via IPC.
4. **Offline operation** — the programme assumes a controlled workstation;
   see [DEPLOYMENT_REQUIREMENTS.md](DEPLOYMENT_REQUIREMENTS.md) for the future
   hardened-OS baseline.
5. **No universal immunity** — supply-chain indicators are point-in-time;
   absence of a match is not proof of safety.
