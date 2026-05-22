"""Stable protocol surface for third-party extensions."""

from local_rag.contracts.chunker import TextChunker
from local_rag.contracts.embedding import EmbeddingProvider
from local_rag.contracts.enricher import ChunkEnricher, EnrichContext
from local_rag.contracts.expander import QueryExpander
from local_rag.contracts.formatter import ContextFormatter
from local_rag.contracts.llm import LLMClient
from local_rag.contracts.parser import Chunk, DocumentParser
from local_rag.contracts.reranker import Reranker
from local_rag.contracts.sparse_index import SparseIndex
from local_rag.contracts.vector_store import VectorStore

__all__ = [
    "Chunk",
    "ChunkEnricher",
    "ContextFormatter",
    "DocumentParser",
    "EmbeddingProvider",
    "EnrichContext",
    "LLMClient",
    "QueryExpander",
    "Reranker",
    "SparseIndex",
    "TextChunker",
    "VectorStore",
]
