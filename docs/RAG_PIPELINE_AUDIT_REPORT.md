# RAG Pipeline Architecture — Definitive Gap Analysis & Remediation Blueprint

> **Audit Scope:** End-to-end codebase analysis — ingestion kernel, retrieval orchestration, generation pipeline, design/compilation layer, and UI builder frontend.
> **Auditor Role:** Veteran Principal AI Systems Architect & RAG Auditor
> **Branch audited:** `import/codebase-new`
> **Date:** 2026-06-14

---

## Table of Contents

1. [Executive Gap Analysis Matrix](#1-executive-gap-analysis-matrix)
2. [Detailed Failure-Mode Log](#2-detailed-failure-mode-log)
   - 2A. Ingestion Pipeline Failures
   - 2B. Retrieval & Routing Failures
   - 2C. Generation & Grounding Failures
   - 2D. Pipeline Design & Compilation Failures
   - 2E. Frontend & API Contract Failures
3. [Veteran-Grade Architectural Remediation Blueprint](#3-veteran-grade-architectural-remediation-blueprint)
   - 3A. Ingestion Overhaul
   - 3B. Unified Retrieval Strategy
   - 3C. Zero-Hallucination Prompt Framework

---

## 1. Executive Gap Analysis Matrix

Each row maps an enterprise query archetype to the system's current readiness, with root-cause rationale drawn directly from the audited code.

| Query Archetype | Status | Root-Cause Rationale |
|---|---|---|
| **Multi-Hop Cross-Collection Queries** | ⚠️ Partially Capable | Multi-hop exists (`multi_hop.py`) but decomposes with a regex pattern splitter (`_SPLIT_PATTERN = re.compile(r"\s+and\s+|\s*;\s*|\?\s+")`) — not an LLM decomposer. Semantic sub-questions that do not contain literal `and`, `;`, or `?` boundaries produce zero subqueries. All hops run against **one collection** (`vectorstore.search_with_diagnostics` single namespace); no cross-collection fan-out is implemented. |
| **Long-Form Document Synthesis (RFP/SOW)** | 🔴 Critical Vulnerability | `max_results` is capped at 20 (`Field(default=5, ge=1, le=20)` in `generate.py:56`). Context window assembly relies on `trim_results_to_token_budget` with no maximum synthesis budget enforcement above the LLM's hard `max_output_tokens` limit (default 4 096 tokens). No section-by-section iterative synthesis loop exists. For a 50-page RFP requiring 200+ chunk citations, the system silently caps at 20 chunks and generates an incomplete answer. |
| **Template-Driven Form Filling & Schema Mapping** | ⚠️ Partially Capable | The `render_template` function (`prompts.py:16`) performs simple `{{variable}}` substitution. There is no field-mapping layer that matches retrieved content to named template slots. Unknown variables are left as-is (silently dropped via `variables.get(key, match.group(0))`). No schema validation enforces that required template fields are populated before generation. |
| **Comparative & Gap-Analysis Processing** | ⚠️ Partially Capable | The query router classifies "comparison" queries (`query_routing.py:16`) and adjusts RRF weights, but performs no structural parallel retrieval (e.g., retrieve Entity A and Entity B independently then compare). The LLM receives a merged context window containing interleaved chunks from both entities; gap detection depends entirely on emergent LLM behavior with no enforced comparative structure. |
| **Precision Needle-in-a-Haystack Extraction** | ⚠️ Partially Capable | Confidence gating (`_passes_confidence_gate`) exists but has a dual-path acceptance logic: a chunk passes if `top_score >= threshold` **OR** if it leads #2 by `confidence_margin`. This "cluster gate" can promote a low-confidence hit as long as #2 is slightly lower. Default `min_ratio = 0.12` in grounding is dangerously permissive — an answer sharing 12% of tokens with context is accepted as grounded. |
| **Compliance, Governance & Regulatory Auditing** | 🔴 Critical Vulnerability | No citation matching or post-generation source attribution verification exists. `grounding.py` performs a bag-of-words token overlap check with a 12% acceptance ratio — not citation verification. The system prompt is user-configurable and has no hard-coded compliance guardrails. The template validation (`validate_generation_config`) only warns in logs; it does not block generation. No lineage trail from generated statement back to source chunk is produced. |

---

## 2. Detailed Failure-Mode Log

### 2A. Ingestion Pipeline Failures

#### 2A-1. Fixed-Character Chunking Regardless of Document Structure

**Location:** `src/local_rag/ingest/chunking_helpers.py:27-37`, `chunkers/recursive.py:10-17`

**Finding:** The default prose splitter is `RecursiveCharacterTextSplitter` using `chunk_size = max(256, chunk_size_tokens * 4)` character approximation. The `SemanticTextChunker` (`chunkers/semantic.py`) uses the same character-per-token approximation (`_CHARS_PER_TOKEN = 4`) with sentence-boundary splitting via a regex `(?<=[.!?])\s+`. Neither splitter is aware of document logical structure — a 3-page table of contents is chunked identically to a 3-page regulatory clause. For prose, sections are split by markdown headers (`MarkdownHeaderTextSplitter` with H1/H2/H3 — `chunking.py:18-22`) but only after MarkItDown conversion, which loses the structural fidelity of complex documents.

**Failure Mode (Information Loss):** A compliance regulation clause that spans 600 characters and refers to a prior sub-clause 1 200 characters earlier will be split into two unlinked chunks. The retrieval engine cannot recover the relationship because no cross-chunk reference metadata exists. A query for "clause 3.2 penalty conditions" may retrieve the penalty amount but not the applicability condition.

---

#### 2A-2. PDF Page Boundary Detection is Fragile

**Location:** `src/local_rag/ingest/parse_files.py:198-235`

**Finding:** The PDF parsing path uses `pdfplumber` for table extraction (per-page `extract_tables()`), then raw `page.extract_text()` for prose. If `pdfplumber` is not installed, it silently falls back to MarkItDown (`_parse_prose`). The MarkItDown PDF fallback splits on `\n---\n` boundaries, then on form-feed `\f` characters. The code itself warns: `"no page boundaries detected via MarkItDown — entire document treated as one section (page=1)"`. This means a 200-page regulatory document becomes a single chunk, exceeding any reasonable embedding model context and being silently truncated by the byte budget (`ParsedFileByteBudget`).

**Failure Mode (Information Loss):** Dense PDFs without `pdfplumber` (or those that yield no form-feed characters) produce one giant chunk that is truncated at the byte budget limit. Everything past the budget is dropped with no error to the user — only a log warning.

---

#### 2A-3. No LLM-Based Metadata Enrichment at Ingest Time

**Location:** `src/local_rag/ingest/chunk_meta.py`, `chunk_meta_optional.py`

**Finding:** Metadata attached to chunks at ingest time includes: `source`, `type`, `page`, `total`, `heading`, `doc_hash`, `ingested_at`, `chunk_index`, `project_id`, `org_id`, optional `chunk_kind`, `sheet_name`, `row_index`, `period`, `group_label`. There is no step where an LLM or classifier assigns semantic tags such as document intent, regulatory category, risk classification, product category, or cross-reference markers. The `doc_enricher.py` file exists in the ingest package, but enrichment is gated by `ingest_cfg.enrich` flag and only activated when the `enrich` block is on the canvas. Even when enabled, the enricher contract (`contracts/enricher.py`) is a plugin interface with no built-in LLM enricher shipping in the framework.

**Failure Mode (Contextual Pollution):** With no semantic taxonomy, metadata filters in `GenerateRequest` (`filter_doc_type`, `filter_corpus_type`, `filter_business_unit`) rely entirely on values set at ingest time via environment-level corpus tags or manual document tagging. If a collection mixes regulatory documents, product specs, and pricing tables without corpus_tags, every query retrieves from all document types simultaneously, polluting the context window.

---

#### 2A-4. Excel/Tabular Row Chunks Lose Cross-Row Relationships

**Location:** `src/local_rag/ingest/tabular/chunk_emitters.py` (via `yield_sheet_chunks`), `parse_files.py:141-163`

**Finding:** Tabular ingest creates a "P1 summary" chunk per sheet plus "P0 key-value row" chunks per row. This is semantically correct for row-level lookups but fragments transactional relationships. A multi-row pricing table with a header row defining conditions and data rows defining values becomes chunks that individually lack the header context. The `rerank_text` field (`chunk_meta.py:157`) is truncated to 1 800 characters — for wide tables, column headers are truncated before row data.

**Failure Mode (Information Loss):** A query for "what is the discount rate for orders over $50,000" retrieves the row chunk with the discount percentage but may not retrieve the condition row that defines the $50,000 threshold as a separate chunk. The LLM sees the number without the condition and either invents the condition or produces a partial answer.

---

### 2B. Retrieval & Routing Failures

#### 2B-1. Multi-Hop Decomposer is Regex-Based, Not Semantic

**Location:** `src/local_rag/retrieval/multi_hop.py:10-27`

**Finding:**
```python
_SPLIT_PATTERN = re.compile(r"\s+and\s+|\s*;\s*|\?\s+", re.I)
_MIN_SUBQUERY_CHARS = 12
```
The decomposer splits on literal `and`, semicolons, and question marks. Sub-queries shorter than 12 characters are dropped. A query such as "Compare the compliance requirements for SOC2 versus ISO27001 and identify which controls are missing from our current policy" will produce subqueries `["Compare the compliance requirements for SOC2 versus ISO27001", "identify which controls are missing from our current policy"]` — losing the comparative framing. A query like "Summarize the RFP technical requirements and map them to our solution's capabilities" splits on `and` producing a partially contextless second subquery `"map them to our solution's capabilities"` where the pronoun `them` has no referent.

**Failure Mode (Contextual Pollution):** Truncated subqueries without pronoun resolution retrieve irrelevant chunks. Merged results from all hops (`merge_search_results` dedupes by vector score) mix high-confidence hits from the first query with low-confidence hits from incomplete sub-queries, bloating the context window with marginally relevant content.

---

#### 2B-2. Single-Collection Retrieval — No Cross-Collection Fan-Out

**Location:** `src/local_rag/retrieval/search_orchestrator.py:41-70`, `retrieval_execute_phases.py:111`

**Finding:** `vectorstore.search_with_diagnostics` is called with a single `where` filter that limits results to `project_ids` in scope (set by `org_scoped_execution`). The `SearchOrchestrator` fans out across multiple **providers** (dense, sparse, hybrid) against the same namespace. There is no mechanism to issue parallel retrievals against distinct collection namespaces and merge results. The `GenerateRequest.filter_corpus_type` and `filter_group_label` filters exist but operate as metadata predicates within a single search call — not as collection selectors.

**Failure Mode (Information Loss):** An enterprise RAG query that requires correlating information from a "contracts" collection and a "regulatory" collection within the same organization will retrieve from whichever collection has denser embedding coverage of the query terms. The other collection is silently ignored unless the user separately queries it.

---

#### 2B-3. Confidence Gate Has a Cluster-Acceptance Bypass

**Location:** `src/local_rag/retrieval/__init__.py:222-237`

**Finding:**
```python
def _passes_confidence_gate(ranked, threshold, *, confidence_margin):
    if not ranked:
        return False
    top_score = ranked[0].rerank_score
    if top_score >= threshold:
        return True
    margin = confidence_margin
    if len(ranked) >= 2 and (top_score - ranked[1].rerank_score) >= margin:
        return True
    return False
```
A result set where `top_score = 0.30` and `ranked[1].rerank_score = 0.24` with `confidence_margin = 0.05` and `threshold = 0.45` **passes the gate** because `0.30 - 0.24 = 0.06 >= 0.05`. This allows retrieval results with scores well below the threshold to reach the LLM whenever the top result leads the second by any margin exceeding `confidence_margin`.

**Failure Mode (Deterministic Hallucinations):** The LLM receives weakly-relevant context (score 0.30 where threshold is 0.45) and is asked to generate an answer grounded in that context. The answer-system prompt is user-configurable; if it does not explicitly instruct refusal when context is weak, the LLM generates a plausible-sounding answer derived from that weakly-matched content.

---

#### 2B-4. Reranker Failure Falls Back to Vector-Only Ordering Without Gate Re-Evaluation

**Location:** `src/local_rag/retrieval/__init__.py:182-219`

**Finding:** When the reranker is unavailable or throws, `_rerank_with_fallback` returns `_vector_only_ranking` and sets `reranker_used=False`. Downstream in `_resolve_retrieval_status`, when `reranker_used=False` the confidence gate check is **skipped entirely**:
```python
if reranker_used and not _passes_confidence_gate(...):
    return "no_match", "..."
```
This means if the reranker is down, all retrieved chunks (regardless of vector similarity score) are sent to the LLM.

**Failure Mode (Deterministic Hallucinations):** If the reranker service is unavailable, every query that retrieves any chunks produces an LLM answer — even when top vector similarity is 0.05. The system logs a warning but does not raise an error or return a `no_match` status.

---

#### 2B-5. Query Routing is Keyword-Heuristic, Not Intent-Aware

**Location:** `src/local_rag/retrieval/query_routing.py:12-36`

**Finding:** Query classification uses three regex patterns: `_LIST_PREFIX`, `_COMPARISON`, `_FACTUAL`. These adjust RRF weights but do not change retrieval strategy. A query classified as "factual" gets `rrf_weight_dense * 1.35` — it still retrieves from the same collection with the same top-k. There is no intent routing that selects different system prompts, different collections, or different chunk_kind filters based on query type.

**Failure Mode (Contextual Pollution):** A "factual" query retrieving a specific clause number from a regulatory document gets weighted toward dense retrieval (semantic similarity). If the document uses legal boilerplate that is semantically similar to many clauses, the top-k results may contain many related clauses but not the specific one sought. No filter on `chunk_kind=section_label` or structural metadata restricts the search to definitional sections.

---

### 2C. Generation & Grounding Failures

#### 2C-1. Grounding Check is a Bag-of-Words Token Overlap — Not Citation Verification

**Location:** `src/local_rag/generation/grounding.py:10-71`

**Finding:**
```python
def groundedness_ratio(answer: str, context: str) -> float:
    answer_tokens = _token_set(answer)
    context_tokens = _token_set(context)
    overlap = answer_tokens & context_tokens
    return len(overlap) / len(answer_tokens)
```
This measures the fraction of answer words (≥4 chars) that appear anywhere in the context string. It does not verify that specific factual claims (numbers, dates, entity names, clause references) are grounded in the source that actually contains them. An answer that invents a statistic but uses words from the context (e.g., "compliance", "requirement", "penalty") will pass with a ratio well above the 12% threshold.

The `_grounding_check_enabled()` function has conditional logic that checks `grounding_check_active(mode, llm_configured=...)`. In auto mode, if an LLM is not configured, the check is disabled. The resulting annotation is a footnote appended to the answer — it does not block delivery or trigger re-generation.

**Failure Mode (Deterministic Hallucinations):** The system can produce factually incorrect answers (invented numbers, wrong clause references, incorrect dates) that pass the grounding check because they share vocabulary with the context, while the specific claims are fabricated. The "grounded" annotation provides false confidence to downstream consumers.

---

#### 2C-2. System Prompt Has No Hard-Coded Refusal Guardrails

**Location:** `src/local_rag/generation/config.py:63-74`, `generation/prompts.py:16-21`

**Finding:** `validate_generation_config` only checks that `answer_system` is non-empty and that `user_template` contains `{{question}}` or `{{context}}` (either one — not both). The system prompt content is entirely user-defined via files or manifest. There is no mandatory instruction block injected at runtime that forces:
- Citation of specific sources before making claims
- Explicit refusal when context does not contain the answer
- Prohibition on numerical inference or extrapolation

The `DEFAULT_USER_TEMPLATE = "{{context}}\n\nQuestion: {{question}}"` provides no grounding instructions at all — just raw context followed by a question.

**Failure Mode (Deterministic Hallucinations):** If a user configures a permissive system prompt (or leaves it minimal), the LLM will confidently answer questions even when context is absent or contradictory. For RFP generation, this means sections with no matching source material are silently synthesized from the LLM's training data.

---

#### 2C-3. Context Window Assembly Has No Deduplication

**Location:** `src/local_rag/generation/pipeline.py:73-80`

**Finding:** `compile_context` calls `trim_results_to_token_budget(ranked)` then `formatter.format(trimmed)`. There is no deduplication step for near-identical chunks (e.g., the same regulatory clause indexed from multiple documents with minor formatting differences). The `merge_search_results` in multi-hop deduplicates by `result_fusion_key` (exact chunk ID match), but near-duplicate content in different chunks is not detected.

**Failure Mode (Contextual Pollution):** For RFP responses, the same boilerplate clause from a template document and a completed contract may appear as two separate high-scoring chunks. Both are included in context, doubling their representation and consuming token budget that could contain unique, differentiating content. The LLM may produce redundant output or hallucinate a conflict between the two near-identical sources.

---

#### 2C-4. Stream Generation Bypasses `apply_grounding_check`

**Location:** `src/local_rag/generation/pipeline.py:159-202` vs. `api/routes/generate.py:229-318`

**Finding:** In `GenerationPipeline.retrieve_and_generate` (non-streaming), `apply_grounding_check` is explicitly called (line 146). In `stream_generate` (the `async for token in llm.generate_stream_async` path), there is **no grounding check**. The streaming route in `generate.py` also does not call `apply_grounding_check` — it calls `sanitize_generation_answer` only. Streamed answers bypass the only post-generation safety control in the system.

**Failure Mode (Deterministic Hallucinations):** All UI-initiated generation uses the streaming endpoint (`/api/projects/{projectId}/generate/stream`). This is the default user-facing code path. The grounding check exists only for the non-streaming, non-default path.

---

### 2D. Pipeline Design & Compilation Failures

#### 2D-1. Concurrent Save Race Condition — Blind Overwrites

**Location:** `src/local_rag/design/versioning.py:59-70`, `api/services/builder_design_version.py:17-29`

**Finding:**
```python
def check_version_conflict(stored_version, expected_version, force=False):
    if force or expected_version is None:
        return  # SILENT PASS
    if int(stored_version) != int(expected_version):
        raise ValueError(...)
```
`expected_version` is `None` when no `If-Match` header is sent and no `design_version` is in the request body. The API does not require `If-Match` — it is optional. A client that never sends `If-Match` (e.g., a programmatic integration or a user who ignores the conflict modal) will **always overwrite** any concurrent change.

**Failure Mode:** Multi-user collaborative pipeline design has no conflict protection for clients that don't send `If-Match`. In a CI/CD scenario where two pipeline deployments run simultaneously, the second deploy silently destroys the first.

---

#### 2D-2. Optional Block Compilation is Not Idempotent

**Location:** `src/local_rag/design/pipeline_compile.py:64-94`

**Finding:** When the `multi_hop` block is on the canvas, the compiler forcibly sets `retrieve["multi_hop_mode"] = "on"` — unconditionally overriding any user-set value of `"off"`. If a user adds the multi_hop block to the canvas intending to have it available but configured as off, the compiler overrides that intent. Removing the block later does not automatically reset the compiled manifest — the previous forced value remains until a full recompile.

**Failure Mode:** Compilation is not deterministic. The same canvas state + user defaults can produce different manifest outputs depending on prior compile history. This makes reproducible pipeline deployments impossible.

---

#### 2D-3. Manifest Merge is Order-Sensitive and Lossy

**Location:** `src/local_rag/project/manifest.py:173-196`

**Finding:** `merge_stack_slice()` performs `{**self.retrieval, **retrieval_raw}` — incoming values win on collision. There is no audit trail of what was replaced. A platform-level config that sets `mode: hybrid` will be overwritten by a library-level config that sets `providers: [chroma-dense]` without explicitly setting `mode`, resulting in a manifest with `mode: hybrid` and `providers: [chroma-dense]` — a combination that may be semantically invalid (hybrid mode requiring a sparse provider).

---

#### 2D-4. Provider Registry Silently Degrades on Unknown Names

**Location:** `src/local_rag/retrieval/providers/registry.py:106-113`

**Finding:** Unknown provider names are silently skipped with a `log.warning`. If all requested providers are unknown, the system falls back to `ChromaDenseProvider` — but `RETRIEVAL_PROVIDERS` environment variable retains the invalid value, causing a permanent mismatch between declared configuration and runtime behavior. No error is surfaced to the user or builder UI.

---

### 2E. Frontend & API Contract Failures

#### 2E-1. Streaming Answer Bypasses Grounding at Both Layers

As documented in 2C-4 — the streaming path (`generate/stream`) in the backend skips `apply_grounding_check`. The frontend (`OperateGeneratePreview.jsx`) always uses the streaming endpoint. This means grounding warnings are never shown in the production UI.

#### 2E-2. Unsaved Pipeline Changes Are Silently Lost

**Location:** `ui/src/pages/builder/canvas/studio/useCanvasDirtyState.js:28-35`

**Finding:** The dirty-state hook sets `event.returnValue = ''` on `beforeunload`, which modern browsers (Chrome 87+, Firefox 95+, Safari 15.4+) ignore for security reasons. Users closing a browser tab with unsaved pipeline changes receive no confirmation dialog. Pipeline configurations are lost silently.

#### 2E-3. Generation Question Has No Length Validation

**Location:** `ui/src/pages/builder/OperateGeneratePreview.jsx:52-63`, `ui/src/studio/query-contract.js:94-104`

**Finding:** The `buildProjectGenerateBody` function validates non-empty trimmed text but imposes no maximum length. The backend `GenerateRequest` model accepts `question: str` with no maximum. An adversarial or malfunctioning client can send extremely long queries that consume excessive embedding tokens and inflate response latency without any rate or size control.

#### 2E-4. Block Update Patches Applied Without Schema Validation

**Location:** `LibraryPipelineCanvas.jsx:225-234` (frontend patch merge), `api/routes/builder.py:488-496` (backend)

**Finding:** Frontend sends patch objects that are merged into the design with no schema validation before the merge. Malformed patches (e.g., setting `chunk_size_tokens` to a string) pass through the UI merge and reach the backend. Backend validation (`validate_library_design`) catches structural errors but does not validate field types or value ranges within block configs.

---

## 3. Veteran-Grade Architectural Remediation Blueprint

### 3A. Target Ingestion Overhaul

#### 3A-1. Layout-Aware Semantic Chunking

Replace the current dual-path (tabular KV + MarkItDown prose) with a three-tier document model:

**Tier 1 — Structural Parse (Document Model Layer)**

All documents must produce a hierarchical parse tree before chunking:

```
Document
  ├── Section (H1: "3. Technical Requirements")
  │     ├── SubSection (H2: "3.1 Compliance")
  │     │     ├── Paragraph: "All systems must..."
  │     │     ├── Table: [headers, rows] (preserved as a unit)
  │     │     └── List: ["item 1", "item 2"]
  │     └── SubSection (H2: "3.2 Security")
  └── Appendix (H1: "A. Definitions")
```

Implementation approach:
- For PDF: Use `pdfplumber` for table extraction (already present) + `PyMuPDF` for text blocks with bounding-box metadata (font size → heading level heuristic). This preserves column layout.
- For DOCX/PPTX: Use `python-docx` directly instead of MarkItDown to access `paragraph.style.name` (Heading 1/2/3) and native table objects.
- For HTML: Parse with `BeautifulSoup`, walking the DOM to extract structural hierarchy before stripping tags.

**Tier 2 — Logical Chunking with Cross-Reference Metadata**

After structural parse, chunk at logical unit boundaries, not character counts:

```
Algorithm: structure_aware_chunk(section_tree, max_tokens=512)

1. Walk sections depth-first.
2. If section.token_count <= max_tokens: emit section as ONE chunk.
3. If section.token_count > max_tokens:
   a. For each paragraph/table/list within section:
      - Emit as child chunk with parent_section_id reference
      - Carry H1/H2/H3 breadcrumb into each child chunk
4. Tables: ALWAYS emit as atomic units. If table exceeds max_tokens,
   emit header_row + N-row slices, each carrying the header row as prefix.
5. Cross-reference detection: if paragraph contains "see Section X.Y"
   or "as defined in Appendix A", store cross_ref_ids=[X.Y, A] in metadata.
```

**Tier 3 — Automated Multi-Tier Metadata Tagging**

At ingest time, run a lightweight classifier (not a full LLM call — use a local classifier or rule-based tagging) to assign:

```python
# Required metadata fields for every chunk
required_meta = {
    # Structural lineage
    "section_breadcrumb": "3 > 3.1 > Compliance",   # H1 > H2 > H3
    "section_depth": 2,
    "chunk_kind": "paragraph|table|list|heading",
    "parent_section_id": "uuid-of-parent-section-chunk",
    "cross_ref_ids": ["A.1", "3.2"],                  # parsed cross-references

    # Content taxonomy (rule-based or small classifier)
    "content_category": "requirement|definition|procedure|evidence|pricing",
    "entity_mentions": ["SOC2", "ISO27001"],           # NER pass

    # Isolation & lineage
    "project_id": "...",
    "org_id": "...",
    "doc_hash": "...",
    "source": "RFP_2024_v3.pdf",
    "ingested_at": "ISO8601",
    "chunk_index": 42,
    "page": 7,

    # For tabular
    "sheet_name": "Pricing",
    "row_index": 15,
    "table_header_row": "Product | Unit | Price | Conditions",
}
```

The `content_category` classifier can be a simple keyword-list tagger (requirements docs contain "shall", "must", "required"; definitions contain "means", "defined as"). This enables `filter_chunk_kind=requirement` at query time.

---

#### 3A-2. PDF Parsing Hardening

Mandatory remediation steps:

1. Make `pdfplumber` a required dependency, not an optional one. Remove the silent MarkItDown fallback for PDFs. If pdfplumber fails on a specific page, log the error and skip that page — do not fall back to treating the entire document as one chunk.

2. Add an explicit byte budget guard that raises an error (not a silent log) when a single document section exceeds the budget:
```python
if byte_budget.exceeded():
    raise IngestBudgetExceededError(
        f"{filepath.name}: section at page {page_num} exceeds parse budget. "
        "Split the document or increase INGEST_MAX_SECTION_BYTES."
    )
```

3. Add a post-ingest verification step that compares expected page count (from pdfplumber `len(pdf.pages)`) to chunks produced, alerting when coverage falls below 80%.

---

### 3B. Unified Retrieval Strategy

#### 3B-1. Semantic Query Decomposer (Replace Regex Multi-Hop)

Replace `multi_hop.py` regex decomposer with a structured two-stage decomposition:

**Stage 1 — Intent Classification (local, no LLM)**

```
IntentSchema:
  primary_intent: "synthesis" | "extraction" | "comparison" | "gap_analysis" | "compliance"
  entities: list[str]          # Named entities detected
  requires_multi_collection: bool
  time_scope: str | None       # "2023", "Q4", "latest"
  structural_scope: str | None # "section 3", "appendix A", "pricing table"
```

Classification via regex + entity recognition (spaCy NER or equivalent). No LLM call required.

**Stage 2 — Subquery Generation (LLM-assisted, cached)**

When `primary_intent` is `comparison`, `gap_analysis`, or `synthesis` with multiple entities:

```
system: You are a query decomposer. Given a user question, produce 2-4 focused
sub-questions that together cover all the information needed to answer the
original question. Each sub-question must be self-contained (no pronouns
referring to other sub-questions). Output JSON array only.

user: "Compare the SOC2 and ISO27001 compliance controls for data encryption"

output: [
  "What are the SOC2 compliance controls for data encryption?",
  "What are the ISO27001 compliance controls for data encryption?",
  "What are the differences between SOC2 and ISO27001 data encryption requirements?"
]
```

Cache decompositions by query hash to avoid repeated LLM calls for identical queries.

---

#### 3B-2. Cross-Collection Parallel Retrieval Architecture

Implement a `MultiCollectionOrchestrator` that replaces the single `vectorstore.search_with_diagnostics` call:

```
Algorithm: parallel_cross_collection_retrieve(
    subqueries: list[str],
    target_collections: list[str],
    max_results_per_collection: int,
    where_per_collection: dict[str, dict]
) -> MergedRetrievalResult

1. For each (subquery, collection) pair: issue concurrent search call
   - Use asyncio.gather() or a thread pool
   - Each call uses its own where filter for the collection
   - Timeout per call: configurable, default 5s
2. Collect results per (subquery, collection)
3. Apply per-collection RRF fusion within each subquery's results
4. Apply cross-collection RRF fusion across subqueries
5. Tag each result with source_collection and source_subquery metadata
6. Return ranked list with full provenance
```

This requires extending the existing `SearchOrchestrator` to accept a `collection_id` parameter, passed as a filter to the underlying vector store.

---

#### 3B-3. Confidence Gate Hardening

Replace the cluster-acceptance bypass with a strict primary threshold:

```python
def _passes_confidence_gate(ranked, threshold, *, confidence_margin):
    if not ranked:
        return False
    top_score = ranked[0].rerank_score
    # REMOVE cluster bypass — strict threshold only
    return top_score >= threshold
```

Additionally: when reranker is unavailable, apply a separate `vector_fallback_threshold` (configurable, recommended default: 0.65) to the vector similarity score. Never bypass confidence gating regardless of reranker availability:

```python
if not reranker_used:
    vector_threshold = retrieval_cfg.vector_fallback_threshold  # new config field
    ranked = [r for r in ranked if r.vector_score >= vector_threshold]
    if not ranked:
        return "no_match", "Reranker unavailable; no results cleared fallback threshold."
```

---

#### 3B-4. Context Window Assembly with Deduplication

Before sending to the LLM, apply near-duplicate detection on the ranked results:

```
Algorithm: deduplicate_context(ranked: list[SearchResult], similarity_threshold=0.92)

1. For each pair (i, j) where i < j:
   - Compute Jaccard similarity on token sets of result.document
   - If similarity >= threshold: drop the lower-scoring result
2. For multi-collection results: prefer results from the collection
   that was the primary target for the matching subquery
3. Apply token budget trim AFTER deduplication
```

For long-form synthesis (RFP/SOW generation), implement an iterative synthesis loop:

```
Algorithm: iterative_synthesis(question, collection, chunk_budget=20)

1. Split question into sections: [intro, requirements, approach, pricing, ...]
   (using the LLM decomposer or a template-driven section list)
2. For each section:
   a. Retrieve chunk_budget chunks relevant to that section
   b. Generate section answer with strict grounding prompt
   c. Append to running document with section header
3. Combine all section answers
4. Run a final "consistency pass" to fix cross-references
```

This requires a section decomposition API and a session-level context accumulator — both absent from the current architecture.

---

### 3C. Zero-Hallucination Prompt Framework

#### 3C-1. Mandatory System Prompt Template

The following system prompt structure must be injected by the framework **before** any user-defined system prompt content, and cannot be overridden:

```
=== FRAMEWORK GROUNDING CONTRACT (IMMUTABLE) ===

You are a document-grounded answer engine. Your answers MUST comply with
ALL of the following rules without exception:

RULE 1 — STRICT SOURCE ATTRIBUTION
Every factual claim you make must be directly drawn from the retrieved
context provided below. Before stating any fact, you must identify which
source document and which section contains that fact.

RULE 2 — EXPLICIT REFUSAL ON DATA ABSENCE
If the retrieved context does not contain sufficient information to answer
any part of the question, you MUST state explicitly:
"[INSUFFICIENT DATA: The retrieved context does not contain information
about <specific topic>. This section cannot be completed from the
available knowledge base.]"
Do NOT attempt to infer, extrapolate, or generate plausible-sounding
content for missing information.

RULE 3 — NUMERICAL & DATE PRECISION
All numbers, dates, percentages, and monetary values must be copied
verbatim from the source context. Never round, estimate, or interpolate.
If a number appears inconsistently across sources, state all versions:
"[CONFLICT: Source A states $1.2M; Source B states $1.5M. Manual
verification required.]"

RULE 4 — CITATION FORMAT
End every paragraph with inline citations in the format:
[Source: {filename}, Page {page}, Section: {heading}]
If multiple sources support a claim, list all citations.

RULE 5 — CONFIDENCE DECLARATION
Before your answer, state:
"Context coverage: {N} chunks retrieved from {M} source(s). Topics
covered: {list}. Topics NOT covered by retrieved context: {list}."

=== END FRAMEWORK GROUNDING CONTRACT ===

{user_defined_system_prompt}
```

This block is injected in `GenerationPipeline.__init__` before `effective_system_prompt()` is called, and cannot be removed by template configuration.

---

#### 3C-2. Structured Output Contract for Template-Driven Generation

For template-driven use cases (RFP/SOW form filling), replace the open-ended `user_template` with a structured output contract:

```python
# Template contract schema
TEMPLATE_SLOT_SCHEMA = {
    "type": "object",
    "properties": {
        "section_id": {"type": "string"},
        "content": {"type": "string"},
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "source": {"type": "string"},
                    "page": {"type": "integer"},
                    "heading": {"type": "string"},
                    "verbatim_excerpt": {"type": "string"}
                },
                "required": ["source", "page", "verbatim_excerpt"]
            }
        },
        "coverage_status": {
            "type": "string",
            "enum": ["COMPLETE", "PARTIAL", "INSUFFICIENT_DATA"]
        },
        "confidence_score": {"type": "number", "minimum": 0, "maximum": 1}
    },
    "required": ["section_id", "content", "citations", "coverage_status"]
}
```

Use LLM tool-calling / structured output mode to enforce this schema. Post-generation, validate that:
- All `COMPLETE` sections have at least one citation
- All `verbatim_excerpt` values are substrings of the actual retrieved context (exact match check)
- `INSUFFICIENT_DATA` sections are surfaced to the user rather than silently populated

---

#### 3C-3. Post-Generation Verification Workflow

Implement a mandatory post-generation verification pass for production-grade outputs:

```
Workflow: verify_generation_output(answer, retrieved_chunks, question)

Step 1 — Claim Extraction (LLM)
  - Extract all factual claims (numbers, names, dates, clause references)
  - Output: list[Claim{text, source_claimed}]

Step 2 — Citation Verification (Deterministic)
  - For each claim: search retrieved_chunks for exact or near-exact match
  - Verified: claim text appears verbatim or paraphrased in a source chunk
  - Unverified: no chunk contains the claimed fact
  - Output: list[ClaimVerdict{claim, verified, source_chunk_id|None}]

Step 3 — Failure Action
  - If any claim is unverified:
    a. Flag the claim with [UNVERIFIED] marker in the output
    b. Log claim + verdict for audit trail
    c. If unverified claims exceed threshold (e.g., >2): return
       generation_status="VERIFICATION_FAILED" alongside the flagged answer
  - Never silently pass an unverified answer

Step 4 — Audit Trail
  - Persist {question, answer, claims, verdicts, retrieved_chunks} to
    the generation audit log table
  - This log is the compliance evidence trail
```

---

#### 3C-4. Grounding Check Hardening

Replace the current bag-of-words ratio check with a claim-level verification approach. At minimum, enforce these two changes immediately:

1. **Apply grounding check on ALL code paths including streaming:**

```python
# In stream_generate(), after all tokens are collected:
answer_text = "".join(answer_parts)
grounded_answer, is_grounded = apply_grounding_check(
    sanitize_generation_answer(answer_text),
    context,
)
# Emit grounded_answer as the final 'done' payload
```

2. **Raise the minimum grounding ratio** from `0.12` (12%) to at least `0.40` (40%), and make it a hard configuration requirement rather than an environment variable default:

```python
# In manifest schema
"generation": {
    "grounding_min_ratio": 0.40,  # Required, validated at compile time
    "grounding_action": "warn|block",  # "block" refuses to return answer
}
```

---

## Summary: Critical Path Remediation Priority

| Priority | Fix | Risk if Deferred |
|---|---|---|
| **P0** | Apply grounding check to streaming path (`stream_generate`) | Every UI-generated answer has no safety net |
| **P0** | Require `If-Match` header on design save; return 428 if absent | Blind concurrent overwrites destroy pipeline configs |
| **P0** | Raise grounding ratio to 0.40; add `block` action mode | 12% ratio accepts almost-entirely fabricated answers |
| **P1** | Remove cluster-bypass from `_passes_confidence_gate` | Low-confidence results reach LLM silently |
| **P1** | Apply `vector_fallback_threshold` when reranker is unavailable | All queries produce answers regardless of relevance |
| **P1** | Enforce mandatory immutable grounding contract in system prompt | User-configurable prompts allow hallucination-permissive configs |
| **P1** | Fix `multi_hop.py` to use LLM decomposer, not regex | Compound questions decompose incorrectly, producing orphaned sub-queries |
| **P2** | Implement cross-collection parallel retrieval | Multi-collection queries silently query only one collection |
| **P2** | Replace character-count chunking with structure-aware chunking | Tables and regulatory clauses lose structural relationships |
| **P2** | Add post-generation citation verification workflow | No claim-level audit trail; compliance evidence non-existent |
| **P2** | Fix `useCanvasDirtyState` browser unload guard | Pipeline configs silently lost on browser close |
| **P3** | Add LLM-based taxonomy metadata at ingest time | Metadata filters are population-dependent; mixed collections degrade recall |
| **P3** | Implement iterative synthesis loop for long-form generation | RFP/SOW generation capped at 20 chunks; incomplete coverage |

---

*Report generated by automated multi-agent codebase audit. All findings cite specific file paths and line numbers verified directly against source code on branch `import/codebase-new`.*