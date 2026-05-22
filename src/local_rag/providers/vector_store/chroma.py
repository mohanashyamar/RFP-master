"""Chroma + BM25 vector store provider facade."""

from __future__ import annotations

from local_rag.index.backend import ChromaBm25Backend


class ChromaVectorStoreProvider(ChromaBm25Backend):
    """Neutral alias for the default Chroma index backend."""
