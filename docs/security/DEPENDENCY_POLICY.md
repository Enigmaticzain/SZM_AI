# Dependency policy

How SZM_AI manages npm and Python dependencies to resist supply-chain
compromise, including the classes of incident associated with the Shai-Hulud
npm supply-chain campaign.

## Principles

1. **Lockfiles are authoritative.** All installs use the committed
   `package-lock.json`. CI uses `npm ci`-style deterministic installs; manual
   `npm install` that mutates the lockfile must be reviewed.
2. **Integrity is verified.** Every locked npm package carries a `resolved`
   URL and an `integrity` hash from the trusted registry
   (`https://registry.npmjs.org/`). The security gate flags packages missing
   integrity hashes or resolving from unapproved sources.
3. **Install scripts are controlled.** A package that runs a lifecycle script
   (`postinstall`, `preinstall`, …) must be on the reviewed allowlist in
   `security/security-policy.json` `dependency_lifecycle_allowlist`. Any other
   package with a script is a policy failure (rule NPM004). The current
   allowlist covers `esbuild`, `fsevents` and `electron`, each justified for
   the isolated build/desktop job.
4. **Indicator detection is continuous.** The Shai-Hulud / CHAINDROP indicator
   families (CISA, Microsoft, CSA, Snyk; verified 2026-12-27) are checked on
   every run: affected namespaces, affected versions, persistence filenames and
   network indicators. A match is an incident, not a warning.
5. **Least privilege.** Automation never installs or executes untrusted
   generated code. Workflows use `contents: read` by default.

## Tooling

| Tool | Role | When |
|---|---|---|
| Committed lockfiles + integrity hashes | Deterministic, verifiable installs | Always |
| `security_check.py` (npm/python checks) | Lockfile, source, script, pin review | Every PR + schedule |
| `dependency_diff.py` | Flags *newly introduced* dependency risk per PR | Every PR |
| Dependabot | Version updates, labelled `security` | Weekly |
| `pip-audit` | Python advisory scan (CVE) | Weekly schedule |
| `npm audit --package-lock-only` | JS advisory scan (high+) | Weekly schedule |
| CodeQL | Static analysis for known vulnerability patterns | Weekly schedule |
| OSV-Scanner / Sigstore / Syft / Grype / OpenSSF Scorecard | Evaluated; adopt where the runner permits | Future/optional |

> **Note on OSV-Scanner, Syft, Grype, Sigstore, OpenSSF Scorecard:** these are
> established, reputable tools. They are evaluated and documented here; full
> CI integration is added in a separate reviewed PR once the runner and
> artifact layout are finalized, to avoid unpinned automation. They are not
> claimed as active today.

## Shai-Hulud response

If the indicator scan reports a match (rule SCH001/SCH002/SCH003/SCH006):

1. **Stop.** Do not install, build or run the affected tree.
2. Follow [INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md).
3. Remove/replace the affected dependency from the lockfile in a reviewed PR
   and rotate any credentials that may have been exposed.
4. Re-run the gate and the regression tests before merging.

Absence of an indicator match is **not** proof of safety.

## Python dependencies

- Requirements files are exactly pinned (`pkg==version`). Unpinned entries are
  a warning (PY003).
- Only `https://pypi.org/simple` is trusted. Untrusted indexes and
  `--trusted-host` (TLS bypass) are errors (PY001).
- URL/VCS/editable installs are rejected (PY002).
- `pyproject.toml` declares the runtime surface; `pip-audit` runs on the
  pinned requirements on the weekly schedule.
