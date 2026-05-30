# RAG as a Service — Architectural Gaps

Current state: single-tenant product packaged as a colocated container.
Target state: multi-tenant cloud-hosted RAG service with GPU inference, horizontal scaling, and per-tenant isolation.

This document captures what needs to change, why it matters, and in what order.

---

## Gap 1 — Model serving is coupled to the API process

### What is happening now
`SentenceTransformer` and `CrossEncoder` models are loaded directly inside the API/worker process at startup (`reranker.py`, `sentence_transformers.py`). Every container replica loads its own copy of the model weights into RAM/VRAM.

### Why this breaks at service scale
- 3 API replicas = 3× model memory. On GPU that means 3× VRAM for the same weights.
- Container startup takes 2–5 minutes because model weights must load before the healthcheck passes.
- Changing the model requires restarting every API container, causing downtime.
- GPU is bound to the API process, not the inference workload.

### What RaaS needs
**One container per model family**, not one shared model server. Each model family has its own
pinned dependency tree — Jina v3 requires `transformers 4.46`, a future model may require
`transformers 5.x`. Sharing a container forces a lowest-common-denominator lock file that will
break as new models land.

```
API (no models)
  POST /embed  → model-server-jina:8001    (transformers 4.46, jina-embeddings-v3, jina-reranker-v3)
  POST /embed  → model-server-bge:8002     (transformers 5.x, bge-m3, bge-reranker-v2-m3)
```

Each model server container:
- Has its own `requirements-{family}.lock` — version conflicts cannot occur
- Loads models once and stays warm
- Runs on the GPU node; API containers stay CPU-only and start in seconds
- Allows model hot-swap without restarting the query path

`models/catalog.json` needs two new fields per model entry to enable routing:

```json
{ "id": "jinaai/jina-embeddings-v3", "server": "model-server-jina", "endpoint": "/embed" }
```

The `EmbeddingProvider` protocol in `src/local_rag/contracts/embedding.py` is already correct — a
new `HttpEmbeddingProvider` implementation reading `EMBEDDING_SERVER_URL` is all that is needed at
the application layer.

### Files affected
`src/local_rag/providers/embedding/sentence_transformers.py` (replaced by HTTP provider),
`src/local_rag/reranker.py` (HTTP reranker replacing module-level singleton),
`src/local_rag/index/embedding_functions.py`,
`models/catalog.json` (add `server` + `endpoint` fields),
`docker/model-server/` (new per-family Dockerfiles)

---

## Gap 2 — Ingest runs as a background thread inside the API process

### What is happening now
`POST /api/ingest/start` starts a Python thread inside the API container (`api/ingest_threads.py`). Job state is held in a shared dict (`api/ingest_jobs.py`) in process memory.

### Why this breaks at service scale
- One tenant's large ingest (10,000 pages) consumes CPU on the node handling all queries.
- Job state is in-memory: container restart loses all ingest progress and status.
- Cannot scale ingest workers independently from the query path.
- No retry, dead-letter, or priority queuing across tenants.

### What RaaS needs
- A message queue (Redis + RQ, or a cloud queue) that decouples ingest submission from execution.
- Dedicated ingest worker containers that scale independently.
- Persistent job state in a database, not an in-process dict.
- Per-tenant job isolation so one slow ingest cannot starve another tenant's workers.

### Files affected
`api/routes/ingest.py`, `api/ingest_jobs.py`, `api/ingest_threads.py`, `api/ingest_runtime.py`

---

## Gap 3 — ChromaDB runs embedded inside the container process

### What is happening now
`chromadb.PersistentClient` opens a local directory on the container's filesystem. It is
instantiated directly in **18+ locations** across the codebase — not just the 4 files listed
below. The vector store is tied to a single process on a single node.

### Why this breaks at service scale
- Two API replicas open separate databases and return different results for the same query.
- Vector data lives inside a Docker volume attached to one node; moving nodes loses data.
- Chroma's embedded mode is not designed for multi-process access.

### What RaaS needs (Chroma HTTP server mode)
Chroma in **HTTP server mode** (`chromadb/chroma` official image) as a dedicated container,
accessed by all API replicas over the internal network.

**Key property:** `chromadb.HttpClient` exposes exactly the same Python API as `PersistentClient`
— same filter syntax (`$eq`, `$in`, `$and`, `$or`), same collection methods, same error types.
Switching client mode does not require changing any filter-building or collection-operation code.
The only change is in how the client is constructed.

**Implementation — Chroma client factory:**
Replace all 18+ direct `PersistentClient(path=...)` instantiations with a single factory:
- `CHROMA_HOST` + `CHROMA_PORT` set → `chromadb.HttpClient(host, port)`
- unset → `chromadb.PersistentClient(path)` (local dev, no config change needed)

**BM25 co-location (must be solved alongside):**
`bm25_corpus.json` lives on the same filesystem as Chroma data. Multi-replica query requires
this file to be on a shared volume (NFS/EFS) mounted by all API replicas. The ingest worker
writes it; query replicas read it. See Gap 10 for the memory implications at scale.

**IndexBackend protocol gap:**
`src/local_rag/index/backend.py` only covers `hybrid_search`. All other operations — ingest
(`chroma_persist.py`), wipe (`wipe.py`), metadata update (`org/metadata_ops.py`), document
explorer (`workspace/explorer.py`), chunk count (`org/chunk_stats.py`) — bypass the protocol
and call Chroma directly. The factory alone does not fix this; all bypass sites must also be
updated to go through the factory.

**Two-phase target — Chroma HTTP is not the end state for hybrid search:**

*Phase 1 (this gap):* Chroma HTTP server mode. Fixes multi-replica dense search. BM25 stays as
a sidecar on a shared volume. Acceptable intermediate; not production-grade for large tenants.

*Phase 2 (target):* Move to a system that maintains sparse and dense indexes together,
updating both incrementally on every ingest — no sidecar, no sync problem, no full rebuild.

Two options for Phase 2:

**Option A — Qdrant (recommended for greenfield):**
```python
client.query_points(
    collection_name="org_kb",
    prefetch=[
        models.Prefetch(query=sparse_vector, using="bm42", limit=50),
        models.Prefetch(query=dense_vector, using="dense", limit=50),
    ],
    query=models.FusionQuery(fusion=models.Fusion.RRF),
)
```
Single query, single system. Qdrant's BM42 (a BM25 variant with embedding-weighted IDF) updates
its sparse index incrementally on every `upsert` — no `bm25_corpus.json`, no full rebuild,
no `.kb_epoch` sync. The sidecar is deleted entirely.

**Option B — Elasticsearch as the sparse layer (enterprise/existing infra):**
Keep Chroma for dense, replace BM25 sidecar with Elasticsearch. ES maintains its inverted index
incrementally on every `index` call. Ingest worker writes to both Chroma and ES; query path
fans out to both and fuses with RRF (see Gap 11). Better BM25 quality (field norms, TF-IDF
calibration) than `BM25Okapi`; scales independently.

**Why the BM25 sidecar is a derived secondary index anti-pattern:**
`rebuild_bm25_from_collection()` reads every chunk from Chroma, re-tokenises, and serialises
the full corpus to JSON on every ingest. This is O(all chunks) — at 10M chunks, minutes of
rebuild time, and a spike of 2× memory during the merge. Qdrant and Elasticsearch never do
this; their sparse indexes are B-trees / posting lists updated in O(new chunks) per ingest.
The sidecar pattern is a workaround for Chroma's lack of a built-in sparse index, not a
design choice.

**What bridges Phase 1 → Phase 2 without a rewrite:**
The `RetrievalProvider` protocol (Gap 11). Once the search pipeline fans out to a list of
providers rather than calling Chroma and BM25 directly, replacing the `BM25SparseProvider`
(filesystem sidecar) with a `QdrantSparseProvider` or `ElasticSparseProvider` is a config
change, not a code change.

### Files affected — all direct `PersistentClient` instantiation sites
`src/local_rag/vectorstore/chroma_binding.py`,
`src/local_rag/vectorstore/__init__.py`,
`src/local_rag/vectorstore/chroma_load.py` (3 sites),
`src/local_rag/ingest/chroma_persist.py`,
`src/local_rag/index/wipe.py`,
`src/local_rag/index/source_catalog.py`,
`src/local_rag/org/chunk_stats.py`,
`src/local_rag/org/migrate.py` (2 sites),
`src/local_rag/org/metadata_ops.py`,
`src/local_rag/workspace/explorer.py`,
plus 3 test files

---

## Gap 4 — Tenant configuration is stored as YAML files on disk

### What is happening now
Every project's configuration lives in `projects/<id>/kb.project.yaml` on a Docker volume. The workspace tree is `projects/_workspace/workspace.yaml`.

### Why this breaks at service scale
- YAML files on a volume are only accessible from one node. Multi-node deployments cannot share config.
- No transactional consistency — a crash mid-write corrupts the manifest.
- No audit trail, versioning, or rollback for config changes.
- Searching or filtering projects requires reading every file.

### What RaaS needs
- A relational database (Postgres) as the source of truth for project manifests and workspace structure.
- `ProjectManifest` serialized to a `projects` table; `WorkspaceManifest` nodes to a `workspace_nodes` table.
- The existing `to_dict()` / `from_dict()` pattern on `ProjectManifest` is already a clean abstraction — the storage backend just needs to change.
- YAML files can remain as a local dev convenience via an adapter.

### Files affected
`src/local_rag/project/loader.py`, `src/local_rag/project/manifest.py`,
`src/local_rag/workspace/loader.py`, `src/local_rag/workspace/schema.py`

---

## Gap 5 — No API gateway layer

### What is happening now
FastAPI handles all requests directly. Authentication is split: `SMARTD_API_KEYS` (JSON mapping
keys → org scopes in `api/middleware/api_key.py` + `src/local_rag/security/api_key_registry.py`)
supports per-org keys with `assert_api_key_allows_org()` enforcement. The legacy
`SMARTD_API_KEY` env var is an admin-only fallback. Per-tenant rate limiting and usage metering
do not exist.

### Why this breaks at service scale
- No per-tenant rate limiting — one tenant can flood the service.
- No usage metering — cannot bill tenants or enforce quotas.
- API keys are static env JSON, not DB-backed — no key rotation or revocation without a redeploy.
- TLS termination, DDoS protection, and request logging are not centralised.

### What RaaS needs
- An API gateway (Kong, Traefik, AWS API Gateway, or a custom FastAPI layer) in front of the service that handles:
  - Per-tenant API key validation and JWT issuance
  - Rate limiting (requests/minute per tenant)
  - Usage event emission (for metering and billing)
  - TLS termination
- The application services become internal — never exposed directly.

### Files affected
`api/deps/`, `api/main.py`, `docker-compose.yml`

---

## Gap 6 — Docker image carries CUDA libraries on all deployments

### What is happening now
`docker/api/requirements.lock` includes the full CUDA stack (nvidia-cublas, nvidia-cudnn, nvidia-cufft, etc.) — approximately 1.5 GB — regardless of whether the target machine has a GPU.

### Why this matters
- Dev machines and CPU-only cloud nodes pull and store 1.5 GB of unused libraries.
- Container startup is slower; registry push/pull is slower.
- The model server separation (Gap 1) makes this worse: once API containers are CPU-only, they have no reason to carry CUDA at all.

### What RaaS needs
Two requirement variants driven by a Docker build argument:
- `requirements-cpu.lock` — PyTorch CPU wheel (~250 MB total image delta)
- `requirements-gpu.lock` — PyTorch CUDA wheel (~2 GB, for the model server only)

GPU detection at runtime (already handled by `sentence-transformers`) remains unchanged — the split is purely about what gets installed in which image.

### Files affected
`docker/api/requirements.lock`, `docker/api/Dockerfile`

---

## Gap 7 — Build cache is invalidated by source code changes

### What is happening now
In `docker/api/Dockerfile`, `COPY src ./src` appears on line 21, before `RUN pip install` on line 23. Any change to a `.py` file invalidates the pip layer and triggers a full re-download of all packages (~2 GB).

### Impact
Every code change causes a 10–15 minute build instead of a 30-second one.

### Fix
Move `COPY src ./src` to after `RUN pip install`. Two lines swapped in the Dockerfile. This is the highest-effort-to-reward fix in this document.

### Files affected
`docker/api/Dockerfile`

---

## Gap 8 — No observability pipeline

### What is happening now
The application writes to rotating log files (`smartd-logs` volume). OpenTelemetry packages are installed (`requirements.lock`) but no exporter is configured. There are no metrics endpoints.

### Why this breaks at service scale
- Logs on a volume are inaccessible without exec-ing into the container.
- No way to alert on error rates, latency spikes, or failed ingests across tenants.
- No distributed tracing across the query path (API → model server → vector store).

### What RaaS needs
- Structured JSON logging (already partially in place via `local_rag/logger.py`).
- OpenTelemetry exporter wired to a collector (Jaeger, Tempo, or a cloud trace service).
- Prometheus metrics endpoint (`/metrics`) for latency, throughput, and model load time.
- A log aggregator (Loki, CloudWatch, Datadog) consuming container stdout.

### Files affected
`src/local_rag/logger.py`, `src/local_rag/logging_config.py`, `api/main.py`

---

## Gap 9 — No horizontal scaling strategy for the query path

### What is happening now
A single `worker` container handles all queries, ingests, and MCP requests. The compose file has no scaling configuration.

### Why this breaks at service scale
- One container = one bottleneck. High query load blocks ingest and vice versa.
- No readiness separation between query-ready state and startup state.

### What RaaS needs
- Query service, ingest workers, and MCP gateway as separate, independently scalable services.
- A container orchestrator (Kubernetes with HPA, or ECS with auto-scaling) that scales query replicas based on CPU/latency metrics.
- Sticky or consistent-hashing routing if per-tenant model caching is added.

### Files affected
`docker-compose.yml`, `docker-compose.colocated.yml`

---

## Gap 10 — Tenant data at scale is not handled

### What is happening now
The codebase makes no accommodation for large tenants. All per-tenant data structures are
designed for single-node, single-process, moderate-data operation.

### Specific bottlenecks (code-verified)

**BM25 corpus — entire corpus loaded into RAM on every API start:**
`src/local_rag/index/bm25_store.py` line 104 reads the full `bm25_corpus.json` into memory,
parses it, and builds a `BM25Okapi` index in-process. For a tenant with 100 GB of text, this
exceeds the API container's 12 GB RAM cap before a single query is served. Every incremental
ingest reloads the full corpus, merges the delta, and re-serializes the entire JSON file.

**Single collection, no partitioning:**
Every org's chunks land in one Chroma collection (`org_{sha256}_kb` in
`src/local_rag/org/storage.py:42`). There is no sharding by date, source batch, or size. As
the collection grows, `collection.count()` at startup triggers a full metadata scan each time.

**Upload ceiling — 100 MB per file, full file read into RAM:**
`api/upload_limits.py` caps individual uploads at 100 MB and reads the entire file into memory
before writing to disk. A 100 GB tenant requires 1,000+ separate uploads.

**Clean rebuild doubles required disk:**
`src/local_rag/ingest/clean_rebuild.py:15` backs up the entire collection before wiping.
A 100 GB collection needs 200 GB free during rebuild.

**Docker volumes have no size caps:**
`docker-compose.yml` defines all volumes without `driver_opts` size limits. A runaway ingest
can exhaust host disk with no warning.

### What RaaS needs
- **BM25 at scale — eliminate the full-corpus rebuild:** The `BM25Okapi` in-memory sidecar is
  a derived secondary index anti-pattern. The expert fix is to move sparse retrieval into a
  system that updates incrementally: Qdrant sparse vectors (Phase 2 of Gap 3) or Elasticsearch.
  Short-term: add a corpus-size circuit breaker that switches to dense-only above a configurable
  chunk threshold, preventing OOM until Phase 2 is complete.
- **Streaming uploads:** Replace the single-read staging with chunked multipart handling;
  increase or remove the per-file cap for large document ingests.
- **Collection partitioning:** For tenants above a size threshold, split into multiple
  collections (e.g. by source batch or year) and fan-out queries across shards.
- **Incremental BM25 without full reload (interim):** If Qdrant/ES migration is not yet done,
  maintain an append-only corpus log so the in-memory index can be patched, not rebuilt.

### Files affected
`src/local_rag/index/bm25_store.py`,
`src/local_rag/ingest/bm25_incremental.py`,
`src/local_rag/ingest/clean_rebuild.py`,
`api/upload_limits.py`,
`docker-compose.yml` (volume size caps)

---

## Gap 11 — Search pipeline is hardcoded to exactly two retrieval providers

### What is happening now
`src/local_rag/vectorstore/search.py:_fused_hits_for_query()` calls exactly two providers —
dense Chroma and sparse BM25 — and passes them to `fusion.py:weighted_reciprocal_rank_fusion(
dense_hits, sparse_hits)`. The provider list and fusion weights are not configurable.

```python
# today — hardcoded two-provider pipeline
dense_hits = _dense_hits_from_collection(store, query, fetch_n, where)
sparse_hits = store.search_bm25(query=query, n_results=fetch_n, where=where)
return _weighted_reciprocal_rank_fusion(dense_hits, sparse_hits, ...)
```

### Why this breaks at service scale
- Cannot add a third retrieval method (Elasticsearch sparse, graph, keyword-exact) without
  modifying search pipeline internals.
- Cannot disable sparse search per-tenant where BM25 degrades recall rather than improving it.
- Cannot weight providers differently per query type or per tenant manifest.
- The Phase 2 migration in Gap 3 (Qdrant or ES replacing BM25 sidecar) requires a code change
  rather than a config swap, because providers are not pluggable.

### What RaaS needs
A `RetrievalProvider` protocol that each retrieval backend implements, and a `SearchOrchestrator`
that fans out to a configured list of providers:

```python
class RetrievalProvider(Protocol):
    def search(self, query: str, top_k: int, filters: dict | None) -> list[SearchResult]
    def is_ready(self) -> bool
    def reload(self) -> None          # called by revision tracker on epoch change
    @property
    def name(self) -> str             # "chroma-dense", "bm25-sparse", "elastic-sparse"

class SearchOrchestrator:
    providers: list[RetrievalProvider]
    weights: list[float]

    def search(self, query, top_k, filters) -> list[SearchResult]:
        all_hits = [
            (p.search(query, top_k, filters) if p.is_ready() else [], w)
            for p, w in zip(self.providers, self.weights)
        ]
        return rrf_fusion(all_hits, k=self.rrf_k)
```

`fusion.py` signature generalises from `(dense_hits, sparse_hits, *, weight_dense, weight_sparse)`
to `(ranked_lists: list[tuple[list[SearchResult], float]], *, k: int)` — same RRF math, N inputs.

Three initial implementations cover all current and near-term needs:

| Provider | Backed by | Replaces |
|----------|-----------|---------|
| `ChromaDenseProvider` | `search_collection()` | today's dense path |
| `BM25SparseProvider` | `search_bm25_payload()` + pluggable `Bm25Store` | today's sidecar |
| `ElasticSparseProvider` | Elasticsearch BM25 query | BM25 sidecar at scale |

Adding Elasticsearch as a sparse provider:
```python
class ElasticSparseProvider(RetrievalProvider):
    def search(self, query, top_k, filters) -> list[SearchResult]:
        hits = self.es.search(index=self.org_index, body={
            "query": {"bool": {
                "must": [{"match": {"text": query}}],
                "filter": _translate_where(filters)  # $eq/$in/$and/$or → ES syntax, ~30 lines
            }}
        }, size=top_k)
        return [_to_search_result(h) for h in hits["hits"]["hits"]]
```

No changes to fusion, reranker, or any upstream code. `_translate_where()` converts the
existing internal filter format — 4 operators on a known field set — to ES filter syntax.

**Revision sync with the provider model:**
The `.kb_epoch` / `RevisionTracker` becomes the `BM25SparseProvider`'s responsibility, not
`chroma_binding.py`'s. `ChromaDenseProvider` needs no reload — it reads from the remote Chroma
server directly. When the ingest worker bumps the epoch (file, Redis, or S3 object metadata
depending on deployment tier), each replica's `BM25SparseProvider.reload()` fires independently.

### Files affected
`src/local_rag/vectorstore/search.py` (`_fused_hits_for_query` → `SearchOrchestrator`),
`src/local_rag/index/fusion.py` (signature generalisation),
`src/local_rag/index/backend.py` (`RetrievalProvider` protocol),
`src/local_rag/vectorstore/revision.py` (moved into `BM25SparseProvider`)

---

## Priority matrix

| Gap | User impact | Effort | Do first |
|-----|-------------|--------|----------|
| 7 — Build cache layer order | Developer experience | 5 min | Yes — now |
| 11 — Search pipeline extensibility | Enables Gap 3 Phase 2 without rewrite | Medium | With Gap 3 |
| 3 — ChromaDB embedded (Phase 1) | Blocks horizontal scale | Medium | Yes — before scaling |
| 3 — Hybrid native (Phase 2) | Eliminates BM25 sidecar anti-pattern | High | After Phase 1 validated |
| 2 — Synchronous ingest | Tenant isolation, reliability | Medium | Yes — before multi-tenant GA |
| 4 — YAML config | Blocks multi-node | High | Before cloud deploy |
| 1 — Model server coupling | GPU efficiency, startup time | High | Before GPU production deploy |
| 6 — CUDA in all images | Image size, build time | Low | With Gap 1 |
| 5 — API gateway hardening | Rate limiting, metering (keys partially done) | Medium | Before public launch |
| 8 — No observability | Ops visibility | Medium | Before production |
| 9 — No scaling strategy | Throughput | High | After Gaps 1–4 |
| 10 — Data at scale | Large tenant reliability | High | Before onboarding large tenants |

---

## What is already well-positioned for RaaS

- Multi-org isolation with per-org vector namespacing (`src/local_rag/org/`)
- Per-org API keys with org-scope enforcement (`api/middleware/api_key.py`,
  `src/local_rag/security/api_key_registry.py`) — tenant key isolation is already implemented
- Compatibility engine with fingerprinting — model changes are detected and managed
- `ProjectManifest` abstraction with clean `to_dict()` / `from_dict()` — storage backend is swappable
- `EmbeddingProvider` protocol (`src/local_rag/contracts/embedding.py`) — ready for HTTP backend
- Cloud rerankers already HTTP-based (`providers/reranker/cloud_jina.py`, `cloud_tir.py`) — rerank can leave the process today via manifest config
- MCP gateway already a separate logical service
- OpenTelemetry dependencies already installed
- Healthchecks on every service
- Per-project file-level ingest hashing (`src/local_rag/ingest/file_state.py`) — incremental ingest is ready
- Index backend factory pattern (`src/local_rag/index/registry.py`) — backend selection is manifest-driven and extensible
- `fusion.py` RRF implementation is already correct and backend-agnostic — takes two ranked lists, assigns weighted RRF scores; generalising to N providers requires only a signature change
- `search.py:_fused_hits_for_query` has the right shape for extraction into `SearchOrchestrator` — the fan-out and deduplication logic is already there
