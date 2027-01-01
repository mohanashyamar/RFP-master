from __future__ import annotations

import httpx
import pytest

from nexus_rag.errors import NexusAuthError, NexusNotFoundError, NexusRateLimitError
from nexus_rag.models import RetrievalFilters
from tests.conftest import json_response, request_json


def test_health_and_auth_headers(mock_client):
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["api_key"] = request.headers.get("X-API-Key", "")
        seen["org"] = request.headers.get("X-Org-Id", "")
        if request.url.path == "/api/health/live":
            return json_response(200, {"status": "ok"})
        if request.url.path == "/api/health":
            return json_response(
                200,
                {
                    "status": "ok",
                    "db_ready": True,
                    "chunk_count": 3,
                    "embedding_model": "BAAI/bge-m3",
                },
            )
        return json_response(404, {"detail": "missing"})

    client = mock_client(handler)
    assert client.live().status == "ok"
    health = client.health()
    assert health.embedding_model == "BAAI/bge-m3"
    assert seen["api_key"] == "test-key"
    assert seen["org"] == "default"


def test_jwt_header_takes_precedence(mock_client):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer tok"
        assert "X-API-Key" not in request.headers
        return json_response(200, {"user_id": "u1", "email": "a@b.c"})

    client = mock_client(handler, api_key="test-key", access_token="tok")
    assert client.me()["user_id"] == "u1"


def test_login_stores_access_token(mock_client):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/api/auth/login":
            return json_response(
                200,
                {
                    "access_token": "abc",
                    "refresh_token": "ref",
                    "token_type": "bearer",
                    "expires_in": 60,
                },
            )
        assert request.headers.get("Authorization") == "Bearer abc"
        return json_response(200, {"user_id": "u1"})

    client = mock_client(handler, api_key=None)
    tokens = client.login("a@b.c", "secret")
    assert tokens.access_token == "abc"
    assert client.me()["user_id"] == "u1"
    assert calls == ["/api/auth/login", "/api/auth/me"]


def test_search_sends_filters(mock_client):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/projects/handbook/search"
        body = request_json(request)
        assert body["query"] == "retention"
        assert body["filter_source"] == "policy.pdf"
        assert body["filter_corpus_tags"] == {"team": "legal"}
        return json_response(
            200,
            {
                "query": "retention",
                "status": "ok",
                "total_found": 1,
                "results": [
                    {
                        "document": "Keep records 7 years.",
                        "source": "policy.pdf",
                        "doc_type": "pdf",
                        "page": 2,
                        "score": 0.9,
                        "chunk_id": "chunk_0",
                    }
                ],
                "metadata": {},
            },
        )

    client = mock_client(handler)
    result = client.search(
        "handbook",
        "retention",
        filters=RetrievalFilters(filter_source="policy.pdf", filter_corpus_tags={"team": "legal"}),
    )
    assert result.results[0].source == "policy.pdf"


def test_ask_exposes_citations(mock_client):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/projects/handbook/generate"
        body = request_json(request)
        assert body["question"] == "How long are records kept?"
        return json_response(
            200,
            {
                "question": body["question"],
                "answer": "Seven years.",
                "sources": ["policy.pdf"],
                "results": [
                    {
                        "document": "Keep records 7 years.",
                        "source": "policy.pdf",
                        "doc_type": "PDF",
                        "page": 2,
                        "vector_score": 0.4,
                        "rerank_score": 0.8,
                        "chunk_id": "chunk_1",
                    }
                ],
                "status": "ok",
                "metadata": {},
            },
        )

    answer = mock_client(handler).ask("handbook", "How long are records kept?")
    assert answer.answer == "Seven years."
    assert answer.citations[0].chunk_id == "chunk_1"
    assert answer.citations[0].source == "policy.pdf"


def test_error_mapping(mock_client):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/missing"):
            return json_response(404, {"detail": "Project not found."})
        if request.url.path.endswith("/search"):
            return json_response(401, {"detail": "Invalid or expired token."})
        return json_response(429, {"detail": {"code": "RATE_LIMIT_EXCEEDED", "detail": "Rate limit exceeded."}})

    client = mock_client(handler, max_retries=0)
    with pytest.raises(NexusNotFoundError):
        client.get_project("missing")
    with pytest.raises(NexusAuthError):
        client.search("handbook", "q")
    with pytest.raises(NexusRateLimitError) as exc:
        client.list_projects()
    assert exc.value.code == "RATE_LIMIT_EXCEEDED"


def test_upload_uses_multipart(mock_client, tmp_path):
    sample = tmp_path / "note.md"
    sample.write_text("# Hello", encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/projects/handbook/ingest/upload"
        assert "multipart/form-data" in request.headers.get("Content-Type", "")
        return json_response(200, {"status": "ok", "files": ["note.md"], "rejected": [], "project_id": "handbook"})

    result = mock_client(handler).upload("handbook", [sample])
    assert result.files == ["note.md"]


def test_org_required_for_org_search(mock_client):
    client = mock_client(lambda request: json_response(200, {}), org_id=None)
    with pytest.raises(ValueError, match="org_id"):
        client.search_org("q")
