"""Protocol contracts support isinstance() via @runtime_checkable."""

from __future__ import annotations

import asyncio

import pytest

from local_rag.contracts.chunker import TextChunker
from local_rag.contracts.embedding import EmbeddingProvider
from local_rag.contracts.enricher import ChunkEnricher
from local_rag.contracts.expander import QueryExpander
from local_rag.contracts.formatter import ContextFormatter
from local_rag.contracts.llm import LLMClient
from local_rag.contracts.parser import Chunk, DocumentParser
from local_rag.contracts.reranker import Reranker
from local_rag.contracts.sparse_index import SparseIndex
from local_rag.contracts.vector_store import VectorStore
from local_rag.index.types import SearchResult
from local_rag.providers.llm.openai_compat import OpenAICompatLLM


def test_builtin_llm_satisfies_protocol() -> None:
    assert isinstance(OpenAICompatLLM(), LLMClient)


def test_minimal_embedding_stub_isinstance() -> None:
    class FakeEmbedding:
        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return [[0.0] for _ in texts]

        def embed_query(self, text: str) -> list[float]:
            return [0.0]

        def dimension(self) -> int:
            return 1

        def model_name(self) -> str:
            return "fake"

    assert isinstance(FakeEmbedding(), EmbeddingProvider)


def test_minimal_parser_stub_isinstance() -> None:
    from pathlib import Path

    class FakeParser:
        def parse(self, path: Path) -> list[Chunk]:
            return []

        def supported_extensions(self) -> frozenset[str]:
            return frozenset({".txt"})

    assert isinstance(FakeParser(), DocumentParser)


def test_minimal_expander_stub_isinstance() -> None:
    class FakeExpander:
        def expand(self, query: str, mode: str) -> list[str]:
            return [query]

    assert isinstance(FakeExpander(), QueryExpander)


def test_minimal_formatter_stub_isinstance() -> None:
    class FakeFormatter:
        def format(self, results: list, budget_chars: int | None = None) -> str:
            return ""

    assert isinstance(FakeFormatter(), ContextFormatter)


def test_minimal_enricher_stub_isinstance() -> None:
    from local_rag.contracts.enricher import EnrichContext

    class FakeEnricher:
        async def enrich(self, chunk: Chunk, context: EnrichContext) -> Chunk:
            await asyncio.sleep(0)
            return chunk

    assert isinstance(FakeEnricher(), ChunkEnricher)


def test_minimal_vector_store_stub_isinstance() -> None:
    class FakeStore:
        def add(self, ids, embeddings, documents, metadatas) -> None:
            return None

        def query(self, embedding, top_n, where=None) -> list[SearchResult]:
            return []

        def delete(self, source_paths: list[str]) -> int:
            return 0

        def clear(self) -> None:
            return None

        def count(self) -> int:
            return 0

        def is_ready(self) -> bool:
            return True

    assert isinstance(FakeStore(), VectorStore)


def test_minimal_sparse_index_stub_isinstance() -> None:
    from pathlib import Path

    class FakeSparse:
        def build(self, corpus: list[str], ids: list[str]) -> None:
            return None

        def query(self, text: str, top_n: int) -> list[tuple[str, float]]:
            return []

        def save(self, path: Path) -> None:
            return None

        def load(self, path: Path) -> bool:
            return True

        def count(self) -> int:
            return 0

    assert isinstance(FakeSparse(), SparseIndex)


def test_minimal_chunker_stub_isinstance() -> None:
    class FakeChunker:
        def split(self, text: str, metadata: dict) -> list[Chunk]:
            return [Chunk(text=text, metadata=metadata)]

    assert isinstance(FakeChunker(), TextChunker)


def test_incomplete_reranker_fails_isinstance() -> None:
    class Incomplete:
        def rerank(self, query, candidates, top_n, *, instruction="", rerank_query=None):
            return candidates

    assert not isinstance(Incomplete(), Reranker)
