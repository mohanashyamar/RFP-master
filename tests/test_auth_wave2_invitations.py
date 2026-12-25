"""Wave 2 invitation completeness tests: auto sign-in, email mismatch, MFA-safe existing accept, signup & social invites."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import auth_invitations, auth_self_service, auth_social
from api.routes.auth import TokenResponse
from api.services.social_login import resolve_social_user
from local_rag.db.org_invitation_store import OrgInvitation
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.social_oidc import parse_social_state_claims
from local_rag.security.user_store import OrgGrant, User
from tests.test_auth_self_service import _InMemoryOtpHarness, _InMemoryUserHarness


def _invite(**overrides) -> OrgInvitation:
    base = {
        "id": "inv-wave2-1",
        "org_id": "acme",
        "email": "invitee@acme.test",
        "role": "member",
        "expires_at": datetime.now(UTC) + timedelta(days=7),
        "accepted_at": None,
        "revoked_at": None,
        "invited_by": "admin-1",
    }
    base.update(overrides)
    return OrgInvitation(**base)


def _fake_tokens() -> TokenResponse:
    return TokenResponse(
        access_token="acc.jwt.token",
        refresh_token="ref.jwt.token",
        token_type="bearer",
        expires_in=900,
        must_change_password=False,
        mfa_enrollment_required=False,
    )


@pytest.fixture
def wave2_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "k" * 40)
    monkeypatch.setenv("AUTH_SELF_SIGNUP_ENABLED", "true")
    monkeypatch.setenv("SMARTD_ALLOW_INSECURE_API", "true")
    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "https://api.ragstudio.test")
    monkeypatch.setenv("SMARTD_PUBLIC_UI_URL", "https://app.ragstudio.test")


def _inv_client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_invitations.router)
    return TestClient(app)


def test_new_user_invite_accept_auto_signs_in(wave2_env: None) -> None:
    created = User(
        id="u-new-1",
        email="invitee@acme.test",
        display_name="Invitee",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash="hash",
    )
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth_invitations._enforce_invitation_rate_limit", autospec=True),
        patch("api.routes.auth_invitations.is_jwt_configured", return_value=True, autospec=True),
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=_invite(), autospec=True),
        patch("api.services.org_invitation_service.password_login_blocked_for_org", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.org_sso_enabled", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.org_invitation_service.create_user", return_value=created, autospec=True),
        patch("api.services.org_invitation_service.mark_invitation_accepted", return_value=True, autospec=True),
        patch("api.routes.auth._issue_token_pair", return_value=_fake_tokens(), autospec=True) as issue_mock,
    ):
        res = _inv_client().post(
            "/api/auth/invitations/accept",
            json={"token": "invite-token-1234567890", "password": "strong-passphrase-12345"},
        )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "authenticated"
    assert body["next"] == "app"
    assert body["access_token"] == "acc.jwt.token"
    assert body["refresh_token"] == "ref.jwt.token"
    issue_mock.assert_called_once_with(created, explicit_org_id="acme")


def test_invite_accept_returns_structured_email_mismatch(wave2_env: None) -> None:
    other_user = User(
        id="u-other",
        email="someone-else@other.test",
        display_name="Other",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash="hash",
    )
    bearer, _jti = create_access_token(other_user.id, token_version=1, is_platform_admin=False)
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth_invitations._enforce_invitation_rate_limit", autospec=True),
        patch("api.routes.auth_invitations.is_jwt_configured", return_value=True, autospec=True),
        patch("api.routes.auth_invitations.is_access_token_jti_denied", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=_invite(), autospec=True),
        patch("api.services.org_invitation_service.get_user_by_id", return_value=other_user, autospec=True),
    ):
        res = _inv_client().post(
            "/api/auth/invitations/accept",
            headers={"Authorization": f"Bearer {bearer}"},
            json={"token": "invite-token-1234567890"},
        )
    assert res.status_code == 403
    detail = res.json()["detail"]
    assert detail["code"] == "email_mismatch"
    assert detail["expected_email"] == "invitee@acme.test"
    assert detail["signed_in_email"] == "someone-else@other.test"


def test_existing_user_invite_rejects_password_only_bypass_and_accepts_authenticated_session(wave2_env: None) -> None:
    existing = User(
        id="u-existing",
        email="invitee@acme.test",
        display_name="Existing",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash="hash",
        password_login_enabled=True,
    )
    bearer, _jti = create_access_token(existing.id, token_version=1, is_platform_admin=False)
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("api.routes.auth_invitations._enforce_invitation_rate_limit", autospec=True),
        patch("api.routes.auth_invitations.is_jwt_configured", return_value=True, autospec=True),
        patch("api.routes.auth_invitations.is_access_token_jti_denied", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=_invite(), autospec=True),
        patch("api.services.org_invitation_service.password_login_blocked_for_org", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.org_sso_enabled", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=existing, autospec=True),
        patch("api.services.org_invitation_service.get_user_by_id", return_value=existing, autospec=True),
        patch("api.services.org_invitation_service.upsert_user_org_grant", autospec=True) as grant_mock,
        patch("api.services.org_invitation_service.mark_invitation_accepted", return_value=True, autospec=True),
    ):
        client = _inv_client()
        # Unauthenticated password-only attempt must be rejected (cannot bypass MFA)
        r_bypass = client.post(
            "/api/auth/invitations/accept",
            json={"token": "invite-token-1234567890", "password": "strong-passphrase-12345"},
        )
        assert r_bypass.status_code == 401
        assert r_bypass.json()["detail"]["code"] == "signin_required"
        grant_mock.assert_not_called()

        # Authenticated session for the invitee succeeds directly
        r_authed = client.post(
            "/api/auth/invitations/accept",
            headers={"Authorization": f"Bearer {bearer}"},
            json={"token": "invite-token-1234567890"},
        )
        assert r_authed.status_code == 200
        assert r_authed.json()["next"] == "app"
        grant_mock.assert_called_once_with("u-existing", "acme", "member")


def test_signup_with_invite_token_joins_invited_org_without_personal_workspace(
    wave2_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMTP_HOST", "smtp.test.local")
    otp = _InMemoryOtpHarness()
    users = _InMemoryUserHarness()
    inv = _invite()
    sent_codes: list[str] = []
    provision_mock = MagicMock()
    grant_mock = MagicMock()
    mark_mock = MagicMock(return_value=True)

    app = FastAPI()
    app.include_router(auth_self_service.router)
    client = TestClient(app)

    with (
        patch.object(auth_self_service, "_ensure_identity_ready", autospec=True),
        patch.object(auth_self_service, "login_rate_limit_status", return_value=LoginRateLimitStatus.ALLOWED, autospec=True),
        patch.object(auth_self_service, "get_user_by_email", side_effect=users.get_by_email, autospec=True),
        patch.object(auth_self_service, "create_user_with_password_hash", side_effect=users.create_user_with_hash, autospec=True),
        patch.object(auth_self_service, "record_terms_acceptance", autospec=True),
        patch.object(auth_self_service, "create_email_code", side_effect=otp.create_email_code, autospec=True),
        patch.object(auth_self_service, "verify_and_consume_email_code", side_effect=otp.verify_and_consume_email_code, autospec=True),
        patch.object(
            auth_self_service,
            "send_signup_otp_email",
            side_effect=lambda *, to_email, code, display_name=None: sent_codes.append(code),
            autospec=True,
        ),
        patch.object(auth_self_service, "get_invitation_by_token", return_value=inv, autospec=True),
        patch.object(auth_self_service, "password_login_blocked_for_org", return_value=False, autospec=True),
        patch.object(auth_self_service, "upsert_user_org_grant", grant_mock),
        patch.object(auth_self_service, "mark_invitation_accepted", mark_mock),
        patch.object(auth_self_service, "provision_personal_workspace", provision_mock),
        patch.object(auth_self_service, "_issue_token_pair", return_value=_fake_tokens(), autospec=True),
    ):
        r1 = client.post(
            "/api/auth/signup",
            json={
                "name": "Invitee Name",
                "email": "invitee@acme.test",
                "password": "strong-passphrase-12345",
                "invite_token": "invite-token-1234567890",
                "accept_terms": True,
            },
        )
        assert r1.status_code == 200
        assert r1.json()["status"] == "verification_required"
        assert len(sent_codes) == 1

        r2 = client.post(
            "/api/auth/signup/verify",
            json={"email": "invitee@acme.test", "code": sent_codes[0]},
        )
        assert r2.status_code == 200
        body = r2.json()
        assert body["status"] == "authenticated"
        assert body["org_id"] == "acme"
        provision_mock.assert_not_called()
        grant_mock.assert_called_once()
        mark_mock.assert_called_once_with("inv-wave2-1")


def test_social_login_with_invite_joins_org_without_personal_workspace(wave2_env: None) -> None:
    inv = _invite()
    created = User(
        id="u-soc-inv",
        email="invitee@acme.test",
        display_name="Invitee",
        is_active=True,
        is_platform_admin=False,
        token_version=1,
        password_hash=None,
        password_login_enabled=False,
    )
    provision_mock = MagicMock()
    mark_mock = MagicMock(return_value=True)

    with (
        patch("api.services.social_login.get_invitation_by_id", return_value=inv, autospec=True),
        patch("api.services.social_login.org_force_sso", return_value=False, autospec=True),
        patch("api.services.social_login.get_social_identity", return_value=None, autospec=True),
        patch("api.services.social_login.get_user_by_email", return_value=None, autospec=True),
        patch("api.services.social_login.create_user_without_password", return_value=created, autospec=True) as create_mock,
        patch("api.services.social_login.link_social_identity", autospec=True) as link_mock,
        patch("api.services.social_login.mark_invitation_accepted", mark_mock),
        patch("api.services.social_login.provision_personal_workspace", provision_mock),
    ):
        user = resolve_social_user(
            provider="google",
            subject="sub-123",
            email="invitee@acme.test",
            email_verified=True,
            display_name="Invitee",
            invitation_id="inv-wave2-1",
        )
    assert user.id == "u-soc-inv"
    assert create_mock.call_args.kwargs["org_ids"] == [OrgGrant(org_id="acme", role="member")]
    link_mock.assert_called_once()
    mark_mock.assert_called_once_with("inv-wave2-1")
    provision_mock.assert_not_called()


def test_social_authorize_encodes_invite_id_not_raw_token_in_state(
    wave2_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "gid")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "gsec")
    inv = _invite()
    captured_states: list[str] = []

    app = FastAPI()
    app.include_router(auth_social.router)
    client = TestClient(app)

    with (
        patch.object(auth_social, "_ensure_identity_ready", autospec=True),
        patch.object(auth_social, "get_invitation_by_token", return_value=inv, autospec=True),
        patch.object(
            auth_social,
            "create_social_login_attempt",
            side_effect=lambda *, state, provider, nonce, code_verifier, return_to=None: captured_states.append(state),
            autospec=True,
        ),
        patch.object(auth_social, "build_social_authorization_url", return_value="https://accounts.google.com/o/oauth2/v2/auth", autospec=True),
    ):
        res = client.get(
            "/api/auth/social/google/authorize?invite=super-secret-raw-invite-token",
            follow_redirects=False,
        )
    assert res.status_code == 302
    assert len(captured_states) == 1
    assert "super-secret-raw-invite-token" not in captured_states[0]
    provider, _nonce, invite_id = parse_social_state_claims(captured_states[0])
    assert provider == "google"
    assert invite_id == "inv-wave2-1"
