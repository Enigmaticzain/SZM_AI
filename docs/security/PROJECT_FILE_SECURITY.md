# Project file and archive security

How SZM_AI treats untrusted project files, engineering assets and dataset
archives. Project files are **untrusted input**: nothing in them is executed.

## Validation

`scripts/security/szm_security.py` provides two inspectors used before any
project content is loaded:

- **`inspect_archive(path)`** — inspects a zip/tar without extracting it.
  Rejects: zip bombs (entry count, total size, expansion ratio), path
  traversal (`..`, absolute, drive letters, UNC), symlink entries, oversized
  entries, and warns on executable/deserialisation suffixes.
- **`inspect_project_bundle(path)`** — validates a `.json`/`.szm` document or a
  `.zip` bundle. Rejects embedded executable-behaviour keys (`command`, `exec`,
  `shell`, `script`, `entrypoint`, …), external references (`http://`,
  `file://`, `git+`, …), path traversal, NUL bytes and invalid JSON.

## CLI

```bash
python3 scripts/security/security_check.py inspect-archive dataset.zip
python3 scripts/security/security_check.py inspect-project project.szm
```

Both exit non-zero on rejection.

## Allowed file types

Project bundles may only contain data/asset suffixes (`.json`, `.dxf`,
`.step`, `.stl`, `.png`, `.safetensors`, `.gguf`, …). Executable suffixes
(`.exe`, `.sh`, `.py`, `.js`, `.pkl`, …) are flagged.

## Dataset acquisition

The `drone-engineering-training-data.zip` archive is treated as untrusted.
Before ingestion it passes `inspect_archive`. Training-data provenance is
checked by `training/learning_pipeline.py`.

## Rules

- Never execute, import or shell out to a downloaded project file.
- Never auto-extract an archive into a sensitive location.
- Bound sizes and entry counts before parsing.
- Treat any path or command embedded in a project file as hostile.
