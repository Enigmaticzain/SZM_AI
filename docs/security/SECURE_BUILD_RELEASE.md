# Secure build and release

How SZM_AI builds and verifies release artifacts. The staging implementation is
`scripts/security/release_integrity.py`.

## Staging integrity (implemented)

`release_integrity.py` provides three read-only-ish operations using a
**disposable local key pair** so the pipeline can be exercised end to end
without touching production signing authority:

- **`keygen <dir>`** — create a disposable RSA key pair (refuses to overwrite).
- **`seal <artifact_dir> <out_dir> [--private-key …]`** — write an
  `artifact-manifest.json` (per-file sha256 + size), an `artifact-inventory.json`,
  and an optional detached signature. Records the SBOM status truthfully
  (generated only if a CycloneDX tool is present; never fabricated).
- **`verify <artifact_dir> <out_dir> [--public-key …]`** — verify the
  signature, the manifest hashes and the inventory. Any modification, missing
  file, added file or path escape is a failure.

```bash
python3 scripts/security/release_integrity.py keygen /tmp/release-keys
python3 scripts/security/release_integrity.py seal dist /tmp/release-out --private-key /tmp/release-keys/release-signing.key --build-id b1 --commit "$(git rev-parse HEAD)"
python3 scripts/security/release_integrity.py verify dist /tmp/release-out --public-key /tmp/release-keys/release-signing.pub
```

## What is NOT production signing

The staging key is disposable. Production release requirements (future
qualification, 🔜):

- Keyless OIDC signing or hardware-backed signing in a protected environment.
- A published, verifiable public key.
- Signed application **updates** verified before apply (see
  [DEPLOYMENT_REQUIREMENTS.md](DEPLOYMENT_REQUIREMENTS.md)).
- Protected releases / tag protection on GitHub (admin-only, see
  [ADMIN_SETUP_CHECKLIST.md](ADMIN_SETUP_CHECKLIST.md)).

## Build hygiene

- Builds run in isolated CI with `contents: read` and SHA-pinned actions.
- No unreviewed generated code or build artifacts are executed.
- The SBOM/inventory is recorded so a reviewer can see exactly what shipped.

## Rules

- Never ship an unsigned or unverifiable artifact.
- Never execute a downloaded build artifact before integrity verification.
- Record the exact build commit and build id in the manifest.
