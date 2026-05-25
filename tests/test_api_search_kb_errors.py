"""API search returns HTTP 503 for KB-not-ready and empty-KB (H-08)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError


def _search_client() -> TestClient:
    from api.routes import search

    app = FastAPI()
    app.include_router(search.router)
    return TestClient(app)


def test_search_kb_not_ready_returns_503() -> None:
    client = _search_client()
    with patch("api.routes.search.vectorstore.is_ready", return_value=False):
        response = client.post("/api/search", json={"query": "test query"})
    assert response.status_code == 503
    assert "not ready" in response.json()["detail"].lower()


def test_search_empty_kb_returns_503_via_strict() -> None:
    client = _search_client()
    ready_status = MagicMock(chunk_count=0, message="")
    with (
        patch("api.routes.search.vectorstore.is_ready", return_value=True),
        patch("api.routes.search.vectorstore.status", return_value=ready_status),
        patch(
            "api.routes.search.execute_retrieval_strict",
            side_effect=EmptyKBError("Knowledge base is ready but empty."),
        ),
    ):
        response = client.post("/api/search", json={"query": "test query"})
    assert response.status_code == 503
    assert "empty" in response.json()["detail"].lower()


def test_search_kb_not_ready_from_strict_returns_503() -> None:
    client = _search_client()
    with (
        patch("api.routes.search.vectorstore.is_ready", return_value=True),
        patch(
            "api.routes.search.execute_retrieval_strict",
            side_effect=KBNotReadyError("Knowledge base is not ready."),
        ),
    ):
        response = client.post("/api/search", json={"query": "test query"})
    assert response.status_code == 503
    assert "not ready" in response.json()["detail"].lower()
