# SmartD — Product Vision

> Working product name: **SmartD** (SmartDocument)
> Document purpose: Source-of-truth product vision for development decisions.
> Last updated: 2026-05-20

---

## Implementation map (as built in this repository)

Use this table when docs disagree — **code wins** for runtime behavior; **this document wins** for product intent.

| Vision concept | Shipped name in code | Location |
|----------------|---------------------|----------|
| SmartD product UI | **RAG Studio** | `ui/src/product/ProductApp.jsx` (port 3000) |
| Platform canvas | **Platform builder** tab | `PlatformBuilder.jsx`, `/api/builder/platform/*` |
| Per-library pipeline | **Libraries → Pipeline** | `LibraryBuilder.jsx`, `library.design.yaml` |
| Operate library | **Libraries → Operate** | `LibraryOperate.jsx`, `/api/ingest/*`, apply |
| Developer bench | **Bench** | `ui/src/bench/BenchApp.jsx` (port 3001), `/api/bench/*` |
| REST API | **RFP Knowledge Base API** | `api/main.py` (title legacy; serves SmartD/RAG Studio) |
| Kernel | **`local_rag`** | `src/local_rag/` |
| Org hierarchy | **Workspace** | `projects/_workspace/workspace.yaml`, `/api/workspace/*` |
| Runnable config per library | **`kb.project.yaml`** | `projects/<id>/`, compiled from design |
| Curated embedding presets (legacy) | **Search stacks** | `models/search_stacks.json`, `/api/projects/stacks` |
| Model catalog (Builder) | **catalog.json** | `models/catalog.json`, `/api/builder/models` |
| Scoped multi-library search | **Workspace search** | `POST /api/workspace/search` (kernel: `execute_scoped_search`) |
| Single-library search | **Search** | `POST /api/search` (active project) |
| Answer synthesis | **Generate** | `POST /api/generate`, `GenerationPipeline` |

**UI not mounted in product build:** `ui/src/pages/studio/RagStudio.jsx` (6-step wizard) remains in the tree for reference; entry point is `main.jsx` → `ProductApp`, not `RagStudio`.

**Doc index:** [README.md](README.md)

---

## 1. What SmartD Is

SmartD is a **low-code platform for building intelligent documentation systems powered by RAG (Retrieval-Augmented Generation)**. It lets both technical and non-technical users construct, configure, and operate knowledge bases — organizational "documentation brains" — without writing code.

Users design their system by dragging and connecting blocks on a visual canvas. The platform compiles those design choices into a running retrieval and answer-generation pipeline. The result is a queryable knowledge base that understands the organization's own documents and can answer questions grounded in them.

SmartD is built on top of an internal reusable framework called `local_rag`. The platform is the product. The framework is how we build and evolve the product faster.

---

## 2. Vision Statement

> Give any organization — regardless of technical depth — the ability to build a private, intelligent document brain: choose how documents are stored, indexed, searched, and answered; organize knowledge the way the organization actually works; and swap or extend every component as needs evolve.

---

## 3. Target Users

SmartD is designed first for **non-technical operators** — people who manage documents, run teams, or oversee knowledge workflows, and have no expectation of writing code. If it works for them, technical users find it equally simple.

| Persona | What they do in SmartD |
|---------|------------------------|
| **Knowledge Manager** | Builds and manages the organization structure, uploads documents, runs indexing |
| **Team Lead / Analyst** | Creates a document library for their team, configures search, tests queries |
| **IT / Platform Admin** | Selects models, sets API credentials, manages storage, reviews system health |
| **Developer (internal)** | Works with the `local_rag` SDK to extend the framework or build new templates |

There is **no RBAC in the MVP**. All users of a SmartD instance operate with the same access level.

---

## 4. Core Concepts

### 4.1 Organization

Every SmartD instance has exactly one **Organization** — the root of the knowledge hierarchy. The organization is required and cannot be removed. It serves as the tenant identifier for future multi-tenancy without requiring any RBAC changes in the MVP.

### 4.2 Hierarchy — Fully Free Tree

Below the organization, users build any tree structure they need. There are no mandatory intermediate levels. A collection can live directly under the organization, or three levels deep inside a custom grouping. The platform imposes only two rules:

1. The organization node is always the root.
2. A **collection** is the only node type that holds documents. Every other node type is a grouping node.

Example structures all equally valid:

```
Acme Corp (org)
└── Proposals (collection)           ← collection directly under org

Acme Corp (org)
├── Legal (division)
│   └── Contracts (collection)
└── Engineering (division)
    ├── Architecture (collection)
    └── Standards (collection)

Acme Corp (org)
└── Sales (division)
    └── APAC (team)
        └── RFP Responses (collection)
            └── 2025 (sub-collection)  ← nested as deep as needed
```

Node operations on any grouping node: **create child, rename, move (drag-and-drop), delete (with cascade options)**.
Collection operations: **create, rename, move, upload documents, index, search, delete (archive or hard delete)**.

### 4.3 Collection (Document Library)

A collection is a bounded document set with its own:
- Upload folder
- Vector index (Chroma, BM25)
- Pipeline configuration (chunking, retrieval, generator, prompts)

Each collection compiles to a `kb.project.yaml` manifest that drives the runtime. Collections inherit platform defaults but can override embedding, chunking, retrieval, and generation settings independently.

### 4.4 The Builder (Low-Code Design Surface)

The Builder is the primary configuration interface. It has two canvases:

**Platform Builder** — organization-wide settings, configured once:
- Search database (vector store provider)
- Organization structure (hierarchy tree editor)
- Default indexing model (embedding)
- Default reranking model
- API credentials (for cloud model providers)

**Library Pipeline** — per-collection settings, configured per library:
- Sources (document upload)
- Chunking (passage size, overlap, PDF handling)
- Search (retrieval mode, query expansion, confidence thresholds)
- Generator (LLM provider, model, temperature, prompt template)
- Connect (MCP export)

The Builder saves design files (`platform.design.yaml`, `library.design.yaml`). Clicking **Compile** translates those design files into runtime manifests (`workspace.yaml`, `kb.project.yaml`). Clicking **Apply** activates the compiled manifest and makes the collection live for indexing and search.

### 4.5 Prompt Template System

Prompts are not hardcoded. Every collection has a generator block with two prompts:
- **System prompt** — defines the AI persona, domain framing, and answer style
- **User template** — defines how retrieved context and the user's question are assembled

**Templates** are pre-built, named prompt configurations. Users can:
- Select a template from the library when configuring the Generator block
- Edit any template and save it under a new name
- Create new templates from scratch
- Map a template to a collection via the drag-and-drop builder

Built-in templates ship with SmartD. The **RFP Response** template is the first — it is no longer hardcoded in the runtime but lives as a named template selectable in the Builder.

| Template | Domain | Notes |
|----------|--------|-------|
| RFP Response | Procurement / proposals | First built-in template |
| General Q&A | Domain-agnostic | Default for new collections |

Templates are stored as markdown files (`answer_system.md`, `user_template.md`) under the project folder, editable in the Builder UI and via API.

### 4.6 Knowledge Query Interface

End users interact with collections through the **product UI** — the same interface used to build and operate libraries. The query experience is not the internal bench tool; bench is developer-only.

Query flow for an end user:
1. Select a collection (or a scope — team, division, org)
2. Type a question in natural language
3. Receive an answer grounded in the collection's documents, with cited sources
4. Review the source chunks if needed

Search can be scoped to a single collection or fanned out across all collections under a grouping node.

The **MCP integration** is a secondary interface — for users who prefer to query via Claude or another MCP-compatible assistant. The same retrieval and generation pipeline serves both.

---

## 5. Model System

### 5.1 Embedding Models (Indexing)

Embedding models convert document chunks and queries into vectors. The choice of embedding model determines the vector index — changing it requires re-indexing all documents in that collection.

**Local models (offline):**
HuggingFace models downloaded and stored in a managed local folder (`models/local/`). The platform loads them from this folder at startup. No internet connection is required at runtime. Models are added by downloading them once while online.

| Model | Dimensions | RAM | Use case |
|-------|-----------|-----|----------|
| `BAAI/bge-small-en-v1.5` | 384 | 8 GB | Standard — default for most collections |
| `BAAI/bge-base-en-v1.5` | 768 | 12 GB | High quality — when hardware allows |

**Cloud models (online):**
Accessed via API credentials stored in the Builder. Supported providers: TIR, Gemini. Credential required.

New models (HuggingFace or cloud) can be added to the catalog (`models/catalog.json`) without code changes.

### 5.2 Reranking Models

Rerankers re-score the candidate pool from hybrid search for higher precision.

**Local:** `BAAI/bge-reranker-base` (cross-encoder) — stored in local model folder.
**Cloud:** TIR, Gemini, Jina — accessed via API credentials.

### 5.3 Answer Generation LLMs

LLMs synthesize final answers from retrieved context. Configured per-collection in the Generator block.

**Supported providers:**

| Provider | Type | Notes |
|----------|------|-------|
| Anthropic | Cloud | Native Messages API |
| OpenAI | Cloud | GPT-4o, GPT-4o-mini, etc. |
| Groq | Cloud | Fast inference, OpenAI-compatible |
| Gemini | Cloud | OpenAI-compatible endpoint |
| Ollama | Local server | `localhost:11434` — runs local models (Llama, Mistral, etc.) |
| Any OpenAI-compatible | Cloud or local | Custom base URL via credentials |

The Generator block is optional. Collections can operate in retrieval-only mode (search results + source chunks, no LLM synthesis).

### 5.4 Model Compatibility

The platform enforces compatibility between embedding and reranking models. Incompatible pairings are blocked before apply. The Bench tool (developer-only) is used to validate new model combinations before they are added to the catalog.

---

## 6. Document Ingestion

### 6.1 Supported Formats (MVP)

| Category | Extensions |
|----------|-----------|
| Documents | `.pdf`, `.docx`, `.doc`, `.pptx`, `.ppt` |
| Spreadsheets | `.xlsx`, `.xls`, `.csv` |
| Text / Markup | `.txt`, `.md`, `.html`, `.htm`, `.xml` |

### 6.2 Ingestion Pipeline

Upload → Parse → Chunk → Embed → Index (Chroma + BM25)

**Tabular files** (CSV, Excel): Each row becomes a self-contained chunk with column headers preserved. One summary chunk per sheet is also created for broad-topic recall.

**Prose files** (everything else): MarkItDown converts to Markdown. Text is split by heading structure first, then by token count (512 tokens default, 64-token overlap). Chunks get a `[Source: filename | Section: heading]` prefix so the vector carries document and section context.

Incremental ingestion is supported — only new or changed files are re-processed on subsequent ingest runs.

### 6.3 MVP: Upload Only

In the MVP, documents enter collections via manual upload in the product UI. Future connectors (S3, Google Drive, Notion, CRON sync) are post-MVP.

---

## 7. Search and Retrieval

SmartD uses **hybrid retrieval** — dense vector search (Chroma) + sparse keyword search (BM25) merged with Reciprocal Rank Fusion, then reranked by a cross-encoder.

This combination handles:
- Semantic queries ("what is our policy on data retention")
- Exact-match lookups ("find ISO 27001 certification status")
- Acronyms, product names, compliance codes (BM25 catches what dense vectors miss)

**Query expansion** generates variants of the input query to improve recall before fusing. The default mode (`smart`) adds local synonym-style variants and focus phrases — no external API calls required.

**Scoped search** allows querying across all collections under a grouping node (team, division, or entire org), with results merged and ranked globally.

---

## 8. Retrieval-Augmented Generation (Answer Mode)

When a collection has the Generator block enabled:

1. User question → hybrid retrieval → ranked source chunks
2. Chunks formatted as structured XML context with source citations
3. Context + question sent to the configured LLM
4. Answer returned alongside source references

The system prompt and user template come from the collection's assigned prompt template. Both are fully editable.

---

## 9. Vector Storage

**MVP: ChromaDB only** — embedded, local storage under `projects/<id>/vector_db/`.

Each collection has its own isolated Chroma collection and BM25 index. Switching embedding models requires re-indexing. Storage lives on the machine running SmartD.

**Future: Qdrant** — the schema and design blocks already define Qdrant as a provider. It is blocked until the backend ships.

---

## 10. Bench Tool (Internal / Developer Only)

The Bench tool is a separate UI (`bench.html`) that developers and IT use to:
- Upload test documents to a sandbox index (never touches production collections)
- Test and compare model combinations (embedding + reranker pairs)
- Run benchmark queries and measure latency, rerank scores, and retrieval quality
- Validate a model combination before adding it to the catalog

End users **do not** have access to Bench. It is a development and fine-tuning instrument.

---

## 11. Deployment

**MVP:** Runs locally on a single machine. `python app.py` starts the product UI, API, and MCP server. Docker support for containerized local deployment.

**Roadmap:**
- On-premise: Customer runs SmartD on their own server or private cloud
- SaaS: Excelacom hosts SmartD and customers connect via browser

Both delivery models are in scope. Architecture decisions in the MVP should not close off the path to SaaS (no hardcoded local-only assumptions in the kernel).

---

## 12. MVP Scope

### In Scope

- [ ] Platform Builder canvas (vector store, org structure, embedding model, reranking model, credentials)
- [ ] Library Pipeline canvas (sources, chunking, search, generator, connect)
- [ ] Fully free organizational hierarchy — collections at any depth under organization
- [ ] Collection CRUD (create, rename, move, delete/archive)
- [ ] Document upload and ingestion (all supported formats)
- [ ] Hybrid search (Chroma + BM25 + RRF + rerank)
- [ ] Answer generation (LLM synthesis from retrieved context)
- [ ] Prompt template system (create, edit, assign templates per library)
- [ ] RFP Response template (first built-in template, not hardcoded)
- [ ] General Q&A template (domain-agnostic default)
- [ ] Local HuggingFace models from managed local folder
- [ ] Cloud model provider credentials (OpenAI-compatible + Anthropic)
- [ ] Ollama integration for local LLM inference
- [ ] Scoped search across hierarchy nodes
- [ ] MCP server for assistant integration
- [ ] Product UI query interface (search + answer for end users)
- [ ] ChromaDB vector storage
- [ ] Bench tool (developer/IT only, isolated from production)
- [ ] Docker deployment support

### Explicitly Out of Scope (MVP)

- Multi-tenancy
- RBAC / access control
- Qdrant backend
- Cloud / SaaS hosting
- Document connectors (S3, Drive, Notion, CRON sync)
- Observability and trace viewer
- Eval and A/B pipeline comparison (builder)
- Embeddable chat widget

---

## 13. Post-MVP Roadmap

> Former `LOW_CODE_BACKLOG.md` content lives here. Phases 1–2 (Generator + prompt templates in Builder) are implemented.

### Phase 3 — Observability
Structured trace spans (retrieval, expansion, rerank, generation). Trace viewer in the product UI. Persisted under `projects/{id}/traces/`.

### Phase 4 — Eval and A/B
Golden query sets for benchmarking pipelines. Side-by-side comparison of two library configurations.

### Phase 5 — Connectors
Source adapters: S3, Google Drive, Notion, local folder sync. CRON scheduler. Chunk strategy registry (semantic splitter, vision OCR for scanned PDFs).

### Phase 6 — Deploy Node
Per-library REST chat endpoint with API key auth. Embeddable chat widget snippet.

### Phase 7 — SaaS and Multi-Tenancy
Hosted SmartD. Organization-level tenancy. RBAC.

---

## 14. The `local_rag` Framework — Role and Growth

`local_rag` is SmartD's internal development kernel. It is **not** a user-facing product. It is the layer that reduces development friction and enables fast shipping of SmartD features.

### What it owns today
- Retrieval engine (`RetrievalEngine` — hybrid search, query expansion, reranking, confidence rescue)
- Ingest pipeline (`IngestPipeline` — parsing, chunking, embedding, indexing)
- Vector store abstraction (`vectorstore` module — Chroma + BM25)
- LLM client (multi-provider, OpenAI-compatible + Anthropic)
- Formatting / context assembly (XML-delimited context for LLM prompts)
- FastAPI and MCP adapters
- Compatibility / validation layer (model pairing checks, manifest validation)
- Runtime config and manifest system (resolver, sync, state context vars)
- Design compiler (block configs → runnable manifests)

### What should move into the kernel next

These capabilities would benefit the most from being framework-level (reusable, tested, version-controlled) rather than living in product routes:

| Capability | Status |
|------------|--------|
| **Prompt template registry** | Done — `template_registry.py`, `/api/prompt-templates` |
| **Free-tree workspace validator** | Done — `validate_workspace_flexible()` when `structure.schema` is set |
| **Model downloader / local folder** | Done — `models/local/`, `/api/models/download`, startup checks |
| **Generation pipeline** | Done — `GenerationPipeline`, `/api/generate`, retrieval-only mode |
| **Scoped search fan-out** | Done in kernel + API; wire fully in product Operate UI |
| **Health / readiness probe** | Done — `RAGApp.health()`, `/api/health`; optional LLM ping later |
| **Credential store abstraction** | Partial — encrypted store + `scope`; SaaS backing store still TBD |
| **Incremental ingest tracker** | Partial — exists; unify all ingest entry points |
| **Full providers layer** | Partial — embedding + cloud rerank; Chroma/BM25/parser providers deferred |

### What stays in product / routes (not the kernel)

- UI page logic and React components
- FastAPI route handlers (thin — just call kernel APIs)
- Bench tool UI and bench-specific routes
- Template markdown files (content, not logic)
- Deployment scripts and Docker config
