"""Tests for org member invite by email."""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.api_key import ApiKeyMiddleware
from api.routes import organizations as org_routes
from local_rag.security.org_roles import USER_ORG_ROLE_MEMBER
from tests.fixture_secrets import fixture_register_password, fixture_stub_stored_hash


@dataclass(frozen=True)
class _FakeUser:
    id: str
    email: str
    display_name: str | None
    is_active: bool
    is_platform_admin: bool
    token_version: int
    password_hash: str
    must_change_password: bool = False


@dataclass(frozen=True)
class _FakeOrg:
    id: str
    display_name: str


@pytest.fixture
def invite_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")


def _org_client() -> TestClient:
    app = FastAPI()
    app.add_middleware(ApiKeyMiddleware)
    app.include_router(org_routes.router)
    return TestClient(app)


def test_invite_existing_user_adds_grant(invite_env: None) -> None:
    client = _org_client()
    user = _FakeUser(
        id="user-1",
        email="jane@acme.test",
        display_name="Jane",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
    )
    workspace = type("Ws", (), {"organization_by_id": lambda _self, oid: _FakeOrg(oid, "Acme")})()
    with (
        patch("api.routes.organizations.assert_caller_may_access_org"),
        patch("api.routes.organizations.require_org_members_admin"),
        patch("api.routes.organizations._require_postgres_for_org_members"),
        patch("api.routes.organizations.load_workspace", return_value=workspace),
        patch("local_rag.security.user_store.get_user_by_email", return_value=user),
        patch("local_rag.security.user_store.get_user_by_id", return_value=user),
        patch("local_rag.security.user_store.upsert_user_org_grant") as upsert_mock,
        patch("local_rag.security.user_store.create_user") as create_mock,
        patch("local_rag.security.personal_api_keys.insert_user_org_api_key") as provision_mock,
        patch("local_rag.security.api_key_cache.invalidate_api_key_cache"),
    ):
        provision_mock.return_value = (42, "secret-key", "hash")
        response = client.post(
            "/api/organizations/acme/members/invite",
            json={"email": "jane@acme.test", "role": "member"},
        )
    assert response.status_code == 201
    body = response.json()
    assert body["member"]["email"] == "jane@acme.test"
    assert body["mcp_api_key"]["id"] == 42
    upsert_mock.assert_called_once_with("user-1", "acme", USER_ORG_ROLE_MEMBER)
    create_mock.assert_not_called()
    provision_mock.assert_called_once()


def test_invite_new_user_requires_password(invite_env: None) -> None:
    client = _org_client()
    workspace = type("Ws", (), {"organization_by_id": lambda _self, oid: _FakeOrg(oid, "Acme")})()
    with (
        patch("api.routes.organizations.assert_caller_may_access_org"),
        patch("api.routes.organizations.require_org_members_admin"),
        patch("api.routes.organizations._require_postgres_for_org_members"),
        patch("api.routes.organizations.load_workspace", return_value=workspace),
        patch("local_rag.security.user_store.get_user_by_email", return_value=None),
    ):
        response = client.post(
            "/api/organizations/acme/members/invite",
            json={"email": "new@acme.test", "role": "member"},
        )
    assert response.status_code == 400
    assert "password" in response.json()["detail"].lower()


def test_invite_new_user_creates_account(invite_env: None) -> None:
    client = _org_client()
    workspace = type("Ws", (), {"organization_by_id": lambda _self, oid: _FakeOrg(oid, "Acme")})()
    created = _FakeUser(
        id="user-new",
        email="new@acme.test",
        display_name=None,
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=fixture_stub_stored_hash(),
        must_change_password=True,
    )
    with (
        patch("api.routes.organizations.assert_caller_may_access_org"),
        patch("api.routes.organizations.require_org_members_admin"),
        patch("api.routes.organizations._require_postgres_for_org_members"),
        patch("api.routes.organizations.load_workspace", return_value=workspace),
        patch("local_rag.security.user_store.get_user_by_email", return_value=None),
        patch("local_rag.security.user_store.create_user", return_value=created) as create_mock,
        patch("local_rag.security.user_store.get_user_by_id", return_value=created),
        patch("local_rag.security.user_store.upsert_user_org_grant") as upsert_mock,
    ):
        response = client.post(
            "/api/organizations/acme/members/invite",
            json={
                "email": "new@acme.test",
                "role": "member",
                "password": fixture_register_password(),
            },
        )
    assert response.status_code == 201
    create_mock.assert_called_once()
    upsert_mock.assert_not_called()
    assert response.json()["member"]["user_id"] == "user-new"
