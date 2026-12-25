"""Tests for /api/health/live and /api/health/ready (HTTP 200 vs 503)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import health as health_routes
from local_rag.core.app import RAGApp
from local_rag.index.types import KBStatus


def _make_client(*, kernel_started: bool = True) -> TestClient:
    app = FastAPI()
    app.include_router(health_routes.router)
    app.state.rag_app = MagicMock(spec=RAGApp)
    app.state.rag_app.health.return_value = {"started": kernel_started}
    return TestClient(app)


def _kb_status(*, ready: bool = True) -> KBStatus:
    return KBStatus(
        ready=ready,
        chunk_count=10 if ready else 0,
        source_files=[],
        embedding_model="test-model",
        db_path="postgres",
        collection_name="demo",
    )


def test_health_live_always_200() -> None:
    client = _make_client(kernel_started=False)
    res = client.get("/api/health/live")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_health_ready_returns_200_when_all_backends_healthy() -> None:
    client = _make_client(kernel_started=True)
    with patch(
        "local_rag.index.runtime_status.active_vector_store_status",
        return_value=_kb_status(ready=True),
        autospec=True,
    ), patch(
        "local_rag.index.runtime_status.requires_chroma_connectivity",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.health.model_server_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.postgres_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.pgvector_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.redis_reachable",
        return_value=True,
        autospec=True,
    ):
        res = client.get("/api/health/ready")

    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["ready"] is True
    assert body["components"]["postgres"] == "ok"
    assert body["components"]["pgvector"] == "ok"
    assert body["components"]["redis"] == "ok"


def test_health_ready_returns_503_when_postgres_fails() -> None:
    client = _make_client(kernel_started=True)
    with patch(
        "local_rag.index.runtime_status.active_vector_store_status",
        return_value=_kb_status(ready=True),
        autospec=True,
    ), patch(
        "local_rag.index.runtime_status.requires_chroma_connectivity",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.health.model_server_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.postgres_reachable",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.health.pgvector_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.redis_reachable",
        return_value=True,
        autospec=True,
    ):
        res = client.get("/api/health/ready")

    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "degraded"
    assert body["ready"] is False
    assert body["postgres_reachable"] is False
    assert body["components"]["postgres"] == "degraded"
    assert "postgres://" not in res.text


def test_health_ready_returns_503_when_pgvector_fails() -> None:
    client = _make_client(kernel_started=True)
    with patch(
        "local_rag.index.runtime_status.active_vector_store_status",
        return_value=_kb_status(ready=True),
        autospec=True,
    ), patch(
        "local_rag.index.runtime_status.requires_chroma_connectivity",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.health.model_server_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.postgres_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.pgvector_reachable",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.health.redis_reachable",
        return_value=None,
        autospec=True,
    ):
        res = client.get("/api/health/ready")

    assert res.status_code == 503
    body = res.json()
    assert body["ready"] is False
    assert body["components"]["pgvector"] == "degraded"
    assert body["components"]["redis"] == "not_configured"


def test_health_ready_returns_503_when_redis_fails() -> None:
    client = _make_client(kernel_started=True)
    with patch(
        "local_rag.index.runtime_status.active_vector_store_status",
        return_value=_kb_status(ready=True),
        autospec=True,
    ), patch(
        "local_rag.index.runtime_status.requires_chroma_connectivity",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.health.model_server_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.postgres_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.pgvector_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.redis_reachable",
        return_value=False,
        autospec=True,
    ):
        res = client.get("/api/health/ready")

    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "degraded"
    assert body["ready"] is False
    assert body["redis_reachable"] is False
    assert body["components"]["redis"] == "degraded"
    assert "redis://" not in res.text


def test_health_ready_returns_503_when_kernel_not_started() -> None:
    client = _make_client(kernel_started=False)
    with patch(
        "local_rag.index.runtime_status.active_vector_store_status",
        return_value=_kb_status(ready=True),
        autospec=True,
    ), patch(
        "local_rag.index.runtime_status.requires_chroma_connectivity",
        return_value=False,
        autospec=True,
    ), patch(
        "local_rag.health.model_server_reachable",
        return_value=True,
        autospec=True,
    ), patch(
        "local_rag.health.postgres_reachable",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.health.pgvector_reachable",
        return_value=None,
        autospec=True,
    ), patch(
        "local_rag.health.redis_reachable",
        return_value=None,
        autospec=True,
    ):
        res = client.get("/api/health/ready")

    assert res.status_code == 503
    assert res.json()["ready"] is False


def test_redis_reachable_returns_none_when_unconfigured(monkeypatch) -> None:
    from local_rag.health import redis_reachable

    monkeypatch.delenv("REDIS_URL", raising=False)
    assert redis_reachable() is None


def test_postgres_reachable_returns_none_when_store_disabled(monkeypatch) -> None:
    from local_rag.health import postgres_reachable

    monkeypatch.setenv("PROJECT_STORE", "file")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert postgres_reachable() is None
