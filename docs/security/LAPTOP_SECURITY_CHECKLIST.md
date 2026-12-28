# Laptop security checklist

Manual, laptop-only verification steps for developers running SZM_AI locally.
These are **not** automated by CI and do **not** replace the programme's
software controls.

## Before first run

- [ ] OS is up to date; automatic security updates enabled.
- [ ] Full-disk encryption is enabled.
- [ ] A firewall is active; unnecessary network-listening services are off.
- [ ] The account running SZM_AI is a standard (non-root) user.
- [ ] `node_modules` is installed from the committed `package-lock.json`
      (`npm ci`), not from a mutated tree.

## SZM_AI specific

- [ ] Run the security gate locally before developing:
      `python3 scripts/security/security_check.py scan --fail-on error`
- [ ] The Electron app launches **without** `--no-sandbox`. Confirm the
      launcher scripts do not pass it.
- [ ] The dev HTTP bridge (`szm_ai/desktop_bridge.py`) binds `127.0.0.1` only.
- [ ] No `.env` with real credentials is committed; local secrets live outside
      the repo.
- [ ] Any model loaded locally is verified against a sealed
      `security/models/<name>.json` entry.

## Models and data

- [ ] Model downloads go to an isolated staging directory and are sealed before
      use.
- [ ] Training datasets pass `inspect_archive` before ingestion.
- [ ] No user datasets or raw telemetry are committed.

## Secrets

- [ ] `git log -p` does not reveal committed credentials (rotate any that
      appear, even in history).
- [ ] GitHub tokens are fine-grained and least-privilege.

## Recovery

- [ ] A backup of the repository, lockfiles and sealed model entries exists and
      is restorable.
- [ ] The incident-response channel is known (see
      [INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md)).

## Reminder

A clean local run is **not** proof that CI checks or GitHub protections are
active. Use `scripts/security/admin_verify.py` to confirm the GitHub-side
settings.
