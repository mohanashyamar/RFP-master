# Retrieval pipeline contract (kernel)

> Search entry points: `execute_retrieval()` / `execute_retrieval_strict()` and
> `execute_scoped_search()` for multiple collections in one org.
>
> Ingest: [`INGEST_PIPELINE.md`](INGEST_PIPELINE.md). Product scope: [`REQUIREMENTS.md`](REQUIREMENTS.md) §6.

## Single-collection search

```
execute_retrieval(query, max_results, where?, ctx?)
  → expand query variants
  → hybrid search (Chroma dense + BM25 when sidecar loaded)
  → rerank (or vector-score fallback)
  → confidence gate (+ optional rescue pass)
  → RetrievalOutcome
```

| API | When to use |
|-----|-------------|
| `execute_retrieval()` | MCP, generate, scoped search — maps `KBNotReadyError` / `EmptyKBError` to status |
| `execute_retrieval_strict()` | HTTP `POST /api/search` — re-raises typed errors for **503** |

### Status values

| Status | Meaning |
|--------|---------|
| `ok` | Hits passed confidence gate |
| `no_match` | No hits, below threshold, or empty query |
| `retrieval_error` | All query variants failed |
| `kb_not_ready` | Vector store not loaded (`execute_retrieval` only) |
| `empty_kb` | Store loaded but zero chunks |

### Reranker not ready

If the reranker reports not ready or `rerank()` throws, results are ordered by **vector
score** (`_rerank_with_fallback`). The request does not fail.

### Bad reranker plugin output

If `rerank()` returns a non-list, retrieval raises `PluginContractViolation`.

### Empty query

Whitespace-only queries return `no_match` with message `"Query is empty."`

### Search during ingest

Ingest and search may overlap on the same collection. Results can be **partial** until
ingest completes and the store reloads (KB revision marker on disk).

### Reload after ingest

`sync_vectorstore_if_kb_rebuilt_externally()` / `vectorstore.load()` picks up a new
revision when another process finished ingest.

---

## Hybrid search (vector + BM25)

- **Dense:** Chroma similarity per query variant.
- **Sparse:** BM25 sidecar (`bm25_corpus.json` under the org `vector_db`) when loaded.
- **Fusion:** weighted reciprocal rank fusion (RRF) per variant.

| What if | Behavior |
|---------|----------|
| BM25 file missing | **Vector-only**; sparse leg is empty |
| Chunks exist but BM25 not loaded (e.g. cancel before BM25 step) | Search works; `RetrievalMetadata.bm25_stale=true` |
| One variant throws | `variant_failures` incremented; other variants still contribute |

BM25 absence alone does **not** increment `variant_failures` (only thrown errors do).

---

## Scoped search (org / division / team / many collections)

```
execute_scoped_search(project_ids, query, max_results, where?, scope_node_id?)
  → validate org (one org only)
  → build_chroma_where(project_ids=[…])
  → one execute_retrieval() on org vector DB
```

| Status | Meaning |
|--------|---------|
| `scope_not_found` | `scope_node_id` points at a deleted tree node |
| `empty_scope` | No collections in scope |
| `kb_not_ready` | Store not loaded (aligned with single search) |
| `empty_kb` | Scoped collections have no chunks |
| `ok` / `no_match` / `retrieval_error` | From `execute_retrieval` |

Each `ScopedSearchHit.project_id` comes from `SearchResult.project_id` (chunk metadata).
If metadata is empty and only one collection is in scope, that collection id is used.

### `max_workers` / `per_project_max`

**Not used.** Scoped search is **one retrieval pass** with a combined metadata filter.
Parameters are reserved for a possible future per-collection fan-out.

### Org isolation

- `project_ids` spanning more than one org → `OrgIsolationError`.
- Chroma `where` includes only the scoped `project_id` list — chunks from other
  collections in the same org but outside scope are not returned.

---

## Generation coupling

`GenerationPipeline` skips the LLM when retrieval status is in
`empty_kb`, `no_match`, `retrieval_error`, or `kb_not_ready`.

Scoped generate (`prepare_scoped_generate` / `stream_scoped_answer`) treats
`scope_not_found`, `empty_scope`, and the same retrieval failures consistently (fallback
answer, no LLM).

---

## API (product)

| Route | Behavior |
|-------|----------|
| `POST /api/search` | `execute_retrieval_strict`; 503 when not ready / empty |
| `POST /api/organizations/{org_id}/search` | `execute_scoped_search` |
| `POST /api/organizations/{org_id}/generate` | Scoped search + generate |

---

## Tests

`tests/test_retrieval_parts_a_e.py`, `tests/test_retrieval_errors.py`,
`tests/test_framework_gaps.py`, `tests/test_scoped_search_preload.py`
