"""Optional RFP_API_KEY middleware."""

from __future__ import annotations

import os
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/search")
    def search() -> dict[str, str]:
        return {"ok": "true"}

    return TestClient(app)


def test_no_key_required_when_unset() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("RFP_API_KEY", None)
        client = _client()
        assert client.get("/api/search").status_code == 200


def test_missing_key_returns_401() -> None:
    with patch.dict(os.environ, {"RFP_API_KEY": "secret"}, clear=False):
        client = _client()
        assert client.get("/api/search").status_code == 401
        assert client.get("/api/search", headers={"X-API-Key": "secret"}).status_code == 200


def test_health_exempt() -> None:
    with patch.dict(os.environ, {"RFP_API_KEY": "secret"}, clear=False):
        client = _client()
        assert client.get("/api/health").status_code == 200
