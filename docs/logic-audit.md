# Nexus RAG Platform logic audit

Verified by reading the running code and reproducing the failing cases. Suspicions that were not reproduced are listed separately and were not treated as bugs.

Ranking behavior that this audit left unchanged is called out in the residual section.

## Fixes applied in this pass

R1, R2, R3, R4, R5, R6, R7, M1, M2, M3, M4, M5, M6, M7, M8, and M9 were fixed with regression tests in `tests/test_logic_audit_fixes.py`. M10 stays as documented: the production delete API already rebuilds BM25, and ingest rebuilds BM25 at the end of the job. L1 through L4 and S1 through S6 were left unchanged because a fix would change ranking or a locked contract.

## Counts

| Severity | Confirmed |
|---|---|
| High | 7 |
| Medium | 10 |
| Low | 4 |
| Residual / intentional | 6 |
| Unverified | 4 |

## Confirmed findings

### R1 — Hybrid query cache ignores the active collection

- **Area:** Retrieval / caching / org isolation
- **File:** `src/local_rag/vectorstore/query_cache.py:64-80`, `src/local_rag/vectorstore/search.py:72-84`
- **What is wrong:** The cache key is embedding model, query, filters, `top_k`, RRF weights, and the `.kb_epoch` value. It does not include the vector-db path, collection, tenant, or BM25 path. Projects in one organization share `projects/_workspace/orgs/{org}/vector_db` and therefore share one epoch file (`src/local_rag/org/storage.py:78-86`). Scoped search passes the same `where` clause to every collection (`api/routes/workspace.py:409-425`).
- **Reproduce:** Call `HybridQueryCache.make_key` twice with the same query and `where=None`. The keys are equal even though the active collection can change between calls. A scoped search of two collections with the same query can return the first collection's cached hits for the second.
- **Impact:** Cross-collection result leakage and wrong ranking inside an organization.
- **Severity:** High
- **Proposed fix:** Include the active store identity in the cache key.

### R2 — Scoped search treats `no_match` hits as successful results

- **Area:** Retrieval / cross-collection fan-out / confidence gate
- **File:** `src/local_rag/workspace/scoped_search.py:98-104`
- **What is wrong:** `execute_retrieval` still returns ranked hits when status is `no_match` (`src/local_rag/retrieval/retrieval_execute_phases.py:415-420`). `_search_one_project` keeps those hits whenever status is `ok` or `no_match`, then reports `"ok"` if any hits exist. The fan-out then returns status `ok`.
- **Reproduce:** Mock `execute_retrieval` to return `status="no_match"` with one low-scoring hit. `execute_scoped_search` returns `status="ok"` and that hit. Project search hides the same hits (`api/services/project_search.py:44`).
- **Impact:** Multi-collection search bypasses the confidence gate that single-collection search enforces.
- **Severity:** High
- **Proposed fix:** Keep hits only when the project retrieval status is `ok`.

### R3 — Multi-hop keeps only the last subquery diagnostics

- **Area:** Retrieval / multi-hop
- **File:** `src/local_rag/retrieval/multi_hop_search.py:25-43`, `src/local_rag/retrieval/__init__.py:139-145`
- **What is wrong:** Each hop overwrites `diagnostics`. Status becomes `retrieval_error` when `variant_failures >= variant_count`. A failed last hop marks the whole search failed even if the original query and earlier hops returned candidates.
- **Reproduce:** Run `run_multi_hop_search` with a successful first pool and a last hop whose diagnostics have `variant_failures == variant_count`. The returned diagnostics describe only the failed hop.
- **Impact:** Compound questions can be reported as retrieval failures after useful hits were already merged.
- **Severity:** High
- **Proposed fix:** Accumulate hop diagnostics so a later failure does not erase an earlier successful search.

### R4 — Streaming incremental ingest restarts chunk indexes every window

- **Area:** Ingestion / incremental ids
- **File:** `src/local_rag/ingest/incremental.py:255-275`, `src/local_rag/ingest/incremental_stream.py:61-68`, `src/local_rag/ingest/chunking_stream.py:19-22`
- **What is wrong:** Chunk ids are `uuid5(org, source, content_hash, chunk_index)` and `chunk_index` is `enumerate(to_add)` for the current batch. Streaming ingest is the default and flushes windows of at least 50 chunks. Each window starts `chunk_index` at 0 again. The non-streaming path numbers the whole `to_add` list once.
- **Reproduce:** Two windows that each add a chunk with the same `content_hash` both call `deterministic_chunk_id(..., 0)` and produce the same id. The second write replaces the first.
- **Impact:** Duplicate passages in a large file can collapse to one stored chunk, and `chunk_index` metadata is not stable across streaming windows.
- **Severity:** High
- **Proposed fix:** Carry a running add-index across streaming windows so ids match the non-streaming sequence.

### R5 — PDF table text is indexed as table chunks and again as prose

- **Area:** Ingestion / PDF tables
- **File:** `src/local_rag/ingest/parse_files.py:198-233`
- **What is wrong:** The parser docstring says remaining text is kept as prose. The code yields table chunks from `page.extract_tables()`, then appends the full `page.extract_text()`, which still contains the table cells.
- **Reproduce:** Parse a PDF page that contains a table. The same cell text appears in a table chunk and in the page prose section.
- **Impact:** Duplicate evidence, inflated BM25 term frequency, and repeated citations.
- **Severity:** High
- **Proposed fix:** Remove table bounding boxes from the page before extracting prose.

### R6 — Streaming generate ignores resolved org and profile prompts

- **Area:** Answer generation / prompt assembly
- **File:** `api/services/project_generate.py:297-316`, `src/local_rag/workspace/scoped_generate.py:172-196`, `src/local_rag/generation/pipeline.py:69-92`
- **What is wrong:** `GenerationPipeline` resolves org, project, and profile prompts into `pipeline.config`. The non-stream path uses that config. Both stream paths rebuild prompts with `generation_from_manifest`, which reads only the project manifest.
- **Reproduce:** Set an org `answer_system` override that differs from the manifest. Non-stream generate uses the override. Stream generate sends the manifest prompt.
- **Impact:** Streamed answers ignore the prompt the operator configured for the organization or collection.
- **Severity:** High
- **Proposed fix:** Stream with `pipeline.config`, the same object used for context compilation.

### R7 — Collection prompt test searches without an org or project filter

- **Area:** Retrieval / org isolation
- **File:** `api/services/org_prompt_config_service.py:191`
- **What is wrong:** After checking that the project belongs to the org, the test calls `execute_retrieval_strict(query=..., max_results=...)` with `where=None`. Other search routes pass `require_org_id=True` filters.
- **Reproduce:** Call the collection-prompt test for a project whose collection is shared or whose binding is stale. Retrieval runs with no metadata filter.
- **Impact:** The prompt preview can retrieve chunks outside the requested organization or project.
- **Severity:** High
- **Proposed fix:** Pass an org- and project-scoped index filter.

### M1 — Design save never raises the re-index flag

- **Area:** Ingestion / re-index after config change
- **File:** `api/services/ingest_reindex_flag.py:65-70`, `src/local_rag/design/compiler.py:175-179`
- **What is wrong:** The flag is set only when manifest `ingest.config_fingerprint` is present and differs from the current fingerprint. The compiler writes `enrich_metadata` and `pdf_table_mode` and does not store `config_fingerprint`. The fingerprint that ingest actually persists lives in `ingest_state` as `ingest_config_fingerprint` (`src/local_rag/ingest/file_state.py:85-90`).
- **Reproduce:** Save a library design after a successful ingest that changed chunk size. `evaluate_reindex_after_design_save` reads an empty prior fingerprint and returns without setting the Redis flag.
- **Impact:** Operators are not told that existing chunks were built with the previous ingest settings. File-hash skip still invalidates on the next ingest when the state fingerprint differs.
- **Severity:** Medium
- **Proposed fix:** Compare the current fingerprint with the fingerprint stored in ingest state.

### M2 — BM25 `$contains` uses substring match

- **Area:** Schema translation / filters
- **File:** `src/local_rag/index/bm25_store.py:336-340`
- **What is wrong:** For a string metadata value, BM25 treats `$contains` as a substring test. Chroma `$contains` matches list members only (`tests/test_schema_translation.py:75-90`). Qdrant uses exact `MatchValue`. A stored value `"Vendor B extra"` matches needle `"Vendor B"` in BM25 and does not match in Chroma.
- **Reproduce:** `_metadata_matches_where({"absent_in": "Vendor B extra"}, {"absent_in": {"$contains": "Vendor B"}})` is true. The Chroma list probe rejects `"Vendor B extra"`.
- **Impact:** Hybrid search can keep BM25 hits that the dense backend would have filtered out.
- **Severity:** Medium
- **Proposed fix:** Match list members exactly, and match comma-separated legacy strings by token rather than raw substring.

### M3 — Feedback accepts any authenticated caller for another org's project

- **Area:** API / permissions
- **File:** `api/routes/feedback.py:34-53`
- **What is wrong:** The route requires authentication and rejects a body `org_id` that disagrees with the project org. It does not check that the caller may access that org.
- **Reproduce:** Authenticate as a member of org B and POST feedback with `project_id` belonging to org A. The row is stored under org A.
- **Impact:** Cross-org feedback writes.
- **Severity:** Medium
- **Proposed fix:** Require org read access for the resolved organization.

### M4 — Inactive organizations can still read backend and design

- **Area:** API / permissions
- **File:** `api/routes/database_migration.py:207-209`, `api/routes/builder.py:338-348`
- **What is wrong:** `require_org_reader` checks membership. `assert_caller_may_access_org` also rejects inactive orgs (`api/deps/api_key_scope.py:18-21`). These two GET routes call only `require_org_reader`.
- **Reproduce:** Deactivate an org and call `GET /api/database/backend/active?org_id=...` or `GET /api/builder/platform/design?org_id=...` as a member.
- **Impact:** Inactive-org configuration remains readable.
- **Severity:** Medium
- **Proposed fix:** Call `assert_caller_may_access_org` on both routes.

### M5 — Org ingest concurrency check is not atomic

- **Area:** API / jobs
- **File:** `api/jobs/ingest_queue.py:246-258`
- **What is wrong:** Redis reservation does `SCARD` and then `SADD`. Two workers can both observe a count below the limit and both add themselves.
- **Reproduce:** Start two reservations for different namespaces of the same org when one slot remains. Both can pass the count check before either `SADD`.
- **Impact:** The per-org ingest limit can be exceeded.
- **Severity:** Medium
- **Proposed fix:** Reserve the slot in one Redis script.

### M6 — Redis errors disable the org ingest limit

- **Area:** API / jobs
- **File:** `api/jobs/ingest_queue.py:274-282`
- **What is wrong:** After the process-local slot is taken, a Redis exception is logged and the function returns `True`.
- **Reproduce:** Set `REDIS_URL` and make the Redis client raise during reservation. `try_acquire_org_concurrency` returns true.
- **Impact:** A Redis outage removes the cross-process ingest limit.
- **Severity:** Medium
- **Proposed fix:** Release the local slot and refuse the reservation when Redis is configured and the check fails.

### M7 — Config save reports a live apply after a failed reload

- **Area:** API / config
- **File:** `api/routes/config.py:150-162`
- **What is wrong:** Reload exceptions are logged and ignored. `applied_live` is then set true whenever the changed keys are live-safe.
- **Reproduce:** Make `_reload_config_only` raise, then PUT a live-safe key. The response still says `applied_live: true`.
- **Impact:** The API reports that new settings are active when the process is still using the old values.
- **Severity:** Medium
- **Proposed fix:** Set `applied_live` only after reload succeeds.

### M8 — Webhook retry removes the queue item before delivery

- **Area:** API / jobs
- **File:** `api/jobs/ingest_webhook_retry.py:40-42`
- **What is wrong:** `deliver_retry` calls `lrem` before `post_webhook`. A crash between those lines drops the retry. The poller also reads with `lrange` (`api/jobs/ingest_webhooks.py:124-134`), so two workers can deliver the same item.
- **Reproduce:** Raise inside `post_webhook` after `lrem` has run and before the failure handler requeues. The original payload is already gone. The failure path does requeue, so the loss case is a crash or process kill after removal.
- **Impact:** Missed ingest webhooks.
- **Severity:** Medium
- **Proposed fix:** Deliver first, then remove the queue item. Requeue with the next attempt only after a failed delivery if the original item was already removed; prefer leaving the item until success and then removing it.

### M9 — Chroma `delete_by_source` on the legacy binding has no org filter

- **Area:** Ingestion / deletes / isolation
- **File:** `src/local_rag/vectorstore/chroma_binding.py:272-278`, `src/local_rag/index/operations.py:25-30`
- **What is wrong:** The dense Chroma store deletes with an org filter (`src/local_rag/index/dense/chroma_store.py:116-122`). The legacy manager used by `delete_chunks_by_source` deletes every chunk whose `source` matches.
- **Reproduce:** Put two orgs' chunks with the same source name in one collection and call `delete_chunks_by_source`. Both orgs' chunks are removed. Per-project collections reduce how often this happens; the delete path itself is still unscoped.
- **Impact:** A source delete can remove another tenant's chunks if they share a collection.
- **Severity:** Medium
- **Proposed fix:** Include the active org id in the delete filter when one is set.

### M10 — Source removal does not refresh BM25 by itself

- **Area:** Ingestion / BM25 freshness
- **File:** `src/local_rag/ingest/source_removal.py:9-36`
- **What is wrong:** `remove_chunks_for_source` deletes dense ids and does not rebuild or reload BM25. The only production caller is duplicate-content reconcile during ingest (`src/local_rag/ingest/doc_hash_reconcile.py:74-80`), and ingest rebuilds BM25 at the end of the job (`src/local_rag/ingest/build_db_flow.py:117`).
- **Reproduce:** Call `remove_chunks_for_source` and search BM25 before a rebuild. Deleted text can still match.
- **Impact:** Stale sparse hits if a caller uses this helper outside the ingest rebuild. During a normal ingest the end-of-job rebuild closes the gap.
- **Severity:** Medium
- **Proposed fix:** Leave the ingest rebuild as the owner of BM25 refresh, and document that direct callers must rebuild. No ranking change in this pass because the production delete API already rebuilds (`src/local_rag/index/operations.py:29-31`).

## Low findings

### L1 — Comparison routing scales both RRF weights equally

- **Area:** Retrieval / query routing
- **File:** `src/local_rag/retrieval/query_routing.py:43-44`
- **What is wrong:** A comparison query multiplies dense and sparse weights by 1.15. Weighted RRF ranking depends on the ratio of the weights, so the order is the same as the general route.
- **Reproduce:** `route_rrf_weights("comparison", cfg)` returns `(1.15, 1.15)` for default weights `(1.0, 1.0)`.
- **Impact:** The comparison route does not change retrieval.
- **Severity:** Low
- **Proposed fix:** Choose a distinct dense/sparse ratio only with an explicit ranking decision. Left unchanged in this pass.

### L2 — pgvector `type` equality is case-insensitive

- **Area:** Schema translation
- **File:** `src/local_rag/index/filters_pgvector_clause.py:56-58`
- **What is wrong:** pgvector compares `lower(metadata->>'type')`. Chroma and BM25 equality are exact. Indexed `type` values are stored lowercased (`tests/test_schema_translation.py:115-117`), so normal rows still match.
- **Reproduce:** `translate_index_filter_to_sql({"type": {"$eq": "PDF"}})` emits `lower(...)`.
- **Impact:** A mixed-case stored type would match on pgvector and miss on the other backends.
- **Severity:** Low
- **Proposed fix:** Keep the case-insensitive compare unless a mixed-case corpus shows up. Documented only.

### L3 — Chunk overlap is approximated as four characters per token

- **Area:** Ingestion / chunk boundaries
- **File:** `src/local_rag/ingest/chunking_helpers.py:27-38`
- **What is wrong:** `chunk_overlap_tokens` is multiplied by 4 and passed to a character splitter. The overlap is not measured in embedding tokens.
- **Reproduce:** Set overlap to 64 tokens. The splitter overlap is 256 characters.
- **Impact:** Overlap length varies with token density. This is the current splitter design, not a broken boundary calculation.
- **Severity:** Low
- **Proposed fix:** None in this pass.

### L4 — RRF writes the fusion score over `vector_score`

- **Area:** Retrieval / fusion
- **File:** `src/local_rag/index/fusion.py:62-66`
- **What is wrong:** After fusion, `vector_score` holds the RRF score, not the dense similarity. Later fallback ranking and the skipped confidence gate both read that field.
- **Reproduce:** Fuse one list with weight 1 and `k=60`. Rank 1 has `vector_score == round(1/61, 4)`.
- **Impact:** Callers that treat `vector_score` as cosine similarity after hybrid search see RRF scores. Existing tests lock this behavior.
- **Severity:** Low
- **Proposed fix:** None in this pass. Changing the field would change fallback ranking.

## Residual behavior left unchanged

### S1 — Confidence gate is skipped when the reranker does not run

- **File:** `src/local_rag/retrieval/__init__.py:150-169`
- **Why it stays:** Hybrid RRF scores are around 0.02. Applying the 0.45 rerank threshold would mark every reranker outage as `no_match`. `tests/test_retrieval_parts_a_e.py:132-164` requires status `ok` for that fallback. The residual risk is that weak hybrid hits are returned as `ok` while the reranker is down.

### S2 — Parent-child fusion collapses chunks that share a `section_id`

- **File:** `src/local_rag/index/fusion.py:10-15`, `src/local_rag/index/parent_child.py:33-36`
- **Why it stays:** Fusion prefers `section_id` so child chunks roll up to one section. That is the parent-child retrieval design.

### S3 — Client Stop aborts the browser stream only

- **File:** `ui/src/pages/QueryPage.test.jsx:69-84`
- **Why it stays:** The UI test expects Stop to abort the client stream. The server generate loop has no cancel token. Changing that needs a streaming-cancel contract.

### S4 — `mcp_instructions` are not appended to the answer system prompt

- **File:** `src/local_rag/generation/config.py:34-35`, `services/mcp_gateway/server.py:81`
- **Why it stays:** The MCP gateway prepends org MCP instructions to tool results. The answer pipeline uses `answer_system`. These are separate prompt channels.

### S5 — Provider failures on non-stream generate return an in-body failure string

- **File:** `src/local_rag/generation/pipeline.py:171-182`
- **Why it stays:** The pipeline catches the LLM error and returns `GENERATION_FAILED_PREFIX`. HTTP mapping lives above this layer. Existing generation tests expect the no-LLM statuses to skip the model.

### S6 — Grounding note is applied to the finished answer

- **File:** `src/local_rag/generation/grounding.py:57-80`
- **Why it stays:** Streaming emits tokens first and runs `finalize_generated_answer` on the completed text (`api/services/project_generate.py:322-324`). The note cannot appear before the stream ends.

## Unverified suspicions

These were not reproduced and are not counted as confirmed bugs.

- **U1:** Idempotency reads return `None` on Redis errors (`api/jobs/ingest_queue.py:519-525`), which can disable dedupe. A duplicate start was not reproduced in this environment.
- **U2:** API-key cache TTL after revoke. The cache code was not re-read in this pass.
- **U3:** `last_synced_kb_revision` is process-global (`src/local_rag/vectorstore/revision.py:12`). `get_db()` is keyed by snapshot path and collection, so a skipped reload may still search the correct manager. A wrong-collection bind was not reproduced.
- **U4:** Anthropic streaming yield shape. The provider stream path was not executed here.

## Areas checked with no additional confirmed defect

- Query expansion caps and HyDE fallback (`query_expansion.py`, `search_expansion.py`).
- Dense search on Chroma, pgvector, and Qdrant applies org scope on `query_by_text`.
- BM25 search filters candidates with the same `where` object before scoring, and rebuild loads the active project sidecar.
- API search builds filters with `require_org_id=True`.
- Empty query, empty KB, and KB-not-ready paths return empty outcomes.
- Query-cache entries are cloned, and the epoch is part of the key. The missing piece is store identity (R1).
- Non-stream generate uses resolved pipeline prompts and checks grounding on the finished answer.
- Citations are unique source names from the ranked hits used for generation.
