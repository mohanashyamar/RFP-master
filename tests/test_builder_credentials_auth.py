"""Builder credential metadata is limited to organization administrators."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.user_scope_cache import UserScopeSnapshot


@pytest.fixture
def credentials_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    monkeypatch.setenv("SMARTD_API_KEYS", json.dumps({"member-key": ["org-a"]}))
    return TestClient(app)


def _jwt_get(client: TestClient, snapshot: UserScopeSnapshot, user_id: str):
    token, _jti = create_access_token(
        user_id,
        token_version=1,
        is_platform_admin=snapshot.is_platform_admin,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot),
        patch("api.deps.org_role.load_user_scope_snapshot", return_value=snapshot),
        patch("api.middleware.api_key.get_user_by_id", return_value=None),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None),
        patch("local_rag.design.credentials.list_credentials", return_value=[]),
    ):
        return client.get(
            "/api/builder/credentials",
            headers={"Authorization": f"Bearer {token}"},
        )


def test_member_cannot_list_builder_credentials(credentials_client: TestClient) -> None:
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
    )
    response = _jwt_get(credentials_client, snapshot, "member-1")
    assert response.status_code == 403


def test_org_admin_can_list_builder_credentials(credentials_client: TestClient) -> None:
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "org_admin"},
        token_version=1,
    )
    response = _jwt_get(credentials_client, snapshot, "admin-1")
    assert response.status_code == 200
    assert response.json() == {"credentials": []}
