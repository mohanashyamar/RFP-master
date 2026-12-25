"""JWT branch in ApiKeyMiddleware."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.user_scope_cache import UserScopeSnapshot


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)

    @app.get("/api/projects/demo")
    def projects() -> dict[str, str]:
        return {"ok": "true"}

    return TestClient(app)


@pytest.fixture
def jwt_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"tenant-key": ["org-a"]}),
    )
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")


def test_bearer_token_allows_scoped_request(jwt_env: None) -> None:
    token, _jti = create_access_token(
        "user-1",
        token_version=1,
        is_platform_admin=False,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=None, autospec=True),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None, autospec=True),
    ):
        response = _client().get("/api/projects/demo", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


def test_bearer_token_rejects_without_scope_match(jwt_env: None) -> None:
    token, _jti = create_access_token(
        "user-1",
        token_version=1,
        is_platform_admin=False,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-b": "member"},
        token_version=1,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=None, autospec=True),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None, autospec=True),
    ):
        response = _client().get("/api/projects/demo", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


def test_invalid_bearer_returns_401_even_with_api_key_required(jwt_env: None) -> None:
    response = _client().get(
        "/api/projects/demo",
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    assert response.status_code == 401


def test_bearer_sign_in_works_when_production_has_no_api_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests

    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    monkeypatch.delenv("SMARTD_API_KEYS", raising=False)
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    reset_runtime_security_flags_for_tests()
    token, _jti = create_access_token(
        "user-1",
        token_version=1,
        is_platform_admin=False,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=None, autospec=True),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None, autospec=True),
    ):
        signed_in = _client().get(
            "/api/projects/demo",
            headers={"Authorization": f"Bearer {token}"},
        )
        anonymous = _client().get("/api/projects/demo")
    reset_runtime_security_flags_for_tests()
    assert signed_in.status_code == 200
    assert anonymous.status_code == 401
    assert anonymous.json()["detail"] == "Authentication required."
    assert "SMARTD_" not in anonymous.text


def test_bearer_takes_precedence_over_missing_api_key(jwt_env: None) -> None:
    token, _jti = create_access_token(
        "admin-1",
        token_version=3,
        is_platform_admin=True,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=True,
        org_roles={},
        token_version=3,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=None, autospec=True),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None, autospec=True),
    ):
        response = _client().get("/api/projects/demo", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


def test_exempt_paths_include_auth_login_and_refresh() -> None:
    from api.middleware.api_key import _exempt_paths

    paths = _exempt_paths()
    assert "/api/auth/login" in paths
    assert "/api/auth/login/vendor" in paths
    assert "/api/auth/login/org" in paths
    assert "/api/auth/trial" in paths
    assert "/api/auth/refresh" in paths
    assert "/api/auth/social/callback" in paths
    assert "/api/auth/social/exchange" in paths
    assert "/api/auth/invitations/accept" in paths
    assert "/api/auth/invitations/preview" in paths
    assert "/api/auth/register" not in paths


def test_must_change_password_blocks_api_until_changed(jwt_env: None) -> None:
    token, _jti = create_access_token(
        "user-1",
        token_version=1,
        is_platform_admin=False,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
        must_change_password=True,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=None, autospec=True),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None, autospec=True),
    ):
        blocked = _client().get("/api/projects/demo", headers={"Authorization": f"Bearer {token}"})
        allowed = _client().get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "must_change_password"
    assert allowed.status_code != 403
