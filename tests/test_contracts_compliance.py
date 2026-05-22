"""Structural protocol compliance for built-in implementations."""

from __future__ import annotations

from local_rag.contracts import (
    ContextFormatter,
    EmbeddingProvider,
    QueryExpander,
    Reranker,
)
from local_rag.formatting.xml_delimited import XmlDelimitedFormatter
from local_rag.index.backend import ChromaBm25Backend, IndexBackend
from local_rag.index.embedding_functions import ChromaEmbeddingFunction
from local_rag.query_expansion import expand_query


def test_chroma_backend_is_index_backend() -> None:
    assert isinstance(ChromaBm25Backend(), IndexBackend)


def test_xml_formatter_is_context_formatter() -> None:
    fmt = XmlDelimitedFormatter()
    assert hasattr(fmt, "format")
    _ = fmt.format([])


def test_expand_query_has_expand_shape() -> None:
    result = expand_query("test query")
    assert result.original
    assert result.search_variants


class _StubEmbedding:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.0] * 4 for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [0.0] * 4

    def dimension(self) -> int:
        return 4

    def model_name(self) -> str:
        return "stub"


def test_stub_embedding_provider_shape() -> None:
    stub: EmbeddingProvider = _StubEmbedding()
    assert stub.dimension() == 4


class _StubReranker:
    def rerank(self, query: str, candidates: list, top_n: int, **kwargs) -> list:
        return candidates[:top_n]

    def is_ready(self) -> bool:
        return True

    def preload(self) -> bool:
        return True


def test_stub_reranker_shape() -> None:
    stub: Reranker = _StubReranker()
    assert stub.is_ready()


def test_sentence_transformers_embedding_provider_shape() -> None:
    from local_rag.providers.embedding.sentence_transformers import SentenceTransformersEmbedding
    from unittest.mock import MagicMock
    mock_model = MagicMock()
    mock_model.get_sentence_embedding_dimension.return_value = 384
    mock_model.encode.return_value = [[0.1, 0.2]]
    provider = SentenceTransformersEmbedding("BAAI/bge-small-en-v1.5", shared_model=mock_model)
    assert provider.dimension() == 384
    assert provider.model_name() == "BAAI/bge-small-en-v1.5"
