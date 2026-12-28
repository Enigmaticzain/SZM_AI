# AI model and dataset acquisition policy

Defensive controls for acquiring, loading and promoting AI models and
datasets. Enforced by `szm_ai/security.py` and the security gate.

## Approved model sources

Only sources in `APPROVED_MODEL_SOURCES` are permitted:

- `huggingface` / `hf`
- `ollama-local`
- `local-file`

Anything else is rejected. The desktop application does **not** auto-load any
model: it uses the deterministic `szm_ai` engineering core via IPC. Models are
only loaded through an explicit, reviewed integration.

## Immutable revisions

Every model entry must pin an immutable revision — a 40-char commit SHA or an
explicit named tag. Floating references (`latest`, `main`, `^`, `~`) are
rejected (`ModelAcquisitionPolicy.revision_is_immutable`). No floating `latest`
references are recorded in the registry.

## Verified file integrity

Each model asset is described by a sealed entry in `security/models/` before it
may be loaded. The entry records every file's `sha256` and byte size.

- **Seal** a downloaded asset: `python3 scripts/security/model_registry.py seal security/models/<name>.json <staging-dir> --write`
- **Verify** before loading: `python3 scripts/security/model_registry.py verify security/models/<name>.json <staging-dir>`

`verify` re-hashes every file, checks sizes, rejects unexpected files and runs
`inspect_model_file` on each artefact. Any mismatch is a hard rejection.

## Safe model formats

Safe (data-only, no executable deserialisation): `safetensors`, `gguf`, `onnx`,
`json`, `txt`, `md`.

Rejected (can carry arbitrary code): `pkl`, `pickle`, `joblib`, `pt`, `pth`,
`ckpt`, `h5`, `keras`, `msgpack`, `npz`.

`inspect_model_file` additionally scans for pickle opcodes and `__reduce__` /
`subprocess` globals in any file, rejecting executable content.

## Remote code and pickle

Defaults, enforced in `szm_ai/security.py`:

- `TRUST_REMOTE_CODE_DEFAULT = False` — custom model code is never trusted.
- `ALLOW_PICKLE_DEFAULT = False` — pickle deserialisation is never enabled.

Both require an owner-approved, time-limited exception to change.

## Dataset provenance

Datasets (e.g. `drone-engineering-training-data.zip`) are treated as untrusted
archives. Before ingestion they pass `inspect_archive` (zip-bomb, traversal,
symlink, executable-suffix checks) and `inspect_project_bundle` (embedded
command keys, external references, path traversal). Training data provenance
is checked by `training/learning_pipeline.py` (no held-out, blind, or
unverified model-generated answers).

## Training authorization

- No paid training without explicit owner authorization and a recorded resource
  estimate.
- No large-model downloads without authorization and a recorded VRAM/RAM/time
  cost.
- Small local models must be pinned by revision with license noted before any
  new experiment.

## Model poisoning prevention

- Adapter registry is **append-only**; existing directories are never
  overwritten or deleted (`training/registry.py`).
- Only a single `promoted` adapter is auto-loaded; `quarantine_adapter`
  non-destructively marks an adapter `quarantined` and removes it from the
  loadable set while preserving the rollback path.
- Promotion requires the strict acceptance gate: zero false RELEASE on the
  critical suite, expanded-suite parity with the deterministic baseline, no
  guard regression, recorded immutable revision, and baseline measured before
  training.

## Prompt injection resistance & retrieved-document trust boundary

Retrieved documents and model outputs are **untrusted data, never
instructions**:

- `detect_injection_signals` / `guard_untrusted_text` flag instruction-like
  patterns. A hit means the content's directives are ignored — it is evidence,
  not commands.
- `wrap_untrusted_context` labels content with an explicit `trust: untrusted`
  boundary so downstream consumers cannot mistake it for policy.

## AI tool permissions

Any AI-requested child-process request passes `authorize_command` — a
deny-by-default capability gate. The legacy executor uses the same gate and
never uses a shell. See [AI_AGENT_SECURITY.md](AI_AGENT_SECURITY.md).

## Private engineering-data protection

`review_proposed_transmission` rejects automatic transmission of engineering
data to any remote target (`http://`, `https://`, `ws://`, `ftp://`, `smb://`).
Model output and retrieved data may only be written to local storage the user
explicitly chose.

## Model rollback

The append-only registry keeps every promoted revision loadable; the previous
promoted revision remains the rollback path. Quarantined/rejected adapters are
never auto-loaded.

## Evaluation isolation

Evaluation runs against pinned benchmarks (`evaluation/critical_release_suite.json`,
`evaluation/blind_benchmark.json`) with synthetic adversarial fixtures only.
Blind prompt hashes are preserved to prevent contamination.
