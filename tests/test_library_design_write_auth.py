"""Library pipeline writes require organization structure administrators."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.user_scope_cache import UserScopeSnapshot


@pytest.fixture
def design_client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    monkeypatch.setenv("SMARTD_API_KEYS", json.dumps({"member-key": ["org-a"]}))
    return TestClient(app)


def _jwt_request(client: TestClient, snapshot: UserScopeSnapshot, user_id: str, method: str, path: str):
    token, _jti = create_access_token(
        user_id,
        token_version=1,
        is_platform_admin=snapshot.is_platform_admin,
    )
    with (
        patch("api.middleware.api_key.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.deps.org_role.load_user_scope_snapshot", return_value=snapshot, autospec=True),
        patch("api.middleware.api_key.get_user_by_id", return_value=None, autospec=True),
        patch("local_rag.security.user_store.get_user_by_id", return_value=None, autospec=True),
        patch("api.deps.org_scope.validate_project_org_access", return_value="org-a", autospec=True),
        patch("api.routes.builder._prepare_library_design_save", side_effect=lambda _pid, design, **_kw: design, autospec=True),
        patch("api.routes.builder.save_library_design", autospec=True),
        patch("api.routes.builder._platform_for_library", return_value=None, autospec=True),
        patch("api.routes.builder.validate_library_design", return_value=[], autospec=True),
        patch("api.routes.builder.resolved_models_payload", return_value={}, autospec=True),
    ):
        return client.request(
            method,
            path,
            headers={"Authorization": f"Bearer {token}", "X-Org-Id": "org-a"},
            json={"design": {"project_id": "lib-a"}} if method == "PUT" else None,
        )


def test_member_cannot_save_library_design(design_client: TestClient) -> None:
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
    )
    response = _jwt_request(
        design_client,
        snapshot,
        "member-1",
        "PUT",
        "/api/builder/libraries/lib-a/design?compile=false",
    )
    assert response.status_code == 403


def test_org_admin_can_reach_library_design_save(design_client: TestClient) -> None:
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "org_admin"},
        token_version=1,
    )
    response = _jwt_request(
        design_client,
        snapshot,
        "admin-1",
        "PUT",
        "/api/builder/libraries/lib-a/design?compile=false",
    )
    assert response.status_code != 403
