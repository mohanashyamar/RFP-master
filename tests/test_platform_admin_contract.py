"""Platform admin capability contract tests."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware
from api.routes import admin_keys as admin_keys_routes
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.user_scope_cache import UserScopeSnapshot


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)
    app.include_router(admin_keys_routes.router)
    return TestClient(app)


@pytest.fixture
def jwt_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")


def test_jwt_platform_admin_can_list_keys(jwt_env: None) -> None:
    token, _jti = create_access_token("admin-1", token_version=1, is_platform_admin=True)
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=True,
        org_roles={},
        token_version=1,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot),
        patch("api.middleware.api_key.get_user_by_id", return_value=None),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None),
    ):
        response = _client().get(
            "/api/admin/keys",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert response.status_code == 200


def test_scoped_api_key_rejected_for_admin_keys(jwt_env: None) -> None:
    with patch.dict("os.environ", {"SMARTD_API_KEYS": json.dumps({"tenant": ["org-a"]})}, clear=False):
        response = _client().get("/api/admin/keys", headers={"X-API-Key": "tenant"})
    assert response.status_code == 403
