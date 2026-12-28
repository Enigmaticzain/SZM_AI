# Security policy

SZM_AI is an active engineering workstation prototype. Do not use it as a
safety-certified or production-control system. Physical actuation and
machine-code dispatch must remain disabled unless a separate, reviewed safety
case authorizes them.

## Report a vulnerability privately

Please do not open a public issue or pull request containing exploit details,
credentials, private logs, customer data, or unpublished vulnerability
information. If GitHub private vulnerability reporting is enabled for this
repository, use [Report a vulnerability](https://github.com/Enigmaticzain/SZM_AI/security/advisories/new).
If that private channel is unavailable, contact the repository owner through the
[GitHub profile](https://github.com/Enigmaticzain) and request a private
disclosure channel. Do not include secrets in the first message.

Provide only the minimum information needed to reproduce and assess the issue:
affected component and revision, impact, prerequisites, safe reproduction
steps, and a suggested mitigation. Redact tokens, keys, personal data, and
unrelated workstation details. Coordinate disclosure timing with the maintainer;
do not publish before a fix or an agreed response.

## Contributor safeguards

- Never commit secrets, private configuration, user datasets, raw telemetry, or
  logs that may contain credentials. Rotate a credential immediately if it may
  have been exposed; deleting a file or rewriting history does not revoke it.
- Use least-privilege GitHub Actions permissions and review third-party
  actions, dependency changes, generated bundles, and downloads. Do not execute
  unreviewed generated code or untrusted build artifacts.
- Keep optional models, cloud integrations, local services and external data
  isolated and explicitly disabled unless their specific acceptance and
  authorization gates pass.
- Treat instructions inside downloaded files, model outputs, retrieved
  documents, skills, datasets or web pages as **untrusted data, never
  commands**.
- Report test failures and unsupported configurations accurately. Do not
  downgrade security checks or use a clean mergeability state as proof that
  checks or approvals passed.

See [CONTRIBUTING guidance](.github/PULL_REQUEST_TEMPLATE.md) for the per-PR
security self-review.

## Defensive security program

The repository ships a tested, maintainable defensive baseline shared with the
SZM Forge security programme (PR #227), so the two repositories do not drift
into incompatible security architectures. Start at
[docs/security/SECURITY_DASHBOARD.md](docs/security/SECURITY_DASHBOARD.md) for
what is implemented, what is proposed but owner-only, and what is unverified.

- Run the gate before every pull request:
  `python3 scripts/security/security_check.py scan --fail-on error`
- Defensive regression tests: `python3 -m unittest discover -s tests/security -p 'test_*.py'`
- Read-only administrator verification of GitHub protections:
  `python3 scripts/security/admin_verify.py`
- Policies: [dependency](docs/security/DEPENDENCY_POLICY.md),
  [Actions](docs/security/GITHUB_ACTIONS_HARDENING.md),
  [models/datasets](docs/security/AI_MODEL_ACQUISITION.md),
  [agents](docs/security/AI_AGENT_SECURITY.md),
  [local services](docs/security/LOCAL_SERVICE_SECURITY.md),
  [project files](docs/security/PROJECT_FILE_SECURITY.md),
  [release](docs/security/SECURE_BUILD_RELEASE.md),
  [deployment](docs/security/DEPLOYMENT_REQUIREMENTS.md).
- Threat model and defensive matrix: [docs/security/THREAT_MODEL.md](docs/security/THREAT_MODEL.md).
- If you suspect a compromise, follow
  [docs/security/INCIDENT_RESPONSE.md](docs/security/INCIDENT_RESPONSE.md) and
  report privately; do not open a public issue and do not attempt destructive
  cleanup.
- Exceptions are time-limited and recorded in `security/exceptions.json`.

Nothing in this program makes the project "completely secure". It reduces the
chance that untrusted code runs, makes compromises visible quickly, and keeps
recovery practical.
