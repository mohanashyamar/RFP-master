# local_rag → Framework Conversion Roadmap

**Date:** 2026-05-20  
**Status:** Planning  
**Scope:** Turn `local_rag` from a callable library into an inversion-of-control framework
with extension points, dependency injection, immutable config, and a stable plugin surface.

---

## 1. What "Framework" Actually Means Here

A library is code you call. A framework is code that calls your code.

The concrete difference for `local_rag` is seven capabilities it currently lacks:

| # | Capability | Current state | Framework requirement |
|---|-----------|---------------|----------------------|
| 1 | **Inversion of control** | You call `reranker.rerank()`, `vectorstore.search_with_diagnostics()` | Framework calls your Reranker, your VectorStore via defined interfaces |
| 2 | **Dependency injection** | Singletons create their own deps (`VectorStoreManager` creates its own `chromadb.Client`, reranker creates its own `CrossEncoder`) | Components receive deps via constructor; nothing creates its own |
| 3 | **Immutable config** | `config.py` is 65 mutable module-level globals mutated by `sync_config_module()` at any time | Single frozen `RAGConfig` object built once at startup, passed into every component |
| 4 | **Extension points** | Adding a new parser → edit `parse_files.py`; new enricher → edit `doc_enricher.py` | `@register_parser("pdf")` decorator; third-party package can register without editing core |
| 5 | **Stable contracts** | Only `IndexBackend` Protocol exists; Embedding, Reranker, LLM, Parser are all concrete | Every swappable component has a Protocol in `contracts/`; third parties implement against it |
| 6 | **Lifecycle management** | Startup spread across module imports (`config.py:123`, `config.py:127` fire at import time) | `RAGApp.startup()` / `RAGApp.shutdown()` / `RAGApp.health()` — explicit, testable |
| 7 | **Stable public API** | Callers reach into `local_rag.vectorstore`, `local_rag.reranker`, `local_rag.config` directly | Everything public is in `local_rag.contracts.*` and `local_rag.__init__`; internals are private |

---

## 2. Current State: What Specifically Blocks Each Dimension

### 2.1 Singletons that prevent DI (every one must become injectable)

| File | Variable | Problem |
|------|----------|---------|
| `vectorstore.py:304` | `db = VectorStoreManager()` | Module-level instance; load() creates its own `chromadb.PersistentClient` and `SentenceTransformer` |
| `vectorstore.py:59` | `_store_lock = threading.RLock()` | Global lock; two isolated instances would share the same lock |
| `vectorstore.py:305` | `_manager_cache: dict[str, VectorStoreManager]` | Snapshot-keyed cache; breaks multi-tenant isolation |
| `reranker.py:18-20` | `_ce_model`, `_ce_failed`, `_local_rerank_semaphore` | Loaded on first call; no injection path |
| `index/registry.py:33-34` | `_active_backend`, `_active_name` | Module-level selected backend; not injectable |
| `runtime_config/state.py:9` | `_active_manifest` | Module global; only one active manifest at a time |
| `project/loader.py:36-38` | `_apply_lock`, `_manifest_cache`, `_manifest_cache_lock` | Module-level cache; test isolation requires clearing between tests |
| `runtime_config/resolver.py:51` | `_runtime_cache` | Cached merged config; stale after config change |

### 2.2 Hard-coded provider creation (prevent swapping without editing core)

| File:Line | What it hard-codes |
|-----------|-------------------|
| `vectorstore.py:146-162` | `SentenceTransformer(config.EMBEDDING_MODEL, ...)` — no EmbeddingProvider abstraction |
| `vectorstore.py:164` | `chromadb.PersistentClient(path=...)` — no VectorStore abstraction |
| `reranker.py:30-35` | `CrossEncoder(config.RERANKER_MODEL, ...)` — no Reranker abstraction |
| `ingest/build_db.py:94` | `SentenceTransformersTokenTextSplitter(...)` — no Chunker abstraction |
| `llm.py:34-39` | `_PROVIDER_BASE_URLS` dict hard-codes provider routing — no LLMClient abstraction |
| `cloud/gate.py:18` | `LOCAL_LLM_PROVIDERS = {"", "ollama"}` — provider list lives in the wrong place |

### 2.3 Startup side-effects at import time (prevent predictable lifecycle)

| File:Line | What fires at import |
|-----------|---------------------|
| `config.py:123` | `reload_runtime_config()` — reads env, merges layers, syncs all 65 module globals |
| `config.py:127` | `apply_active_project_to_runtime()` — reads `projects/.active_project`, merges manifest |

These mean that `import local_rag` has side-effects that depend on environment state. Unit tests that do `import local_rag.vectorstore` silently trigger config merge. A framework must not do this.

### 2.4 Config as a mutable module (prevents frozen, testable config)

`config.py` holds 65 module attributes. `sync_config_module()` writes to them at any point. Every component reads `from local_rag import config` and accesses `config.EMBEDDING_MODEL` directly. Consequences:
- No validation at assignment time (values get set and tested only when used)
- No way to build two different configs in the same process
- Every test that changes config must undo changes manually

### 2.5 No extension points (prevents plugin packaging)

To add a new document format today: edit `ingest/parse_files.py:SUPPORTED_EXTENSIONS` dict.  
To add a new enricher: edit `ingest/doc_enricher.py`.  
To add a new context formatter: edit `formatting/profiles.py`.  
There is no `entry_points`, no `@register`, no discovery mechanism.  
A third-party package cannot extend `local_rag` without forking it.

---

## 3. Target Architecture

```
┌─────────────────────────────────────────────────────────┐
│                     RAGApp (lifecycle)                  │
│  startup() ──► wires all components                     │
│  shutdown() ──► releases all resources                  │
│  health()  ──► per-component health                     │
└──────────────┬──────────────────────────────────────────┘
               │ holds
               ▼
┌─────────────────────────────────────────────────────────┐
│                   RAGContext (DI root)                   │
│  config:        RAGConfig  (frozen dataclass)           │
│  embedding:     EmbeddingProvider  ◄── Protocol         │
│  vector_store:  VectorStore        ◄── Protocol         │
│  sparse_index:  SparseIndex        ◄── Protocol         │
│  reranker:      Reranker           ◄── Protocol         │
│  llm:           LLMClient          ◄── Protocol         │
│  query_expander: QueryExpander     ◄── Protocol         │
│  formatter:     ContextFormatter   ◄── Protocol         │
│  parsers:       dict[str, DocumentParser]  ◄── registry │
│  enrichers:     list[ChunkEnricher]        ◄── registry │
└──────────────┬──────────────────────────────────────────┘
               │ injected into
     ┌─────────┼──────────┬──────────────┐
     ▼         ▼          ▼              ▼
RetrievalEngine  IngestPipeline  GenerationPipeline  ...
(receives RAGContext; (receives RAGContext;    (receives RAGContext;
 calls ctx.reranker,   calls ctx.parsers,      calls ctx.llm,
 ctx.vector_store)     ctx.embedding)          ctx.formatter)

┌─────────────────────────────────────────────────────────┐
│              contracts/ (stable public protocols)       │
│  EmbeddingProvider, VectorStore, SparseIndex,           │
│  Reranker, LLMClient, DocumentParser, ChunkEnricher,    │
│  QueryExpander, ContextFormatter                        │
└─────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│              providers/ (built-in implementations)      │
│  embedding/sentence_transformers.py  ◄── implements EmbeddingProvider  │
│  vector_store/chroma.py              ◄── implements VectorStore         │
│  sparse_index/bm25.py                ◄── implements SparseIndex         │
│  reranker/cross_encoder.py           ◄── implements Reranker            │
│  llm/openai_compat.py                ◄── implements LLMClient           │
│  llm/anthropic.py                    ◄── implements LLMClient           │
│  parsers/pdf.py  parsers/docx.py     ◄── implement DocumentParser       │
└─────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│              plugins/ (entry_points discovery)          │
│  @register_parser("application/pdf")                    │
│  @register_enricher                                     │
│  @register_backend("qdrant")                            │
└─────────────────────────────────────────────────────────┘
```

---

## 4. Phase Plan

Migration strategy: **strangler fig**. Each phase wraps the existing concrete code behind the new abstraction. Nothing is deleted mid-phase; old singletons remain but get bypassed by new injection paths. Delete old code only once the new path has test coverage.

---

### Phase 1 — Define Contracts (0 behaviour change, 0 breakage)

**Goal:** Create the Protocol layer. Every swappable component gets a Protocol in `local_rag/contracts/`. No existing code changes. This phase is purely additive.

**New files to create:**

```
src/local_rag/contracts/__init__.py
src/local_rag/contracts/embedding.py
src/local_rag/contracts/vector_store.py
src/local_rag/contracts/sparse_index.py
src/local_rag/contracts/reranker.py
src/local_rag/contracts/llm.py
src/local_rag/contracts/parser.py
src/local_rag/contracts/enricher.py
src/local_rag/contracts/expander.py
src/local_rag/contracts/formatter.py
src/local_rag/contracts/chunker.py
```

**Contract specifications:**

`contracts/embedding.py`
```python
class EmbeddingProvider(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...
    def dimension(self) -> int: ...
    def model_name(self) -> str: ...
```

`contracts/vector_store.py`
```python
class VectorStore(Protocol):
    def add(self, ids: list[str], embeddings: list[list[float]], documents: list[str], metadatas: list[dict]) -> None: ...
    def query(self, embedding: list[float], top_n: int, where: dict | None) -> list[SearchResult]: ...
    def delete(self, source_paths: list[str]) -> int: ...
    def clear(self) -> None: ...
    def count(self) -> int: ...
    def is_ready(self) -> bool: ...
```

`contracts/sparse_index.py`
```python
class SparseIndex(Protocol):
    def build(self, corpus: list[str], ids: list[str]) -> None: ...
    def query(self, text: str, top_n: int) -> list[tuple[str, float]]: ...
    def save(self, path: Path) -> None: ...
    def load(self, path: Path) -> bool: ...
    def count(self) -> int: ...
```

`contracts/reranker.py`
```python
class Reranker(Protocol):
    def rerank(self, query: str, candidates: list[SearchResult], top_n: int) -> list[SearchResult]: ...
    def is_ready(self) -> bool: ...
```

`contracts/llm.py`
```python
class LLMClient(Protocol):
    def complete(self, *, system: str, user: str, max_tokens: int) -> str: ...
    async def complete_async(self, *, system: str, user: str, max_tokens: int) -> str: ...
    def provider_name(self) -> str: ...
```

`contracts/parser.py`
```python
class DocumentParser(Protocol):
    def parse(self, path: Path) -> list[Chunk]: ...
    def supported_extensions(self) -> frozenset[str]: ...
```

`contracts/enricher.py`
```python
class ChunkEnricher(Protocol):
    async def enrich(self, chunk: Chunk, context: EnrichContext) -> Chunk: ...
```

`contracts/expander.py`
```python
class QueryExpander(Protocol):
    def expand(self, query: str, mode: str) -> list[str]: ...
```

`contracts/formatter.py`
```python
class ContextFormatter(Protocol):
    def format(self, results: list[SearchResult], budget_chars: int | None) -> str: ...
```

`contracts/chunker.py`
```python
class TextChunker(Protocol):
    def split(self, text: str, metadata: dict) -> list[Chunk]: ...
```

**Done criteria:**
- All protocol files exist and are importable
- `contracts/__init__.py` re-exports all protocols
- `py.typed` marker present in `src/local_rag/`
- No existing test breaks

---

### Phase 2 — Immutable RAGConfig

**Goal:** Replace the 65 mutable `config.py` globals with a single frozen `RAGConfig` dataclass. Keep `config.py` working as a backward-compat shim for one release. Remove the import-time side-effects.

**New files:**
```
src/local_rag/core/__init__.py
src/local_rag/core/rag_config.py     # RAGConfig frozen dataclass
src/local_rag/core/config_builder.py # RAGConfigBuilder (builds from env/profile/manifest)
```

**`core/rag_config.py` structure:**
```python
@dataclasses.dataclass(frozen=True)
class RetrievalConfig:
    top_k_dense: int = 20
    top_k_sparse: int = 20
    top_n_rerank: int = 5
    rrf_weight_dense: float = 0.7
    rrf_weight_sparse: float = 0.3
    confidence_threshold: float = 0.25
    # ... all retrieval tuning keys

@dataclasses.dataclass(frozen=True)
class IngestConfig:
    chunk_size_tokens: int = 512
    chunk_overlap_tokens: int = 64
    parent_child_rollup: bool = True
    # ... all ingest tuning keys

@dataclasses.dataclass(frozen=True)
class ModelConfig:
    embedding_model: str
    reranker_model: str
    llm_provider: str
    llm_model: str
    llm_api_key: str = ""
    llm_base_url: str = ""

@dataclasses.dataclass(frozen=True)
class StorageConfig:
    vector_db_path: Path
    knowledge_base_path: Path
    collection_name: str

@dataclasses.dataclass(frozen=True)
class RAGConfig:
    retrieval: RetrievalConfig
    ingest: IngestConfig
    models: ModelConfig
    storage: StorageConfig
    # validation runs in __post_init__ — raises ValueError immediately on bad values
```

**`core/config_builder.py`:**
- `RAGConfigBuilder.from_env() -> RAGConfig` — same merge order as current `build_effective_values()`
- `RAGConfigBuilder.from_dict(values: dict) -> RAGConfig`
- `RAGConfigBuilder.from_manifest(manifest: dict) -> RAGConfig`
- All validation (clamp, type check) runs at build time, not scattered across modules

**Changes to `config.py` (backward compat shim):**
```python
# config.py becomes read-only proxy — DO NOT MUTATE DIRECTLY
# All attributes delegate to the active RAGConfig instance
_active: RAGConfig | None = None

def __getattr__(name):
    # maps old attribute names (EMBEDDING_MODEL) to new typed fields
    ...
```

- Remove `reload_runtime_config()` call at line 123
- Remove `apply_active_project_to_runtime()` call at line 127
- Both become explicit calls in `RAGApp.startup()` only

**Changes to `runtime_config/sync.py`:**
- `sync_config_module()` is removed. Callers that needed it now call `RAGConfigBuilder` directly.

**Done criteria:**
- `RAGConfig` passes all 48 existing test scenarios (values match current computed results)
- `config.py` attribute reads still work unchanged (shim passes tests)
- `import local_rag.config` no longer fires `reload_runtime_config()` or `apply_active_project_to_runtime()`
- New test: `test_rag_config_immutable.py` — mutating a field raises `FrozenInstanceError`
- New test: `test_config_builder_merge_order.py` — env > manifest > profile > defaults

---

### Phase 3 — RAGContext and Dependency Injection

**Goal:** Create `RAGContext` as the single wiring root. Every pipeline (retrieval, ingest, generation) receives a `RAGContext` instead of importing singletons. Built-in providers implement the contracts from Phase 1.

**New files:**
```
src/local_rag/core/context.py           # RAGContext dataclass
src/local_rag/core/context_builder.py   # RAGContextBuilder.from_config(config) -> RAGContext

src/local_rag/providers/__init__.py
src/local_rag/providers/embedding/
    sentence_transformers.py  # SentenceTransformerEmbedding(EmbeddingProvider)
    tir.py                    # TIREmbedding(EmbeddingProvider) — wraps cloud/embeddings/tir.py
    gemini.py                 # GeminiEmbedding(EmbeddingProvider) — wraps cloud/embeddings/gemini.py
src/local_rag/providers/vector_store/
    chroma.py                 # ChromaVectorStore(VectorStore) — wraps current vectorstore.py internals
src/local_rag/providers/sparse_index/
    bm25.py                   # BM25SparseIndex(SparseIndex) — wraps index/bm25_store.py
src/local_rag/providers/reranker/
    cross_encoder.py          # CrossEncoderReranker(Reranker) — wraps reranker.py
    tir.py                    # TIRReranker(Reranker) — wraps cloud/rerankers/tir.py
    jina.py                   # JinaReranker(Reranker) — wraps cloud/rerankers/jina.py
    gemini.py                 # GeminiReranker(Reranker) — wraps cloud/rerankers/gemini.py
src/local_rag/providers/llm/
    openai_compat.py          # OpenAICompatLLM(LLMClient) — wraps llm._call_openai_compat()
    anthropic.py              # AnthropicLLM(LLMClient) — wraps llm._call_anthropic()
```

**`core/context.py`:**
```python
@dataclasses.dataclass
class RAGContext:
    config: RAGConfig
    embedding: EmbeddingProvider
    vector_store: VectorStore
    sparse_index: SparseIndex
    reranker: Reranker
    llm: LLMClient
    query_expander: QueryExpander
    formatter: ContextFormatter
    parsers: dict[str, DocumentParser]    # keyed by extension, e.g. ".pdf"
    enrichers: list[ChunkEnricher]
```

**`core/context_builder.py`:**
```python
class RAGContextBuilder:
    @classmethod
    def from_config(cls, config: RAGConfig) -> RAGContext:
        # 1. Instantiates the right EmbeddingProvider based on config.models.embedding_model
        # 2. Instantiates ChromaVectorStore(db_path, collection_name, embedding)
        # 3. Instantiates BM25SparseIndex(db_path)
        # 4. Instantiates CrossEncoderReranker(config.models.reranker_model)
        # 5. Instantiates LLM client based on config.models.llm_provider
        # 6. Loads default parsers from providers/parsers/
        # 7. Returns RAGContext
```

**Changes to `engine.py`:**
- `RetrievalEngine` receives `RAGContext` via constructor instead of calling module singletons
- `bootstrap()` calls `ctx.vector_store.load()` and `ctx.reranker.load()` on the injected objects, not globals
- `search()` delegates to `ctx.vector_store` and `ctx.reranker`
- Old `from_env()` factory becomes: `from_env() → from_context(RAGContextBuilder.from_config(RAGConfigBuilder.from_env()))`

**Changes to `ingest/pipeline.py`:**
- `IngestPipeline` receives `RAGContext`
- `run()` uses `ctx.embedding` for embedding, `ctx.parsers` for parsing, `ctx.vector_store` for persistence

**Changes to `retrieval.py`:**
- `execute_retrieval()` receives `RAGContext` parameter (backward compat: default uses global context)

**Changes to `vectorstore.py` (old module retained as wrapper):**
- Module-level `db = VectorStoreManager()` is kept for backward compat during transition
- New code paths use `ChromaVectorStore` from `providers/vector_store/chroma.py`
- `VectorStoreManager` is refactored to delegate to `ChromaVectorStore` internally

**Done criteria:**
- `RetrievalEngine(ctx=rag_ctx).bootstrap()` works without reading any module singletons
- `IngestPipeline(ctx=rag_ctx).run(files)` works without reading any module singletons
- New test: `test_retrieval_engine_injection.py` — creates RAGContext with mock VectorStore + mock Reranker, verifies search() calls them
- New test: `test_ingest_pipeline_injection.py` — creates RAGContext with mock VectorStore + mock EmbeddingProvider
- All existing 48 tests still pass (backward compat via shim)

---

### Phase 4 — RAGApp Lifecycle Manager

**Goal:** Create `RAGApp` as the single startup/shutdown controller. Remove all import-time side-effects permanently. Give the framework a clear boot sequence.

**New file:**
```
src/local_rag/core/app.py
```

**`core/app.py`:**
```python
class RAGApp:
    def __init__(self, config: RAGConfig | None = None):
        self._config = config or RAGConfigBuilder.from_env()
        self._context: RAGContext | None = None
        self._started = False
        self._hooks: dict[str, list[Callable]] = {
            "before_startup": [],
            "after_startup": [],
            "before_shutdown": [],
            "after_shutdown": [],
            "before_ingest": [],
            "after_ingest": [],
            "before_search": [],
            "after_search": [],
        }

    def on(self, event: str) -> Callable:
        """Decorator: register a hook for a lifecycle event."""
        def decorator(fn):
            self._hooks[event].append(fn)
            return fn
        return decorator

    def startup(self) -> bool:
        """
        Boot sequence:
        1. Fire before_startup hooks
        2. Build RAGContext (load models, open DB)
        3. Fire after_startup hooks
        """
        ...

    def shutdown(self) -> None: ...

    def health(self) -> dict[str, bool]:
        """Per-component health: {"embedding": True, "vector_store": True, ...}"""
        ...

    @property
    def context(self) -> RAGContext:
        if not self._started:
            raise RuntimeError("Call startup() first.")
        return self._context

    # Convenience: short-circuit to engine/pipeline
    def retrieval_engine(self) -> RetrievalEngine: ...
    def ingest_pipeline(self) -> IngestPipeline: ...
```

**Hook examples (user code, not framework):**
```python
app = RAGApp()

@app.on("after_ingest")
def rebuild_summary_index(result: IngestResult):
    # user's custom post-ingest logic
    ...

@app.on("before_search")
def add_query_audit(query: str):
    audit_log.write(query)
    ...

app.startup()
```

**FastAPI adapter update (`adapters/fastapi/factory.py`):**
```python
# Before (current):
@asynccontextmanager
async def lifespan(a):
    engine = RetrievalEngine.from_env()
    engine.bootstrap()
    yield

# After:
@asynccontextmanager
async def lifespan(a):
    app = RAGApp()
    app.startup()
    yield
    app.shutdown()
```

**Remove import-time side-effects permanently:**
- `config.py:123` — delete `reload_runtime_config()` call
- `config.py:127` — delete `apply_active_project_to_runtime()` call
- These now happen exclusively inside `RAGApp.startup()`

**Done criteria:**
- `import local_rag` produces zero side-effects (no file reads, no env reads, no model loads)
- `RAGApp.startup()` is the single entry point for all initialization
- Hooks fire correctly in order
- New test: `test_rag_app_lifecycle.py` — startup/shutdown/health, hook ordering
- New test: `test_import_no_side_effects.py` — imports local_rag, asserts no file I/O occurred

---

### Phase 5 — Plugin System and Extension Points

**Goal:** Third-party packages can extend `local_rag` without editing core files. Every extension point has a decorator-based registration API and an `entry_points` discovery path.

**New files:**
```
src/local_rag/plugins/__init__.py
src/local_rag/plugins/registry.py      # global plugin registry
src/local_rag/plugins/discovery.py     # entry_points loader
src/local_rag/plugins/decorators.py    # @register_parser, @register_enricher, etc.
```

**Registration API (`plugins/decorators.py`):**
```python
def register_parser(*extensions: str):
    """
    @register_parser(".pdf", ".PDF")
    class MyPDFParser:
        def parse(self, path: Path) -> list[Chunk]: ...
    """

def register_enricher(name: str | None = None):
    """
    @register_enricher
    class KeywordEnricher:
        async def enrich(self, chunk: Chunk, context: EnrichContext) -> Chunk: ...
    """

def register_backend(name: str):
    """
    @register_backend("qdrant")
    class QdrantVectorStore:
        # implements VectorStore Protocol
        ...
    """

def register_reranker(name: str):
    """
    @register_reranker("cohere")
    class CohereReranker:
        # implements Reranker Protocol
        ...
    """

def register_llm_provider(name: str):
    """
    @register_llm_provider("mistral")
    class MistralLLM:
        # implements LLMClient Protocol
        ...
    """

def register_formatter(name: str):
    """
    @register_formatter("markdown")
    class MarkdownFormatter:
        # implements ContextFormatter Protocol
        ...
    """
```

**`pyproject.toml` entry_points section:**
```toml
[project.entry-points."local_rag.parsers"]
pdf   = "local_rag.providers.parsers.pdf:PDFParser"
docx  = "local_rag.providers.parsers.docx:DocxParser"
xlsx  = "local_rag.providers.parsers.excel:ExcelParser"
txt   = "local_rag.providers.parsers.text:TextParser"
md    = "local_rag.providers.parsers.markdown:MarkdownParser"

[project.entry-points."local_rag.backends"]
chroma = "local_rag.providers.vector_store.chroma:ChromaVectorStore"

[project.entry-points."local_rag.rerankers"]
cross_encoder = "local_rag.providers.reranker.cross_encoder:CrossEncoderReranker"
```

A third-party package (e.g. `local-rag-qdrant`) would add:
```toml
[project.entry-points."local_rag.backends"]
qdrant = "local_rag_qdrant:QdrantVectorStore"
```

And `local_rag` discovers it automatically via `importlib.metadata.entry_points()`.

**Changes to `RAGContextBuilder.from_config()`:**
- Calls `discovery.load_plugins()` before building context
- Uses the plugin registry to resolve `config.models.embedding_model` → EmbeddingProvider class
- Uses the plugin registry to resolve vector store, reranker, etc.

**Migration of existing hard-coded parsers (`ingest/parse_files.py`):**
- `parse_files.py` is broken into individual parser classes under `providers/parsers/`
- Each implements `DocumentParser` Protocol
- Registered via `entry_points` in `pyproject.toml`
- `SUPPORTED_EXTENSIONS` dict is removed; parser registry becomes the source of truth

**Done criteria:**
- A new `.rtf` parser can be added by creating one class + one `pyproject.toml` line, no core edits
- `RAGContextBuilder` resolves plugins via entry_points discovery
- New test: `test_plugin_registry.py` — register mock parser, verify it receives parse calls
- New test: `test_entry_points_discovery.py` — patches importlib.metadata, verifies discovery

---

### Phase 6 — Stable Public API and Version Contract

**Goal:** Lock down the public API surface. Everything in `contracts/` and `__init__.py` is the stable interface. Everything else is private. Add deprecation warnings to old import paths.

**Changes to `__init__.py`:**
```python
from local_rag.core.app import RAGApp
from local_rag.core.rag_config import RAGConfig
from local_rag.core.config_builder import RAGConfigBuilder
from local_rag.core.context import RAGContext
from local_rag.engine import RetrievalEngine
from local_rag.ingest.pipeline import IngestPipeline
from local_rag.retrieval import RetrievalOutcome
from local_rag.ingest.types import IngestResult
from local_rag.contracts import (
    EmbeddingProvider, VectorStore, SparseIndex,
    Reranker, LLMClient, DocumentParser,
    ChunkEnricher, QueryExpander, ContextFormatter,
)
from local_rag.plugins.decorators import (
    register_parser, register_enricher, register_backend,
    register_reranker, register_llm_provider,
)

__version__ = "0.2.0"
__all__ = [
    "RAGApp", "RAGConfig", "RAGConfigBuilder", "RAGContext",
    "RetrievalEngine", "IngestPipeline", "RetrievalOutcome", "IngestResult",
    "EmbeddingProvider", "VectorStore", "SparseIndex", "Reranker",
    "LLMClient", "DocumentParser", "ChunkEnricher", "QueryExpander", "ContextFormatter",
    "register_parser", "register_enricher", "register_backend",
    "register_reranker", "register_llm_provider",
]
```

**Deprecation of old import paths:**
```python
# In vectorstore.py (top of file):
import warnings
def __getattr__(name):
    warnings.warn(
        f"Importing '{name}' from 'local_rag.vectorstore' is deprecated. "
        "Use 'local_rag.contracts.VectorStore' or RAGContext.vector_store instead.",
        DeprecationWarning, stacklevel=2,
    )
    ...
```

Same pattern for direct imports of `local_rag.reranker`, `local_rag.config`, `local_rag.retrieval`.

**Documentation:**
- `contracts/` directory gets full docstrings on every Protocol method — this is the API reference for third-party developers
- `docs/EXTENDING.md` (already exists but stub) — rewrite with plugin tutorial, example parser, example backend

**Done criteria:**
- `from local_rag import RAGApp, RAGConfig, EmbeddingProvider` covers all extension and usage needs
- Direct imports of `local_rag.vectorstore.db` and `local_rag.reranker._ce_model` emit DeprecationWarning
- All docs updated
- `CHANGELOG.md` entry for 0.2.0 with migration guide

---

## 5. Migration Strategy (No Big Bang)

Each phase is independently deployable. The strangler fig approach:

```
Phase 1  (contracts)          ──► additive only, 0 breakage
Phase 2  (config)             ──► shim keeps old config.py working
Phase 3  (DI)                 ──► new path available; old singleton path kept
Phase 4  (lifecycle)          ──► RAGApp optional; old from_env() still works
Phase 5  (plugins)            ──► additive; existing parsers re-registered via entry_points
Phase 6  (API stabilization)  ──► deprecation warnings only; no hard removes yet
```

**Breaking change boundary:** Old direct imports (`local_rag.vectorstore.db`, `local_rag.reranker._ce_model`, `local_rag.config.EMBEDDING_MODEL` mutated directly) produce DeprecationWarning from Phase 6 and become errors in version 0.3.0.

---

## 6. Test Strategy Per Phase

| Phase | New tests required |
|-------|--------------------|
| 1 | Protocol compliance: `isinstance(SentenceTransformerEmbedding(), EmbeddingProvider)` — all 9 contracts |
| 2 | `test_rag_config_immutable.py`, `test_config_builder_merge_order.py`, `test_config_validation.py` |
| 3 | `test_retrieval_engine_injection.py` (mock VectorStore + Reranker), `test_ingest_pipeline_injection.py` (mock embedding + store) |
| 4 | `test_rag_app_lifecycle.py`, `test_import_no_side_effects.py`, `test_hook_ordering.py` |
| 5 | `test_plugin_registry.py`, `test_entry_points_discovery.py`, `test_custom_parser_registered.py` |
| 6 | `test_deprecation_warnings.py`, `test_public_api_surface.py` (import *; check __all__) |

All existing 48 tests must continue passing throughout every phase.

---

## 7. What NOT to Do

- **Do not rewrite all at once.** The module-level singleton approach works today. Replace one component at a time.
- **Do not use a DI container library** (e.g. `dependency-injector`, `injector`). The component graph is simple enough for manual factories. External DI containers add magic that makes debugging harder.
- **Do not make RAGConfig load lazily.** It must be built eagerly at startup so bad config is caught immediately, not at first search.
- **Do not version `providers/` as stable API.** Only `contracts/` is stable. Provider implementations are internal and can change between minor versions.
- **Do not add async to vectorstore until after Phase 3.** Async ChromaDB would be a separate phase entirely (Chroma's sync client is fine for the scale we're targeting in MVP).

---

## 8. Effort Estimate

| Phase | Scope | Estimated effort |
|-------|-------|-----------------|
| 1 – Contracts | 11 new files, pure Protocol definitions | 1–2 days |
| 2 – Config | 3 new files, shim update to config.py, sync.py removal | 3–4 days |
| 3 – DI | ~15 new provider files, engine/pipeline refactor | 5–7 days |
| 4 – Lifecycle | 1 new file (RAGApp), remove import side-effects | 2–3 days |
| 5 – Plugins | 4 new files, pyproject.toml entry_points, parser split | 3–4 days |
| 6 – API surface | __init__.py update, deprecation wrappers, docs update | 2 days |
| **Total** | | **~17–22 developer days** |

Phases 1 and 2 are prerequisites for everything else. Phases 3–6 can be parallelized across two people after Phase 2 is stable.

---

## 9. Execution status (implementation plan)

| Item | Value |
|------|--------|
| Test baseline | **148** pytest tests (not 48) |
| Calendar estimate | **8–10 weeks** (full kernel + API decoupling) |
| Runtime modes | Product project, bench (`bench/context.py`), workspace scoped (`workspace/scoped_search.py`) |
| Guard tests | `tests/test_import_no_side_effects.py`, `tests/test_coupling_inventory.py` |
| Detailed plan | See Cursor plan *Framework Conversion Plan* (do not duplicate here) |
| Wiring fixes (2026-05) | `apply_config_to_module`, `activate_context_config`, `VectorStoreManager` public index ops, ingest `ctx` → `build_database` |
| Backlog | Full `providers/*` (embedding, chroma store, parsers split), `RAGContext` expander/formatter/parsers fields |
