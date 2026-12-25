"""Tests for backend-aware vector store runtime status."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from local_rag.index.runtime_status import (
    active_backend_name,
    requires_chroma_connectivity,
)


def test_requires_chroma_connectivity_false_for_pgvector(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma")
    with patch(
        "local_rag.index.runtime_status.resolve_active_index_config",
        return_value={"backend": "pgvector"},
        autospec=True,
    ):
        assert active_backend_name() == "pgvector"
        assert requires_chroma_connectivity() is False


def test_requires_chroma_connectivity_true_for_chroma_with_host(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma")
    with patch(
        "local_rag.index.runtime_status.resolve_active_index_config",
        return_value={"backend": "chroma"},
        autospec=True,
    ):
        assert requires_chroma_connectivity() is True


def test_pgvector_status_without_org_id_returns_zero_chunks() -> None:
    from local_rag.index.backends_extra import PgVectorBm25Backend

    store = MagicMock()
    store.is_ready.return_value = True
    store._collection = "demo_kb"
    with patch(
        "local_rag.index.dense.pgvector_store.PgVectorDenseStore.from_runtime_config",
        return_value=store,
        autospec=True,
    ), patch("local_rag.org.context.get_active_org_id", return_value=None, autospec=True):
        status = PgVectorBm25Backend().status()

    assert status.ready is True
    assert status.chunk_count == 0
    store.count.assert_not_called()


def test_health_ready_skips_chroma_when_pgvector_backend(monkeypatch) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.routes import health as health_routes
    from local_rag.index.types import KBStatus

    app = FastAPI()
    app.include_router(health_routes.router)
    app.state.rag_app = MagicMock()
    app.state.rag_app.health.return_value = {"started": True}

    kb_status = KBStatus(
        ready=True,
        chunk_count=10,
        source_files=[],
        embedding_model="test-model",
        db_path="postgres",
        collection_name="demo",
    )

    monkeypatch.setenv("CHROMA_HOST", "chroma")
    with patch(
        "local_rag.index.runtime_status.active_vector_store_status",
        return_value=kb_status,
        autospec=True,
    ), patch(
        "local_rag.index.runtime_status.requires_chroma_connectivity",
        return_value=False,
        autospec=True,
    ), patch("local_rag.health.chroma_reachable", return_value=False, autospec=True), patch(
        "local_rag.health.model_server_reachable",
        return_value=True,
        autospec=True,
    ):
        client = TestClient(app)
        response = client.get("/api/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["chroma_reachable"] is True
