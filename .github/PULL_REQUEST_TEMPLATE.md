# Pull request

## What changed

<!-- Describe the change and why. Link the issue it addresses. -->

## Security self-review

Before requesting review, confirm each item that applies:

- [ ] No credentials, tokens, private data, user datasets or raw telemetry are
      committed. (If a credential may have been exposed, rotate it — deleting a
      file or rewriting history does not revoke it.)
- [ ] New or changed dependencies are covered by the committed lockfile
      (`package-lock.json`) and reviewed against the supply-chain policy in
      `docs/security/DEPENDENCY_POLICY.md`. No new install scripts without a
      reviewed allowlist entry.
- [ ] No new GitHub Action is introduced without a SHA pin and an entry in
      `security/security-policy.json` `approved_actions`.
- [ ] Electron changes preserve `contextIsolation: true`,
      `nodeIntegration: false`, `sandbox: true` and the navigation/permission
      policies in `main.cjs`. No `--no-sandbox` in launcher scripts.
- [ ] New IPC channels have a typed schema in `security/ipc-schemas/` and
      validate the payload in the main process.
- [ ] Model/dataset/adapter changes respect `szm_ai/security.py` and
      `docs/security/AI_MODEL_ACQUISITION.md` (approved sources, immutable
      revisions, safe formats, no `trust_remote_code`).
- [ ] The security gate passes locally:
      `python3 scripts/security/security_check.py scan --fail-on error`

## Verification

<!-- Commands run and results. Do not claim checks passed without evidence. -->

- [ ] `python3 -m unittest discover -s tests -p 'test_*.py'`
- [ ] `python3 -m unittest discover -s tests/security -p 'test_*.py'`
- [ ] `python3 scripts/security/security_check.py scan --fail-on error`
