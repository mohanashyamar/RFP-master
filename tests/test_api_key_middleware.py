"""Optional SMARTD_API_KEY middleware."""

from __future__ import annotations

import os
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware
from local_rag.security.api_key_registry import _keys_match as _api_keys_match


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/search")
    def search() -> dict[str, str]:
        return {"ok": "true"}

    @app.get("/api/auth/trial")
    def trial() -> dict[str, str]:
        return {"enabled": "false"}

    return TestClient(app)


def test_no_key_required_when_unset() -> None:
    with patch.dict(
        os.environ,
        {"SMARTD_DEPLOY_PROFILE": "dev-docker"},
        clear=False,
    ):
        os.environ.pop("SMARTD_API_KEY", None)
        client = _client()
        assert client.get("/api/search").status_code == 200


def test_missing_key_returns_401() -> None:
    with patch.dict(os.environ, {"SMARTD_API_KEY": "secret"}, clear=False):
        client = _client()
        assert client.get("/api/search").status_code == 401
        assert client.get("/api/search", headers={"X-API-Key": "secret"}).status_code == 200


def test_health_live_exempt() -> None:
    with patch.dict(os.environ, {"SMARTD_API_KEY": "secret"}, clear=False):
        client = _client()
        assert client.get("/api/health").status_code == 401


def test_health_live_probe_exempt() -> None:
    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)

    @app.get("/api/health/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    with patch.dict(os.environ, {"SMARTD_API_KEY": "secret"}, clear=False):
        assert TestClient(app).get("/api/health/live").status_code == 200


def test_wrong_key_same_length_returns_401() -> None:
    with patch.dict(os.environ, {"SMARTD_API_KEY": "secret-key-12"}, clear=False):
        client = _client()
        assert (
            client.get("/api/search", headers={"X-API-Key": "secret-key-99"}).status_code
            == 401
        )


def test_wrong_key_different_length_returns_401() -> None:
    with patch.dict(os.environ, {"SMARTD_API_KEY": "secret"}, clear=False):
        client = _client()
        assert client.get("/api/search", headers={"X-API-Key": "x"}).status_code == 401


def test_api_keys_match_uses_constant_time_compare() -> None:
    assert _api_keys_match("abc", "abc") is True
    assert _api_keys_match("abc", "abd") is False
    assert _api_keys_match("ab", "abc") is False


def test_exempt_paths_omits_docs_outside_dev_mode() -> None:
    from api.middleware.api_key import _exempt_paths

    with patch("api.middleware.api_key.is_dev_mode", return_value=False):
        paths = _exempt_paths()
    assert "/docs" not in paths
    assert "/api/health/live" in paths
    assert "/api/health" not in paths


def test_exempt_paths_includes_docs_in_dev_mode() -> None:
    from api.middleware.api_key import _exempt_paths

    with patch("api.middleware.api_key.is_dev_mode", return_value=True):
        paths = _exempt_paths()
    assert "/docs" in paths


def test_production_without_api_keys_returns_401_without_internal_names() -> None:
    from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests

    reset_runtime_security_flags_for_tests()
    with patch.dict(
        os.environ,
        {"SMARTD_DEPLOY_PROFILE": "prod-docker"},
        clear=False,
    ):
        os.environ.pop("SMARTD_API_KEY", None)
        os.environ.pop("SMARTD_API_KEYS", None)
        os.environ.pop("SMARTD_ALLOW_INSECURE_API", None)
        reset_runtime_security_flags_for_tests()
        client = _client()
        response = client.get("/api/search")
        assert response.status_code == 401
        detail = response.json()["detail"]
        assert detail == "Authentication required."
        assert "SMARTD_" not in detail
        trial = client.get("/api/auth/trial")
        assert trial.status_code == 200
        assert "SMARTD_" not in trial.text
    reset_runtime_security_flags_for_tests()
