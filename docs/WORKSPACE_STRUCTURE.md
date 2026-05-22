# Workspace structure

Organization-wide tree for **RAG Studio**: grouping nodes and **collections** (document libraries), each bound to a `project_id` and its own index.

## Artifacts

| File | Role |
|------|------|
| `projects/_workspace/workspace.yaml` | Org name, storage profile, structure tree + schema |
| `projects/_workspace/platform.design.yaml` | Platform builder canvas (compile target) |
| `projects/<project_id>/kb.project.yaml` | Per-collection runnable manifest |
| `projects/<project_id>/library.design.yaml` | Per-library pipeline design |

Each **collection** (or `library` node in flexible mode) binds to one `project_id` with its own data folder and `vector_db/`.

## Structure modes

### Fixed hierarchy (default sample)

When `workspace.yaml` uses schema version 1 or a rigid child map:

| Type | Allowed children | Holds documents |
|------|------------------|-----------------|
| `organization` | `division` | No |
| `division` | `team` | No |
| `team` | `collection` | No |
| `collection` | — | Yes (via `project_id`) |

### Flexible tree (product vision)

When `structure.schema` is present in `workspace.yaml` (schema version 2+), the kernel validates with `validate_workspace_flexible()`:

- Exactly one root node.
- **Library types** (default: `collection`, `library`) are the only nodes that bind `project_id` and hold documents.
- **Grouping nodes** can use any type listed in `structure.schema.node_types` (not only division/team).
- Collections may live directly under the organization or nested arbitrarily under grouping nodes.

Example (valid in flexible mode):

```text
Acme Corp (organization)
├── Proposals (collection)
└── Sales (division)
    └── APAC (team)
        └── RFP 2025 (collection)
```

Compile from the Platform builder **Organization** block sets `structure.schema` when using the default platform template.

## API (`/api/workspace`)

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/structure` | Tree + per-library summaries (chunk count, last indexed) |
| POST | `/structure/nodes` | Add node (`type`, `parent_id`, optional `project_id`, `search_stack`) |
| PATCH | `/structure/nodes/{id}` | Rename, tags, sort order |
| POST | `/structure/nodes/{id}/move` | Reparent or reorder |
| DELETE | `/structure/nodes/{id}` | `cascade`, `hard_project` query flags |
| PATCH | `/organization` | Org display name, storage profile |
| POST | `/search` | Scoped search across descendant collections |

### Scoped search (`POST /search`)

Fan-out hybrid retrieval under a grouping node or the whole org. Implemented in `local_rag.workspace.scoped_search.execute_scoped_search`.

Request body:

```json
{
  "query": "data retention policy",
  "scope_node_id": "node-abc123",
  "max_results": 5,
  "filter_source": "",
  "filter_doc_type": "",
  "filter_team": "",
  "filter_doc_year": "",
  "filter_corpus_type": "",
  "filter_business_unit": ""
}
```

Response includes merged hits with `project_id` per result. Filters apply on the dense vector path; BM25 does not honor Chroma `where` until a separate kernel fix lands.

**Product UI:** `StudioTryConnect.jsx` can call this API; the main **Libraries → Operate** flow uses per-project test-search unless scoped UI is enabled.

## Delete semantics

| Action | Tree | `projects/<id>/` on disk |
|--------|------|--------------------------|
| Delete group (empty) | Node removed | — |
| Delete collection (default) | Node removed | Kept (archive) |
| Delete collection + `hard_project=true` | Node removed | Folder deleted |

## Migration

On first load, if `workspace.yaml` is missing, existing `list_projects()` entries may be adopted under a default org branch with one collection per project.

## RBAC (future)

Optional `permissions` on nodes is reserved; APIs accept scope ids but do not enforce access in v1.

## See also

- [RAG_BUILDER.md](RAG_BUILDER.md)
- [RAG_STUDIO.md](RAG_STUDIO.md)
- [PRODUCT_VISION.md](PRODUCT_VISION.md) §4.2 (free tree)
