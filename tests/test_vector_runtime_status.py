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
    ):
        assert active_backend_name() == "pgvector"
        assert requires_chroma_connectivity() is False


def test_requires_chroma_connectivity_true_for_chroma_with_host(monkeypatch) -> None:
    monkeypatch.setenv("CHROMA_HOST", "chroma")
    with patch(
        "local_rag.index.runtime_status.resolve_active_index_config",
        return_value={"backend": "chroma"},
    ):
        assert requires_chroma_connectivity() is True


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
    ), patch(
        "local_rag.index.runtime_status.requires_chroma_connectivity",
        return_value=False,
    ), patch("local_rag.health.chroma_reachable", return_value=False), patch(
        "local_rag.health.model_server_reachable",
        return_value=True,
    ):
        client = TestClient(app)
        response = client.get("/api/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["chroma_reachable"] is True
