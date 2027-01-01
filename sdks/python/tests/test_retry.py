from __future__ import annotations

import httpx

from nexus_rag.errors import NexusRateLimitError
from tests.conftest import json_response


def test_retries_429_then_succeeds(mock_client):
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] < 3:
            return json_response(429, {"detail": "Rate limit exceeded."}, headers={"Retry-After": "0"})
        return json_response(200, {"status": "ok"})

    client = mock_client(handler)
    assert client.live().status == "ok"
    assert attempts["n"] == 3


def test_retries_503_on_post(mock_client):
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            return json_response(503, {"detail": "unavailable"})
        return json_response(
            200,
            {"query": "q", "status": "ok", "total_found": 0, "results": [], "metadata": {}},
        )

    result = mock_client(handler).search("handbook", "q")
    assert result.status == "ok"
    assert attempts["n"] == 2


def test_does_not_retry_500_on_post(mock_client):
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        return json_response(500, {"detail": "boom"})

    client = mock_client(handler)
    try:
        client.search("handbook", "q")
    except Exception:
        pass
    assert attempts["n"] == 1


def test_raises_after_retry_budget(mock_client):
    def handler(request: httpx.Request) -> httpx.Response:
        return json_response(429, {"detail": "Rate limit exceeded."})

    client = mock_client(handler, max_retries=1)
    try:
        client.live()
        raise AssertionError("expected rate limit")
    except NexusRateLimitError:
        pass
