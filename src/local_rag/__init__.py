"""
local_rag — Local hybrid RAG platform (dense + BM25 + rerank).

Public API for product teams. Implementation modules live under this package;
legacy ``core`` imports re-export from here for one release cycle.
"""

from local_rag.engine import RetrievalEngine
from local_rag.ingest.pipeline import IngestPipeline
from local_rag.retrieval import RetrievalOutcome, execute_retrieval
from local_rag.settings import Settings, get_settings

__version__ = "0.1.0"

__all__ = [
    "IngestPipeline",
    "RetrievalEngine",
    "RetrievalOutcome",
    "Settings",
    "execute_retrieval",
    "get_settings",
    "__version__",
]
