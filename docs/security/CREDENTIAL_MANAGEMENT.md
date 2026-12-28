# Credential management

How SZM_AI handles secrets and credentials.

## Rules

- **Never commit credentials.** No tokens, keys, private configuration, user
  datasets, raw telemetry, or logs that may contain credentials.
- **Rotate, don't delete.** If a credential may have been exposed, rotate it
  immediately. Deleting a file or rewriting Git history does **not** revoke a
  token — the old value remains valid until it is rotated.
- **Use least-privilege tokens.** GitHub Actions use `contents: read` by
  default; fine-grained tokens with the minimum scopes required.
- **No secrets in CI logs.** The security gate flags secrets interpolated into
  shell commands (WF009).

## Detection

`scripts/security/szm_security.py` scans tracked text files for credential
patterns (AWS keys, GitHub PATs, npm/HF/Slack/OpenAI tokens, private-key
blocks). The security gate reports matches as errors (rule SEC-*). Synthetic
test fixtures are allowlisted in `security/secret-allowlist.json` and reported
as `SEC002` info.

```bash
python3 scripts/security/security_check.py scan --check secrets
```

## GitHub secret scanning

Push protection and secret scanning are **administrator-only** GitHub settings.
They are not active by default. Exact configuration is in
[ADMIN_SETUP_CHECKLIST.md](ADMIN_SETUP_CHECKLIST.md). The read-only verifier
`scripts/security/admin_verify.py` reports whether secret scanning is active.

## Local development

- Use environment variables for local secrets; never commit `.env` (it is in
  `.gitignore`).
- Keep a local, untracked secret store outside the repository.
- Prefer short-lived, scoped credentials over long-lived ones.

## If a credential is exposed

1. Rotate it immediately through the provider.
2. Revoke the old value.
3. Check access logs for misuse.
4. Report privately per [INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md).
