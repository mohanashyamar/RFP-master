# local_rag — RAG Framework Requirements

> **Target state** for the `local_rag` retrieval-augmented generation framework.
> Use this document to review scope and identify gaps before implementation.
> When code and this doc disagree during build, **this doc wins** until explicitly updated.

**How to read this doc**

| Section | Purpose |
|---------|---------|
| [Invariants](#framework-invariants-non-negotiable) | Rules the framework must never violate |
| [§1–§10](#1-ingest-pipeline) | User stories by capability area |
| [§9](#9-hierarchy-change-scenarios-structure--index-alignment) | Structure ↔ index alignment (moves, deletes, tags) |
| [§11](#11-scenario-catalog-what-if-analysis) | **What-if catalog** — edge cases across the framework |
| [Checklist](#acceptance-checklist) | Acceptance pass / fail |

---

## Implementation status

This document is the **target state**.  The table below marks how far each section is today,
using real function and type names found in the codebase.  Update it as gaps close.

| Section | Capability | Status | Real names / Gap notes |
|---------|-----------|--------|------------------------|
| §1 | Ingest pipeline | **Done** (iter 1) | Unified `IngestPipeline` entry; multi-file batch; staging-relative `metadata.source`; file skip + size limits; `sweep_removed_sources` opt-in |
| §2 | Retrieval | **Done** | `execute_retrieval()` + scoped search; reranker fallback; `scope_not_found`; [`RETRIEVAL_PIPELINE.md`](RETRIEVAL_PIPELINE.md) — `tests/test_retrieval_parts_a_e.py` |
| §3 | Generation | **Done** | `GenerationPipeline`; `generation_error` status; scoped stream LLM guard — `tests/test_generation_parts_a_e.py` |
| §4 | Plugin system | **Done** | Idempotent `load_plugins()` / `register_builtin_plugins()`; `DuplicatePluginError`; parser + rerank `PluginContractViolation` |
| §5 | Project manifest | **Partial** | Round-trip + `validate_project()`; `ManifestVersionTooNew` on load when `schema_version` too high — **gap:** no auto-migration above v1 |
| §6 | Model management | **Partial** | `ensure_local_models()`; `ModelIntegrityError` via `assert_model_integrity()` — **gap:** partial download rollback |
| §7 | Workspace / org | **Done** | `assert_parent_in_org` uses active org; cross-org `move_node()` → `OrgIsolationError`; metadata stale |
| §8 | Observability | **Done** | `probe_health()`; `/api/health` merges kernel probe + `kernel_started` |
| §9 | Hierarchy changes | **Mostly done** | `move_node()` + `retag_project_ids()` / `mark_metadata_stale()`; `delete_node()` + `purge_project_chunks()` (errors propagate); ingest/structure lock |
| §10 | CLI | **Partial** | `local-rag`: `search`, `generate`, `project list/validate` + `--json`; `ingest` prints `+added -deleted =unchanged …` — **gap:** `--json` not on all commands |

See also [FRAMEWORK_GAP_MATRIX.md](FRAMEWORK_GAP_MATRIX.md) (G01–G23).

---

## Framework invariants (non‑negotiable)

### Org isolation is a framework responsibility — not the caller's

The framework must enforce org boundaries internally.  Callers passing the wrong `org_id`
must receive an error, not wrong data.

| Must never happen | Example |
|-------------------|---------|
| Retrieval returns chunks from a different org | `execute_retrieval()` with a manifest bound to org A surfaces a chunk with `metadata.org_id == "B"` |
| Ingest writes to the wrong org's store | Ingest for org A writes to org B's vector DB path |
| Delete removes another org's chunks | `delete_node()` purges chunks for a project belonging to a different org |
| Any data operation silently defaults to "all orgs" when `org_id` is absent | **Partial gap:** `require_org_id()` / `assert_project_in_org()` enforce when org context is required; `assert_node_in_org()` still skips when `org_id=None` |

*Today's error type for org violations: `OrgIsolationError(ValueError)` in `org/isolation.py`.*

### Per-file failures must not abort the batch

A single bad file (unreadable, unsupported, oversized) must not cancel ingest for the rest
of the batch.  Failed files are reported in `IngestResult.errors` — not raised as exceptions.

### Public interfaces are stable

Functions, return-type field names, and raised exception types exported from `local_rag.*`
public namespaces are **stable across minor versions**.  Renaming or removing them requires
a deprecation notice and a migration path.

---

## Core vision

> As a developer, I want to build a RAG-powered application by pointing `local_rag` at my
> documents and getting retrieval, generation, and workspace management out of the box —
> with clear extension points for custom parsers, models, and ranking strategies, and
> predictable behavior at every failure boundary.

---

## 1. Ingest pipeline

*The framework user who runs ingest is a developer or operator adding documents to a
collection so they become searchable.*

**As a framework user, I want to:**

- Call `IngestPipeline.from_context(ctx).run(files, clean_first, formats, on_progress)` and
  receive an `IngestResult(added, deleted, unchanged, quarantined, errors, elapsed_ms)` — with
  no unhandled exception for per-file parse failures.

- Run **incremental ingest**: on a second run, only new or changed files are re-processed;
  unchanged files produce no new writes and do not alter existing chunks.

- Have **per-file failure isolation**: if one file fails to parse, the framework logs the
  failure and continues with remaining files; the result's `errors` list reports each failure.

- Receive **progress callbacks** at meaningful intervals via `on_progress(phase, completed, total)`
  so I can show the user what is happening during a long ingest.

- Run ingest on **two different projects concurrently** without corruption — each project's
  chunks are isolated and a structure move on the same project is blocked until ingest finishes.

- Call **clean ingest** (`clean_first=True`) and have the existing index wiped before new
  chunks are written — with backup and rollback on failure via `prepare_clean_rebuild()` /
  `CleanFirstGuard` in `ingest/clean_rebuild.py`.
  *(Target: fully transactional wipe for very large collections; rollback copies in batches.)*

- Have the framework **deduplicate** by file: re-ingesting an unchanged file replaces only
  that file's chunks, leaving all other chunks untouched.

- Have a typed **`DimensionMismatch`** error raised before any chunk is written if the
  embedding model returns a different vector dimension than the existing index
  (`ingest/dimension_guard.py` on additive ingest).

**Ingest consistency (implemented):**

- Per-file Chroma writes use **add-then-delete** with rollback of new IDs on embed failure
  ([`ingest/incremental_transaction.py`](ingest/incremental_transaction.py)).
- **Operator cancel** rebuilds BM25 for chunks committed before cancel; clean-first backup
  collections are discarded ([`ingest/build_db.py`](ingest/build_db.py)).
- **`metadata.source`** uses staging-relative paths by default; legacy basename lookup is
  opt-in via `INGEST_LEGACY_BASENAME_SOURCE_KEYS`.
- **Sweep** removes orphan chunks and prunes matching rows in `ingest_state.json`.
- **`dry_run=True`** on `build_database` / `IngestPipeline.run` diffs without Chroma/BM25 writes.
- **`require_org_id()`** runs inside `build_database`, not only via `IngestPipeline`.
- **Duplicate `content_hash`** within one file prunes excess Chroma IDs instead of leaving ghost chunks.
- **Cancel** emits `on_progress("cancelled", …)` and bumps the KB revision marker when chunks changed.
- **Folder connector** enables sweep by default and returns `IngestResult`.

*Edge cases: [§11.1](#111-ingest-edge-cases).*

---

## 2. Retrieval

*Retrieval is the core capability — finding the most relevant chunks for a query.*

**As a framework user, I want to:**

- Call `execute_retrieval(query, max_results, where, ctx)` and always receive a
  `RetrievalOutcome(status, message, results, metadata, traces)` — never an unhandled exception
  for `KBNotReadyError` or `EmptyKBError` (both are caught and converted to structured outcomes).

- Use `execute_retrieval_strict()` when I want to distinguish `KBNotReadyError` /
  `EmptyKBError` for HTTP 503 routing.

- Have `outcome.status` always be one of: `"ok"`, `"no_match"`, `"retrieval_error"`,
  `"kb_not_ready"`, `"empty_kb"`.

- Have `outcome.metadata` carry `variant_count`, `variant_failures`, `candidate_count`,
  `rerank_count`, `source_count`, `retrieval_ms`, `rerank_ms`, `total_ms`, `top_score`,
  `used_rescue` on every return.

- Have `execute_scoped_search(project_ids, query, max_results, where)` return a
  `ScopedSearchOutcome(status, message, hits, project_ids, summary)` where each
  `ScopedSearchHit` carries `project_id` and `result: SearchResult`.
  Scoped statuses include `"empty_scope"` when no collections are in scope (distinct from
  `"no_match"` when the index has no hits).

- Have the framework raise `OrgIsolationError` if the `project_ids` in a scoped search
  span more than one organisation.

- Have scoped search return `scope_not_found` when `scope_node_id` points at a deleted node.

- Have retrieval **degrade gracefully** when the reranker model is not ready — fall back to
  vector-score ordering (`_rerank_with_fallback` in `retrieval/__init__.py`).

- Have wrong reranker return types raise `PluginContractViolation` at the rerank boundary.

- See [`RETRIEVAL_PIPELINE.md`](RETRIEVAL_PIPELINE.md) for end-to-end search behavior.

*Edge cases: [§11.2](#112-retrieval-edge-cases).*

---

## 3. Generation

*Generation combines retrieval with an LLM to produce an answer grounded in the knowledge base.*

**As a framework user, I want to:**

- Call `GenerationPipeline(manifest, ctx=ctx).retrieve_and_generate(question, max_results, where)`
  and receive a `GenerateResult(question, answer, outcome, context, generation_ms, citations)`.

- Use streaming: `GenerationPipeline.stream_generate(question, max_results, where)` returns an
  `AsyncIterator[str]` of tokens.

- Have generation return a structured result (not raise) when retrieval status is
  `"empty_kb"`, `"no_match"`, `"retrieval_error"`, or `"kb_not_ready"` — answer is set to a
  default fallback string, LLM is not called.

- Have LLM unavailability return a structured error result (`"Generation failed: …"`)
  rather than propagating a bare exception to my application.

- Configure the **prompt template** per project via the manifest `generation` block — without
  changing framework code.

- Have **one retrieval pass per generate call** — both `retrieve_and_generate()` and
  `stream_generate()` call `execute_retrieval()` once and share that result.

*Edge cases: [§11.3](#113-generation-edge-cases).*

---

## 4. Plugin and extension system

*Plugin authors extend the framework with custom parsers, chunkers, embedding providers,
rerankers, LLM clients, context formatters, and query expanders.*

**As a plugin author, I want to:**

- Register an implementation via an entry point in one of the groups:
  `local_rag.parsers`, `local_rag.backends`, `local_rag.rerankers`, `local_rag.llm_providers`.

- Have a plugin that raises during `ep.load()` be skipped with a logged warning — other
  plugins continue loading normally.  *(Implemented: `except Exception` per entry point.)*

- Have a plugin that returns the wrong type from a contract method cause a clear
  `PluginContractViolation` error (with plugin name and method name) rather than a
  confusing downstream `AttributeError`.
  *(Gap: no contract-validation layer exists.)*

- Have duplicate name registration raise `DuplicatePluginError` rather than silently
  overwriting the previous registration.
  *(Gap: not implemented — last registration wins silently.)*

- Call `register_builtin_plugins()` or `load_plugins()` once at startup and have all
  registered implementations available for the rest of the process lifetime.

*Edge cases: [§11.4](#114-plugin-system-edge-cases).*

---

## 5. Project manifest and lifecycle

*A project (collection) is the unit of configuration in the framework.*

**As a framework user, I want to:**

- Create a `ProjectManifest` with `new_project_manifest(project_id, display_name, search_stack)`
  and have `from_dict()` / `to_dict()` be fully lossless.

- Call `validate_project(manifest_dict)` and receive a `List[CompatibilityIssue]` — never a
  raised exception — so all problems are visible at once.

- Have each `CompatibilityIssue` carry `code: str`, `severity: "block"|"warn"`,
  `message: str`, `remediation: str`.

- Call `resolve_user_status(issues)` and receive one of:
  `"ready"`, `"rebuild_required"`, `"restart_required"`.
  *(Note: NOT `"ok"/"warn"/"block"` — those strings are wrong.)*

- Open a manifest written by an older framework version and have it **auto-migrated** on load.
  *(Gap: `SCHEMA_VERSION = 1` only — no migration code exists, no `ManifestVersionTooNew`.)*

- Have `load_manifest()` return `None` on a missing or invalid YAML file, never raise.

- Have `from_dict()` **ignore unknown fields** gracefully — confirmed working.

*Edge cases: [§11.5](#115-manifest-and-schema-edge-cases).*

---

## 6. Model management

*The framework manages local embedding and reranker model files.*

**As a framework user, I want to:**

- Call `download_model(model_ref)` and have the model cached at a stable path — subsequent
  calls are no-ops when the model is already present.

- Check `is_installed(model_ref)` **without any network access**.

- Call `ensure_local_models(manifest)` at startup (via `RAGApp.startup`) so that first-query
  latency does not include model load time.

- Have a failed download **roll back completely** — no partial files on disk, clear error raised.
  *(Gap: rollback-on-failure is partial.)*

- Have a content hash mismatch automatically deleted and reported as `ModelIntegrityError`.
  *(Gap: hash verification is partial.)*

*Edge cases: [§11.6](#116-model-management-edge-cases).*

---

## 7. Workspace and org hierarchy

*The workspace is the tree structure — org → division → team → collection.*

**As a framework user, I want to:**

- Use `add_node()`, `update_node()`, `move_node()`, `delete_node()` and have the workspace
  YAML updated atomically on each call.

- Have `move_node()` **block** when ingest is running on the affected project — implemented
  via `assert_structure_change_allowed_for_node()`.

- Have a cross-org move raise `OrgIsolationError` (currently raises `ValueError` with a
  cross-org message — typed exception is a gap).

- Have `move_node()` attempt `retag_project_ids()` on moved collections; fall back to
  `mark_metadata_stale()` on failure — both implemented.

- Have `delete_node()` call `purge_project_chunks()` on each removed collection —
  implemented; purge failures raise `OrgIsolationError` (not silenced).

- Have `assert_project_in_org(project_id, org_id)` raise when the project is not in the
  given org. When `org_id` is omitted, `require_org_id()` supplies the active org.
  When `org_id` is omitted, `require_org_id()` supplies the active org (same for `assert_parent_in_org`).

- Call `probe_health(ctx)` and receive `SystemHealth(started, vector_store, reranker, llm, models)`
  without any network calls or model loads.  *(Implemented; function name is `probe_health`,
  not `health_check`.)*

*Hierarchy change scenarios: [§9](#9-hierarchy-change-scenarios-structure--index-alignment).*
*Edge cases: [§11.7](#117-workspace-and-hierarchy-edge-cases).*

---

## 8. Observability and health

**As a framework user or operator, I want to:**

- Call `probe_health(ctx)` and receive a structured `SystemHealth` indicating whether the
  vector store, reranker, LLM, and local models are ready — without network calls or model loads.
  *(Implemented.)*

- Have the framework emit a log-redaction format controlled by `MCP_LOG_REDACT`
  (env var; default `"true"` — **redaction is ON by default**).
  When enabled, `format_query_for_log()` emits `sha256_16=<hash>` not the raw query.

- Have secrets stored in manifests **never appear in any log at any level**.

- Attach a `TraceCollector` to a retrieval call and receive `TraceSpan` objects covering
  query expansion, hybrid search, and reranking timing — implemented.

- Have retrieval audit JSONL written per call when enabled — implemented.

*Edge cases: [§11.8](#118-observability-edge-cases).*

---

## 9. Hierarchy change scenarios (structure ↔ index alignment)

When the workspace tree is reorganised, embeddings are not re-uploaded unless the user
explicitly re-ingests.  The framework keeps structure and index aligned.

| Layer | Source of truth | What changes on reorganise |
|-------|-----------------|----------------------------|
| **Structure** | `workspace.yaml` (nodes, `parent_id`, `org_id`, `default_tags`) | Immediate on save |
| **Collection config** | `kb.project.yaml` per project | Pipeline settings; tags optionally synced |
| **Index** | Org vector DB | Chunk metadata re-tagged or marked stale; embeddings unchanged |

**Invariant:** `project_id` does **not** change when a node moves.  Cross-org moves raise
`OrgIsolationError` / `ValueError`.

### 9.1 Move collection (same org)

| Updates immediately | Does not change |
|---------------------|-----------------|
| Node `parent_id`, `sort_order` in `workspace.yaml` | `project_id`, files on disk |
| `default_tags` recomputed from new ancestors | Chunk embeddings |
| Tree-based query scope (uses current `workspace.yaml`) | Physical org vector DB path |

| Attempted on move | Fallback if it fails |
|-------------------|---------------------|
| `retag_project_ids([project_id])` — bulk metadata update, no re-embed | `mark_metadata_stale([project_id])` — marks collection stale; shown in UI |

### 9.2 Move division or team (subtree)

All descendant collection nodes keep their `project_id`.  `default_tags` recomputed for
every collection in the moved subtree.  `retag_project_ids()` covers all affected
`project_id`s with same fallback as §9.1.

### 9.3 Rename node (display only)

Changes `display_name` in `workspace.yaml`.  If node is a library, `kb.project.yaml`
`display_name` is updated to match.  No index impact.

### 9.4 Edit `default_tags` on division or team

Descendant collection nodes are marked stale via `mark_metadata_stale()` on the
affected `project_id`s.  Operator runs Re-tag to bulk-update chunk metadata.

### 9.5 Delete collection

| Operation | Structure | Disk | Org vector DB |
|-----------|-----------|------|---------------|
| Unlink (`cascade=False`) | Remove node | Keep files | `purge_project_chunks()` called; failure raises |
| Hard delete (`hard_project=True`) | Remove node | Delete project folder | `purge_project_chunks()` called; failure raises |

*Target gap: operator recovery when purge fails mid-cascade (orphaned chunks) — errors propagate today.*

### 9.6 Delete division or team

- **Without `cascade=True`**: raises `ValueError` if the node has children — operator must
  move or delete children first.
- **With `cascade=True`**: deletes or unlinks all descendant collections recursively with
  the same rules as §9.5.

Cannot delete the org root node.

### 9.7 Ingest and query during hierarchy edits

| Situation | Required behavior |
|-----------|-------------------|
| Ingest running on collection A | `move_node(A)` raises `ValueError("Ingest is running…")` via `assert_structure_change_allowed_for_node()` |
| Query during move | Allowed; scope uses tree state at request time |
| Warm cache | Move does not require framework restart |

### 9.8 Re-tag and re-ingest policies

| Action | When | Effect |
|--------|------|--------|
| **Re-tag** (attempted automatically) | On `move_node()` | `retag_project_ids()` bulk-updates chunk metadata from current tree; no re-embed |
| **Re-ingest collection** | Chunking / embedding changed or sources changed | Rebuild chunks for that `project_id` only |
| **Re-index org** | Org-wide embedding model change | Explicit warning; affects all collections in org |

---

## 10. CLI

*Developers and operators use the CLI to ingest documents and manage workspace.*

**Current CLI (`local-rag`) — what exists today:**

| Command | What it does |
|---------|-------------|
| `local-rag init <name>` | Scaffold `apps/<name>/` from templates |
| `local-rag ingest --path <folder> [--clean]` | Run ingest; prints "Ingested N path(s)" — no result breakdown |
| `local-rag connector folder --source <dir> --staging <dir>` | Stage from folder and ingest |
| `local-rag workspace migrate` | Migrate `workspace.yaml` to schema v3 |
| `local-rag workspace sync-projects [--org-id] [--migrate-legacy]` | Attach orphan disk projects to workspace |
| `local-rag workspace migrate-org <org_id>` | Copy per-project Chroma data into org store |
| `local-rag status` | Show vectorstore readiness and chunk count |
| `local-rag search "<query>" --project <id> [--top-k N] [--json]` | Scoped search via `execute_scoped_search` |
| `local-rag generate "<question>" --project <id> [--json]` | `GenerationPipeline.retrieve_and_generate` |
| `local-rag project list [--json]` | List projects in active org |
| `local-rag project validate <id> [--json]` | `validate_project()` compatibility issues |

**Gaps — what the framework CLI still needs:**

- `local-rag ingest` should print `+added -deleted =unchanged quarantined=N errors=N` from
  `IngestResult`, not just a file count.

- Universal `--json` flag on **every** command (`ingest`, `status`, workspace subcommands) —
  today only on `search`, `generate`, `project list`, `project validate`.

*Edge cases: [§11.9](#119-cli-edge-cases).*

---

## 11. Scenario catalog (what-if analysis)

### 11.1 Ingest edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Parser throws on a corrupt or binary file | Log error, skip file, continue batch; failure listed in `IngestResult.errors` | §1 |
| File too large (exceeds size limit) | Per-file rejection in `errors` via `ingest/limits.py` | §1 |
| Embedding model returns wrong vector dimension | Raise typed `DimensionMismatch` before writing (`dimension_guard.py`) | §1 |
| Same `project_id` ingested concurrently | Second ingest raises `IngestBusy`; structure moves blocked via running registry | §1 |
| Zero files staged with `clean_first=False` | Return `IngestResult(added=0, deleted=0, unchanged=0)` — not an error | §1 |
| Zero files staged with `clean_first=True` | Wipe index; return `IngestResult(added=0, deleted=N, ...)` | §1 |
| `clean_first=True` wipe fails halfway | Backup restored via `CleanFirstGuard` / `rollback_clean_rebuild()` — **partial** for very large collections | §1 |
| Ingest running on a project | `IngestPipeline.run()` registers via `ingest_running_scope()`; structure moves blocked | §1 |
| Same file ingested twice (content unchanged) | File-level skip via `ingest_state.json`; chunk diff unchanged when parsed | §1 |
| Source file deleted from disk after ingest | Chunks remain by default; optional `sweep_removed_sources=True` on ingest | §1 |
| File format unsupported | Listed in `IngestResult.errors` as `skipped:unsupported_extension:…` | §1 |
| Chunking produces zero chunks for a file | Processed; zero chunks written; noted in result — not an error | §1 |

### 11.2 Retrieval edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Vector store not loaded | `execute_retrieval()` catches `KBNotReadyError` → `RetrievalOutcome(status="kb_not_ready")`; `execute_retrieval_strict()` re-raises for 503 routing | §2 |
| Knowledge base empty | `execute_retrieval()` catches `EmptyKBError` → `RetrievalOutcome(status="empty_kb")` | §2 |
| Reranker model not ready | Fall back to vector-score ordering; no exception to caller | §2 |
| Empty query string | `no_match` with message `"Query is empty."` | §2 |
| BM25 index absent | Vector-only hybrid; `metadata.bm25_stale=true` when chunks exist | §2 |
| `max_results` exceeds available chunks | Returns all available chunks; no error | §2 |
| Metadata filter matches zero chunks | Returns `RetrievalOutcome(status="no_match", results=[])` | §2 |
| Scoped search `project_ids` span two orgs | Raises `OrgIsolationError("Scoped search spans multiple organizations.")` | §2, §7 |
| Scoped search `project_ids` is empty | Returns `ScopedSearchOutcome(status="empty_scope", hits=[])` | §2 |
| Scoped search `scope_node_id` deleted | `scope_not_found` | §2 |
| Scoped search store not ready | `kb_not_ready` (same family as single search) | §2 |
| Search during ingest on same collection | Allowed; results may be partial until reload | §2 |
| Chunk metadata stale after collection move | Tree-scoped query still correct; explicit metadata filters may be stale — UI shows `"metadata_stale": true` | §9.1 |

### 11.3 Generation edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Retrieval status is `"empty_kb"`, `"no_match"`, `"retrieval_error"`, or `"kb_not_ready"` | No LLM call; fallback answer | §3 |
| LLM unavailable during `retrieve_and_generate()` | `GenerateResult(answer="Generation failed: …")` | §3 |
| LLM unavailable during `stream_generate()` | Yields `"Generation failed: …"` token | §3 |
| `config.enabled = False` in generation config | `retrieve_and_generate()` returns `GenerateResult(answer=None)`; `stream_generate()` yields nothing | §3 |
| Retrieval returns zero hits | LLM not called; fallback answer returned | §3 |

### 11.4 Plugin system edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Plugin raises on `ep.load()` | Logged as warning; plugin skipped; other plugins continue — **implemented** | §4 |
| Plugin's required package not installed | Same as above — caught per entry point | §4 |
| Two plugins register the same name | **Gap:** last registration wins silently; no `DuplicatePluginError` | §4 |
| Plugin returns wrong type from contract method | **Gap:** no contract-validation layer; downstream `AttributeError` | §4 |
| `load_plugins()` called twice | **Gap:** double-registration possible; not guarded | §4 |

### 11.5 Manifest and schema edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| `kb.project.yaml` missing or invalid YAML | `load_manifest()` returns `None` | §5 |
| Manifest has unknown extra fields | `from_dict()` ignores them — **implemented** | §5 |
| Manifest written by a future framework version | **Gap:** no version check; `from_dict()` reads what it can | §5 |
| `to_dict()` → `from_dict()` round-trip | Lossless for all current fields — **implemented** | §5 |
| Duplicate `project_id` on create | `add_node()` uses `unique_project_id()` to avoid collision; `create_project` API returns 409 | §5 |

### 11.6 Model management edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| Network unavailable during download | Raise with reason; no partial files on disk — **partial** | §6 |
| Disk full mid-download | Roll back; raise — **partial** | §6 |
| Content hash mismatch after download | Delete and raise `ModelIntegrityError` — **gap** | §6 |
| `is_installed()` called with no network | Returns `True`/`False` from local cache — **implemented** | §6 |

### 11.7 Workspace and hierarchy edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| `workspace.yaml` is invalid YAML | Load returns empty or raises; subsequent saves are blocked — **partial** | §7 |
| Collection node references `project_id` with no disk folder | `build_structure_response()` shows `"status": "missing_manifest"` | §7 |
| Cross-org move attempted | `move_node()` raises `ValueError("Cannot move a node across organization boundaries.")` — **implemented** | §7 |
| Circular parent chain introduced | `validate_move()` detects cycle and returns blocking `CompatibilityIssue` | §7 |
| `delete_node()` cascade fails to purge chunks | `purge_project_chunks()` raises `OrgIsolationError`; caller sees failure | §7 |
| `assert_project_in_org()` called with `org_id=None` | Uses `require_org_id()` — enforces against active org | §7 |
| `assert_node_in_org()` called with `org_id=None` | Uses `require_org_id()` — raises if no active org | §7 |

### 11.8 Observability edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| `probe_health()` with no active context | Returns `SystemHealth(started=False, ...)` — never raises — **implemented** | §8 |
| `MCP_LOG_REDACT=true` (default) | `format_query_for_log()` returns `sha256_16=<hash>`; raw query not logged — **implemented** | §8 |
| `MCP_LOG_REDACT=false` | Raw query logged; no-match forensics enabled if `RETRIEVAL_LOG_NO_MATCH_CANDIDATES=true` | §8 |
| Secret in manifest at DEBUG level | **Gap:** no systematic guard; relies on not logging manifest dicts | §8 |
| Trace collector not attached | `TraceCollector` is always created per call; `trace.spans()` returns empty list if unused | §8 |

### 11.9 CLI edge cases

| What if | Required behavior | Ref |
|---------|-------------------|-----|
| `local-rag ingest` with unknown `--path` | Typer raises with clear error; exit non-zero | §10 |
| `local-rag ingest` with no files at path | Runs with empty file list; `IngestResult.added = 0` | §10 |
| `local-rag status` with no active project | Prints "Engine not ready"; exit code 1 | §10 |
| `local-rag search` with unknown `--project` | Typer / kernel error; exit non-zero | §10 |
| `local-rag project validate` on missing project | Non-zero exit; issues or error in `--json` output | §10 |

---

## Acceptance checklist

Use this when reviewing any framework change.

**Org isolation (must pass)**

1. `execute_retrieval()` with a manifest bound to org X never returns a chunk with
   `metadata.org_id != X` — tested with a mixed-org store.
2. `ingest()` with org X context never writes to any path under another org's directory.
3. `delete_node()` cascade leaves all chunks for other orgs unaffected — verified by count.
4. `assert_org_id(org_id)` raises `OrgIsolationError` when `org_id` is empty or unknown.
5. `assert_project_in_org(project_id, org_id)` raises `OrgIsolationError` when the project
   belongs to a different org (when `org_id` is omitted, active org from `require_org_id()` is used).
6. Cross-org `move_node()` raises — verified by unit test.

**Ingest correctness (must pass)**

7. Ingest of N files where file K fails leaves chunks for files 1…K-1 intact and committed.
8. Re-ingesting an unchanged file does not change the chunk count for other files in the project.
9. `IngestResult` always has `added`, `deleted`, `unchanged`, `quarantined`, `errors`.
10. `IngestPipeline.from_context(ctx).run_async()` and `.run()` return the same `IngestResult`
    shape and honour `on_progress` callbacks.

**Retrieval correctness (must pass)**

11. `execute_retrieval()` never raises for `KBNotReadyError` or `EmptyKBError` — returns
    `RetrievalOutcome` with appropriate status.
12. `execute_retrieval_strict()` re-raises `KBNotReadyError` / `EmptyKBError` for callers
    that need 503 routing.
13. `RetrievalOutcome.metadata` always has all 10 fields (`variant_count`, `variant_failures`,
    `candidate_count`, `rerank_count`, `source_count`, `retrieval_ms`, `rerank_ms`, `total_ms`,
    `top_score`, `used_rescue`).
14. `execute_scoped_search()` raises `OrgIsolationError` when `project_ids` span two orgs, and
    returns `status="empty_scope"` when `project_ids` is empty.

**Generation correctness (must pass)**

15. `retrieve_and_generate()` does not call the LLM when retrieval status is `"empty_kb"`,
    `"no_match"`, or `"retrieval_error"` — verified by mock.
16. `stream_generate()` is an `AsyncIterator[str]` — type-check confirmed.
17. `GenerateResult` always has `question`, `answer`, `outcome`, `context`, `generation_ms`,
    `citations`.

**Plugin system (must pass)**

18. A plugin that raises on `ep.load()` does not prevent other plugins from loading.
19. A reranker plugin returning wrong type raises `PluginContractViolation` — ingest parsers
    and rerank path; other plugin surfaces may still lack validation.

**Manifest and schema (must pass)**

20. `load_manifest()` on a missing or malformed YAML returns `None` — not an exception.
21. `from_dict()` with unknown fields does not raise.
22. `to_dict()` → `from_dict()` round-trip is lossless for all current fields.
23. `resolve_user_status(issues)` returns one of `"ready"`, `"rebuild_required"`,
    `"restart_required"` — no other values.

**Observability (must pass)**

24. `probe_health(ctx=None)` returns `SystemHealth(started=False, ...)` — never raises.
25. With `MCP_LOG_REDACT=true` (default), `format_query_for_log(query)` returns a hash,
    not the raw string — verified by unit test.

**Hierarchy changes (must pass)**

26. `move_node()` raises when ingest is running on the affected project.
27. `move_node()` within the same org succeeds and either re-tags chunk metadata or marks
    the collection stale. (§9.7)
28. `delete_node()` cascade removes all descendant `project_id`s from the workspace YAML.

---

## Out of scope (current version)

- Per-user authentication or RBAC — framework takes `org_id` as trusted caller-supplied value
- Cloud vector backends (Qdrant, Pinecone, etc.)
- Cross-org federated search
- Encryption at rest for the vector database
- Automatic re-embedding on embedding model change (operator must trigger explicitly)
- Real-time collaborative editing of `workspace.yaml`

---

## Related docs

- [REQUIREMENTS.md](REQUIREMENTS.md) — SmartD product requirements (platform operator, multi-org UI)
- [AGENTS.md](../AGENTS.md) — framework kernel implementation guidance
- [RETRIEVAL_PIPELINE.md](RETRIEVAL_PIPELINE.md) — kernel search contract (statuses, BM25, scoped search)
- [FRAMEWORK_GAP_MATRIX.md](FRAMEWORK_GAP_MATRIX.md) — code-derived gap tracker (G01–G40; mitigated vs open)
- [FRAMEWORK_IMPLEMENTATION.md](FRAMEWORK_IMPLEMENTATION.md) — implementation notes
- [FRAMEWORK_DEEP_ANALYSIS.md](FRAMEWORK_DEEP_ANALYSIS.md) — historical kernel gap analysis
