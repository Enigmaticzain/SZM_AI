# Backup and recovery

How SZM_AI backs up and recovers security-relevant state.

## What to back up

- **Source code and policy** — the repository itself, including
  `security/`, `scripts/security/`, `tests/security/`, `SECURITY.md` and the
  IPC schemas.
- **Lockfiles** — `package-lock.json` and pinned requirements, so dependency
  state is reproducible.
- **Model registry entries** — `security/models/*.json` (sealed hashes), so a
  verified model can be re-acquired and re-verified.
- **Adapter registry** — `training/results/*/checkpoints/registry.json`
  (append-only), so the rollback path is preserved.
- **Evaluation baselines** — `evaluation/*.json` benchmarks and blind prompt
  hashes.

## Backup rules

- Back up to a location with its own access control, separate from the primary
  checkout.
- Verify backups are restorable (test recovery periodically).
- Never store backups in a location that also holds live credentials without
  separate encryption.
- Treat backups as sensitive: they may contain policy, hashes and metadata.

## Recovery

- **Repository** — restore from the tagged commit; the security gate and
  regression tests verify integrity.
- **Dependencies** — reinstall from the committed lockfile (`npm ci`); verify
  integrity hashes and re-run the Shai-Hulud indicator scan.
- **Models** — re-acquire from the recorded immutable revision and re-verify
  against the sealed `sha256` entries. Never load an unverified model.
- **Adapters** — the registry is append-only; the previous `promoted` revision
  is the rollback path. Quarantined/rejected adapters are never auto-loaded.

## Rollback

- Application rollback uses the previous verified release artifact (signed
  manifest + inventory). See [SECURE_BUILD_RELEASE.md](SECURE_BUILD_RELEASE.md).
- Model/adapter rollback uses the append-only registry: re-point `latest_promoted`
  to the previous verified revision.

## Disaster recovery checklist

1. Restore the repository from the last verified commit.
2. Reinstall dependencies from the lockfile; run the security gate.
3. Re-verify any locally loaded models against the sealed entries.
4. Re-run the full test suite and the security regression tests.
5. Rotate any credentials that may have been exposed during the incident.
