# GitHub Actions hardening

Rules the security gate enforces on every workflow in `.github/workflows/`.

## Default posture

- **Least privilege.** Every workflow declares `permissions:`. The default is
  `contents: read`. Write scopes are moved to the single job that needs them.
- **SHA-pinned actions.** Every third-party action is pinned to a full 40-char
  commit SHA and must appear in `security/security-policy.json`
  `approved_actions`. Mutable tags (`@v1`, `@main`) are rejected (WF002).
- **No untrusted checkout with secrets.** `pull_request_target` must not check
  out PR head code while holding repository secrets (WF001).
- **No shell injection of expressions.** Secrets and untrusted expressions are
  not interpolated directly into `run:` shell commands (WF009/WF010).
- **No self-hosted runners** without owner approval (WF008).
- **Checkout credentials not persisted.** `actions/checkout` sets
  `persist-credentials: false` (WF007).
- **Publishing jobs have a boundary.** Release/publish jobs declare a protected
  `environment` (WF015).

## Approved actions registry

The registry lives in `security/security-policy.json`. Current entries:
`actions/checkout` (v4), `actions/setup-node` (v4), `actions/setup-python`
(v5), `actions/upload-artifact` (v4), `actions/download-artifact` (v4),
`github/codeql-action` (v3), `actions/labeler` (v5). Upgrades require a
reviewed PR that updates both the SHA and the version field.

## Scheduled scans

The `security-gate.yml` workflow runs:

- **Repository security policy** — `security_check.py scan` on every PR, main
  push and weekly schedule.
- **Security regression tests** — `tests/security/` on every PR.
- **Dependency diff** — per-PR dependency risk introduced by the branch.
- **Dependency audit** — `pip-audit` + `npm audit` on the weekly schedule.
- **CodeQL** — Python + JavaScript/TypeScript static analysis on the weekly
  schedule.

## Rules reference

| Rule | Failure |
|---|---|
| WF001 | `pull_request_target` checks out untrusted PR code with secrets |
| WF002 | action not pinned to a commit SHA |
| WF003 | action not in the approved registry |
| WF004 | action SHA differs from the registry |
| WF005/WF006 | missing or over-privileged permissions |
| WF007 | checkout persists credentials |
| WF008 | self-hosted runner |
| WF009/WF010 | secret/expression injected into shell |
| WF011 | `workflow_run` with secrets |
| WF015 | publishing job without environment boundary |
| WF016 | cache used in a privileged context |
