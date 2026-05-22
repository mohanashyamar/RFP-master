"""reranker.rerank() dispatches to cloud backend when RERANK_PROVIDER is set."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag import reranker as reranker_mod
from local_rag.index.types import SearchResult


def test_rerank_uses_cloud_backend_when_provider_not_local() -> None:
    hit = SearchResult(document="doc", source="s", doc_type="txt", page=1, vector_score=0.5)
    cloud = MagicMock()
    cloud.rerank.return_value = [hit]

    class _Cfg:
        RERANK_PROVIDER = "gemini"

    with patch.object(reranker_mod, "config", _Cfg()), patch.object(
        reranker_mod,
        "_cloud_rerank_backend",
        return_value=cloud,
    ):
        ranked = reranker_mod.rerank("query", [hit], top_n=1)
    cloud.rerank.assert_called_once()
    assert ranked == [hit]
