"""Tests for org member invite by email."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import organizations as org_routes
from local_rag.db.org_invitation_store import OrgInvitation


@dataclass(frozen=True)
class _FakeOrg:
    id: str
    display_name: str


@pytest.fixture
def invite_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")


def _org_client() -> TestClient:
    app = FastAPI()
    app.include_router(org_routes.router)
    return TestClient(app)


def _invitation() -> OrgInvitation:
    return OrgInvitation(
        id="inv-1",
        org_id="acme",
        email="new@acme.test",
        role="member",
        expires_at=datetime.now(UTC) + timedelta(days=7),
        accepted_at=None,
        revoked_at=None,
        invited_by=None,
    )


def test_invite_creates_pending_invitation_without_password(invite_env: None) -> None:
    client = _org_client()
    workspace = type("Ws", (), {"organization_by_id": lambda _self, oid: _FakeOrg(oid, "Acme")})()
    with (
        patch("api.routes.organizations.assert_caller_may_access_org", autospec=True),
        patch("api.routes.organizations.require_org_members_admin", autospec=True),
        patch("api.routes.organizations._require_postgres_for_org_members", autospec=True),
        patch("api.services.org_invitation_service.load_workspace", return_value=workspace, autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=None, autospec=True),
        patch(
            "api.services.org_invitation_service.create_invitation",
            return_value=(_invitation(), "invite-token-value"),
            autospec=True,
        ) as create_mock,
        patch("local_rag.security.user_store.create_user", autospec=True) as user_mock,
        patch("local_rag.security.personal_api_keys.insert_user_org_api_key", autospec=True) as provision_mock,
    ):
        response = client.post(
            "/api/organizations/acme/members/invite",
            json={
                "email": "new@acme.test",
                "role": "member",
                "password": "admin-chosen-password",
                "provision_mcp_key": True,
            },
        )
    assert response.status_code == 201
    body = response.json()
    assert body["invitation"]["email"] == "new@acme.test"
    assert body["token"] == "invite-token-value"
    assert "accept_url" in body
    assert "mcp_api_key" not in body
    assert "member" not in body
    create_mock.assert_called_once()
    user_mock.assert_not_called()
    provision_mock.assert_not_called()


def test_invite_existing_member_is_rejected(invite_env: None) -> None:
    client = _org_client()
    workspace = type("Ws", (), {"organization_by_id": lambda _self, oid: _FakeOrg(oid, "Acme")})()
    existing = type(
        "User",
        (),
        {"id": "user-1", "email": "jane@acme.test", "is_platform_admin": False, "is_active": True},
    )()
    grant = type("Grant", (), {"org_id": "acme"})()
    with (
        patch("api.routes.organizations.assert_caller_may_access_org", autospec=True),
        patch("api.routes.organizations.require_org_members_admin", autospec=True),
        patch("api.routes.organizations._require_postgres_for_org_members", autospec=True),
        patch("api.services.org_invitation_service.load_workspace", return_value=workspace, autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=existing, autospec=True),
        patch("api.services.org_invitation_service.get_user_org_grants", return_value=[grant], autospec=True),
        patch("api.services.org_invitation_service.create_invitation", autospec=True) as create_mock,
    ):
        response = client.post(
            "/api/organizations/acme/members/invite",
            json={"email": "jane@acme.test", "role": "member"},
        )
    assert response.status_code == 409
    create_mock.assert_not_called()
