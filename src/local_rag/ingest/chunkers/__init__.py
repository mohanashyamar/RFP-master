"""Resolve ingest chunker mode (recursive vs semantic)."""

from __future__ import annotations

from langchain_core.documents import Document

from local_rag.contracts.parser import Chunk
from local_rag.ingest.chunkers.recursive import RecursiveDocumentSplitter
from local_rag.ingest.chunkers.semantic import SemanticTextChunker
from local_rag.retrieval.adaptive_policy import resolve_chunker_strategy, resolve_mode
from local_rag.runtime_config.access import active_rag_config

_RECURSIVE_SPLITTER = RecursiveDocumentSplitter()


class SemanticDocumentSplitter:
    """Document splitter that respects sentence boundaries."""

    def __init__(self) -> None:
        self._chunker = SemanticTextChunker()

    def split_text(self, text: str) -> list[str]:
        return [chunk.text for chunk in self._chunker.split(text, {})]

    def split_documents(self, documents: list[Document]) -> list[Document]:
        output: list[Document] = []
        for doc in documents:
            chunks = self._chunker.split(doc.page_content, dict(doc.metadata))
            for chunk in chunks:
                output.append(Document(page_content=chunk.text, metadata=dict(chunk.metadata)))
        return output


_SEMANTIC_SPLITTER: SemanticDocumentSplitter | None = None


def _semantic_splitter() -> SemanticDocumentSplitter:
    global _SEMANTIC_SPLITTER
    if _SEMANTIC_SPLITTER is None:
        _SEMANTIC_SPLITTER = SemanticDocumentSplitter()
    return _SEMANTIC_SPLITTER


def resolve_prose_splitter_for_text(text: str) -> RecursiveDocumentSplitter | SemanticDocumentSplitter:
    cfg = active_rag_config().ingest
    mode = cfg.chunker_mode.strip().lower()
    if resolve_mode(mode, default="auto") == "auto":
        strategy = resolve_chunker_strategy(
            mode,
            text_length=len(text or ""),
            chunk_size_tokens=cfg.chunk_size_tokens,
        )
        if strategy == "semantic":
            return _semantic_splitter()
        return _RECURSIVE_SPLITTER
    if mode == "semantic":
        return _semantic_splitter()
    return _RECURSIVE_SPLITTER


def resolve_prose_splitter() -> RecursiveDocumentSplitter | SemanticDocumentSplitter:
    return resolve_prose_splitter_for_text("")


def resolve_text_chunker() -> SemanticTextChunker | None:
    mode = active_rag_config().ingest.chunker_mode.strip().lower()
    if mode == "semantic":
        return SemanticTextChunker()
    return None
