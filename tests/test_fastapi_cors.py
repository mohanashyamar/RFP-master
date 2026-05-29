"""FastAPI factory uses explicit CORS origins, not wildcard."""

from __future__ import annotations

import os
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware
from local_rag.adapters.fastapi.factory import _register_middleware
from local_rag.adapters.fastapi.factory import _cors_allowed_origins


def test_cors_defaults_to_local_studio_ports_in_dev_mode() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("CORS_ALLOWED_ORIGINS", None)
        with patch("local_rag.adapters.fastapi.factory.is_dev_mode", return_value=True):
            origins = _cors_allowed_origins()
    assert "http://localhost:3000" in origins
    assert "http://localhost:3001" in origins
    assert "*" not in origins


def test_cors_empty_when_not_dev_and_no_env() -> None:
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("CORS_ALLOWED_ORIGINS", None)
        with patch("local_rag.adapters.fastapi.factory.is_dev_mode", return_value=False):
            assert _cors_allowed_origins() == []


def test_cors_reads_env_list() -> None:
    with patch.dict(
        os.environ,
        {"CORS_ALLOWED_ORIGINS": "https://app.example.com, https://bench.example.com"},
        clear=False,
    ):
        origins = _cors_allowed_origins()
    assert origins == ["https://app.example.com", "https://bench.example.com"]


def test_cors_allows_x_org_id_header_for_preflight() -> None:
    app = FastAPI()
    with patch("local_rag.adapters.fastapi.factory._load_middleware_class", return_value=ApiKeyMiddleware):
        _register_middleware(app, cors_origins=["http://localhost:3000"])

    @app.get("/api/ping")
    def ping() -> dict[str, str]:
        return {"ok": "true"}

    client = TestClient(app)
    response = client.options(
        "/api/ping",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Org-Id",
        },
    )
    assert response.status_code == 200
    allowed_headers = response.headers.get("access-control-allow-headers", "").lower()
    assert "x-org-id" in allowed_headers
