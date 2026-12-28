# Deployment requirements (future hardened Linux workstation)

Phase 6. Compatible SZM_AI deployment requirements for a future, maintained
Linux-based engineering workstation. These are **requirements and design
intent**, not a custom operating system — no OS is implemented in this
assignment.

The SZM Forge operating-system security architecture was reviewed for
compatibility; SZM_AI follows the same layered model: the OS provides the
baseline, and the application retains its own independent protections even when
running on a dedicated OS.

## Layered model

```
┌──────────────────────────────────────────────┐
│  SZM_AI application (Electron + szm_ai core)   │  ← independent app-level protection
├──────────────────────────────────────────────┤
│  Hardened Linux workstation (future)            │  ← verified boot, encryption, updates
└──────────────────────────────────────────────┘
```

The application must **not** assume the OS alone protects it, and the OS must
**not** be required to make the application safe. Both layers apply.

## OS-level requirements (future workstation)

### Verified boot

- Secure Boot enabled with a platform key; boot chain verified (UEFI
  Secure Boot + signed bootloader/kernel).
- Kernel lockdown / integrity enforcement where available.
- Goal: the running kernel and initramfs are the signed, expected ones.

### Encrypted storage

- Full-disk encryption (LUKS) for the OS and all data partitions.
- Separate encrypted volume for engineering data and model caches.
- Keys held by the logged-in user; no unattended plaintext at rest.

### Signed application updates

- Updates are delivered as **signed** artifacts; the updater verifies the
  signature and the manifest/inventory before applying (extend
  `release_integrity.py` to the production signing flow — see
  [SECURE_BUILD_RELEASE.md](SECURE_BUILD_RELEASE.md)).
- Updates roll back to the last verified revision on signature/manifest
  failure.
- Updates are fetched only from the approved update channel; offline operation
  is supported without weakening verification.

### Isolated model execution

- Models run in an isolated execution context (container or dedicated
  sandbox) with no network egress by default.
- `trust_remote_code=False`, `allow_pickle=False` enforced at the boundary.
- Model caches are on the encrypted volume and verified against sealed
  entries before load.

### Application sandboxing

- The Electron renderer runs with `sandbox: true`, `contextIsolation: true`,
  `nodeIntegration: false` (already implemented in `main.cjs`).
- The Electron binary itself may run under an OS-level sandbox (e.g. a
  seccomp/AppArmor profile or a sandboxed user) on the dedicated workstation.

### Rollback and update recovery

- Append-only adapter registry preserves the previous `promoted` revision as
  the rollback path (already implemented).
- Application rollback uses the previous signed release artifact.
- Recovery procedure documented in [BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md).

### Offline engineering operation

- The deterministic `szm_ai` core and the Electron desktop app operate fully
  offline; no network is required for engineering work.
- The dev HTTP bridge is loopback-only and optional.
- Model acquisition is the only network-touching step and is explicitly
  authorized, revision-pinned and integrity-verified.

## Application-level protection (must remain independent)

These already-implemented controls must survive deployment on the dedicated OS:

- Electron hardening (context isolation, sandbox, navigation, permissions,
  CSP, typed IPC, sender validation) — see `main.cjs`.
- Capability-gated command execution — see `szm_ai/security.py` and the legacy
  executor.
- Model acquisition policy (approved sources, immutable revisions, safe
  formats, integrity) — see `szm_ai/security.py`.
- Supply-chain controls (lockfiles, integrity, indicator detection) — see
  `scripts/security/`.
- False-release prevention (deterministic core, inspection-first assembly).

## Compatibility with SZM Forge

SZM Forge uses the same layered model and the same security primitives
(`szm_security.py`, the policy JSON, the capability gate). SZM_AI deployment
requirements are compatible: both expect a hardened host with verified boot and
encryption, and both keep application-level protection independent of the OS.

## What this document is not

- It is **not** an implementation of a custom operating system.
- It is **not** a claim that any of these OS-level protections are active today
  — they are future release qualification (🔜) until the workstation is built
  and verified.
- It does not replace the software controls in this repository.
