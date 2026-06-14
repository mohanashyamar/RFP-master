"""Tests for QdrantEngine catalog URL resolution."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.index.engines.qdrant_engine import QdrantEngine, _qdrant_url


def test_qdrant_url_prefers_catalog(monkeypatch) -> None:
    monkeypatch.delenv("QDRANT_URL", raising=False)
    with patch(
        "local_rag.db.vector_db_catalog_resolve.resolve_qdrant_url_from_catalog",
        return_value="http://catalog-qdrant:6333",
    ):
        assert _qdrant_url(org_id="org-a") == "http://catalog-qdrant:6333"


def test_qdrant_engine_passes_org_id_to_client(monkeypatch) -> None:
    monkeypatch.setenv("QDRANT_URL", "http://env-qdrant:6333")
    with patch("local_rag.index.engines.qdrant_engine.build_qdrant_client") as mock_build:
        mock_build.return_value.get_collections = lambda: None
        engine = QdrantEngine(org_id="org-b")
        engine.is_ready()
        mock_build.assert_called_once_with(url="http://env-qdrant:6333", org_id="org-b")
