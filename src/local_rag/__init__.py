"""
local_rag — Local hybrid RAG platform (dense + BM25 + rerank).

Public API for product teams. Implementation modules live under this package;
legacy ``core`` imports re-export from here for one release cycle.
"""

from local_rag.contracts import (
    ChunkEnricher,
    ContextFormatter,
    DocumentParser,
    EmbeddingProvider,
    LLMClient,
    QueryExpander,
    Reranker,
    SparseIndex,
    VectorStore,
)
from local_rag.core.app import RAGApp
from local_rag.core.config_builder import RAGConfigBuilder
from local_rag.core.context import RAGContext
from local_rag.core.rag_config import RAGConfig
from local_rag.engine import RetrievalEngine
from local_rag.ingest.pipeline import IngestPipeline
from local_rag.ingest.types import IngestResult
from local_rag.plugins.decorators import (
    register_backend,
    register_enricher,
    register_formatter,
    register_llm_provider,
    register_parser,
    register_reranker,
)
from local_rag.retrieval import RetrievalOutcome, execute_retrieval
from local_rag.workspace.scoped_search import (
    ScopedSearchHit,
    ScopedSearchOutcome,
    ScopedSearchSummary,
    execute_scoped_search,
)
from local_rag.settings import Settings, get_settings

__version__ = "0.2.0"

__all__ = [
    "ChunkEnricher",
    "ContextFormatter",
    "DocumentParser",
    "EmbeddingProvider",
    "IngestPipeline",
    "IngestResult",
    "LLMClient",
    "QueryExpander",
    "RAGApp",
    "RAGConfig",
    "RAGConfigBuilder",
    "RAGContext",
    "Reranker",
    "RetrievalEngine",
    "RetrievalOutcome",
    "ScopedSearchHit",
    "ScopedSearchOutcome",
    "ScopedSearchSummary",
    "Settings",
    "SparseIndex",
    "VectorStore",
    "execute_retrieval",
    "execute_scoped_search",
    "get_settings",
    "register_backend",
    "register_enricher",
    "register_formatter",
    "register_llm_provider",
    "register_parser",
    "register_reranker",
    "__version__",
]
