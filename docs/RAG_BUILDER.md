# RAG Builder

Visual design studio for the hybrid platform: **one org-level canvas** plus **per-library pipelines**.

## Surfaces

| Tab | Purpose |
|-----|---------|
| **Platform builder** | Search database, organization structure, default indexing/reranking models, API credentials |
| **Libraries** | Pick a document library → **Operate** (upload, test) or **Pipeline** (library canvas) |

## Artifacts

| File | Role |
|------|------|
| `projects/_workspace/platform.design.yaml` | Platform canvas + block configs |
| `projects/_workspace/workspace.yaml` | Compiled organization tree |
| `projects/<id>/library.design.yaml` | Per-library pipeline design |
| `projects/<id>/kb.project.yaml` | Compiled runnable manifest |

## API

Prefix: `/api/builder` — design CRUD, compile, models, credentials, templates.

Compile flow:

1. Save platform design → **Compile** (writes `workspace.yaml` + library manifests).
2. Open library → **Save & compile** → **Apply** before ingest.

## Models

- **Offline:** `models/catalog.json` (curated local models).
- **Online:** add a credential, then `GET /api/builder/models?source=provider&credential_id=...`.

## Structure flexibility

Platform design `structure` block supports custom `node_types` and `library_types` (e.g. `collection`, `library`). Library nodes must have a unique `project_id`.

## Limitations (v1)

- Qdrant block is blocked until kernel backend ships.
- Library canvas is declarative (no branching triggers).
- RBAC not enforced.

See [WORKSPACE_STRUCTURE.md](WORKSPACE_STRUCTURE.md) and [CONFIGURATION.md](CONFIGURATION.md).
