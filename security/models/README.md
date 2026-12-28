# Model registry

Every external AI model asset that SZM_AI may load must be described by an
entry in this directory **before** it is loaded. Entries are sealed with
per-file `sha256` and byte size, and verified before use.

## Entry schema

Copy `template.json` to `<asset-name>.json` and fill every field from the
upstream source page:

| Field | Required | Notes |
|---|---|---|
| `id` | yes | `publisher/model-name` |
| `source` | yes | One of `huggingface`, `hf`, `ollama-local`, `local-file` |
| `source_url` | yes | Upstream page URL |
| `revision` | yes | Immutable 40-char commit SHA (no floating refs) |
| `license` | yes | SPDX-style licence |
| `format` | yes | `safetensors` / `gguf` / `onnx` / `json` / `txt` / `md` |
| `files` | yes | `[{path, sha256, bytes}]` — filled by `seal` |
| `permission_class` | yes | `read-only-inference` / `local-fine-tune` / `evaluation-only` |
| `trust_remote_code` | yes | Must be `false` |
| `allow_pickle` | yes | Must be `false` |
| `review` | yes | `{status, owner, reviewed_on, notes}` |

## Workflow

1. Download the asset into an **isolated staging directory** (never the repo
   or a sensitive location).
2. Fill the entry fields (without `files`).
3. Seal the hashes:

   ```bash
   python3 scripts/security/model_registry.py seal security/models/<name>.json <staging-dir> --write
   ```

4. Verify before any load:

   ```bash
   python3 scripts/security/model_registry.py verify security/models/<name>.json <staging-dir>
   ```

5. Mark `review.status` = `approved` with the reviewing owner and date **only
   after** verification passes and the licence/revision are confirmed.

## Rules

- No floating revisions. No `trust_remote_code: true` without an owner-approved
  exception.
- Rejected formats (`pkl`, `pickle`, `pt`, `h5`, …) are never registered.
- The desktop application does not auto-load models; entries here describe
  assets for explicit, reviewed integrations only.

See [docs/security/AI_MODEL_ACQUISITION.md](../../docs/security/AI_MODEL_ACQUISITION.md).
