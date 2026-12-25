"""Comprehensive verification tests for Section 2 (Steps 1-9)."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from xml.etree import ElementTree as ET

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes import auth_invitations, auth_social, auth_sso, org_invitations, organizations
from api.services import org_invitation_service, org_sso_config_service
from local_rag.db.org_invitation_store import OrgInvitation
from local_rag.db.org_security_config_types import DEFAULT_PASSWORD_MIN_LENGTH, OrgSecurityConfigRow
from local_rag.db.org_sso_config_types import OrgSsoConfigRow
from local_rag.security.auth_policy import (
    mfa_enrollment_required,
    mfa_required_for_user,
    password_below_policy_minimum,
)
from local_rag.security.egress_policy import validate_and_resolve_egress_url
from local_rag.security.identity_housekeeping import run_identity_housekeeping
from local_rag.security.jwt_auth import create_access_token
from local_rag.security.jwt_denylist import check_production_revocation_readiness
from local_rag.security.mfa_totp import (
    generate_recovery_codes,
    generate_totp_secret,
    totp_code,
    verify_totp_code_with_step,
)
from local_rag.security.oidc_client import (
    OidcDiscovery,
    create_sso_exchange_token,
    verify_oidc_id_token,
)
from local_rag.security.org_security_policy import validate_password_against_policy
from local_rag.security.password import hash_password
from local_rag.security.password_blocklist import is_common_password
from local_rag.security.saml_assertion import validate_saml_assertion
from local_rag.security.saml_client import _resolve_saml_metadata
from local_rag.security.social_oidc import _claim_email_verified, create_social_exchange_token
from local_rag.security.trial_access import is_trial_principal


@pytest.fixture
def jwt_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 64)
    monkeypatch.setenv("JWT_ALGORITHM", "HS256")


# --- Step 1: Session safety after password change & create_admin.py ---


def test_step1_change_password_revokes_all_refresh_tokens() -> None:
    from local_rag.security import user_store

    executed_sql: list[str] = []

    class _FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params=None):
            executed_sql.append(str(sql))
            res = MagicMock()
            if "UPDATE users" in str(sql):
                res.fetchone.return_value = (
                    "u-1",
                    "admin@acme.test",
                    "Admin",
                    True,
                    True,
                    2,
                    False,
                    "hash",
                    datetime.now(UTC),
                    True,
                )
            return res

        def commit(self):
            return None

    with (
        patch.object(user_store, "_require_postgres", autospec=True),
        patch.object(user_store, "get_user_org_grants", return_value=[], autospec=True),
        patch.object(user_store, "get_postgres_connection", return_value=_FakeConn(), autospec=True),
        patch.object(user_store, "ensure_schema", autospec=True),
        patch.object(user_store, "invalidate_user_scope_cache", autospec=True),
    ):
        updated = user_store.change_user_password("u-1", "a-very-strong-unique-passphrase-2026")

    assert updated.token_version == 2
    assert any("UPDATE refresh_tokens" in s and "revoked_at = now()" in s for s in executed_sql)


def test_step1_create_admin_sets_must_change_password_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    import scripts.create_admin as create_admin

    created_kwargs: dict[str, object] = {}

    def _fake_create_user(email, password, **kwargs):
        created_kwargs.update(kwargs)
        return SimpleNamespace(id="admin-1", email=email)

    monkeypatch.setattr("sys.argv", ["create_admin.py", "--email", "a@b.test", "--password", "x" * 20])
    with (
        patch("local_rag.db.postgres.is_postgres_store_enabled", return_value=True, autospec=True),
        patch("local_rag.security.user_store.get_user_by_email", return_value=None, autospec=True),
        patch("local_rag.security.user_store.create_user", side_effect=_fake_create_user, autospec=True),
    ):
        rc = create_admin.main()
    assert rc == 0
    assert created_kwargs["must_change_password"] is True
    assert created_kwargs["is_platform_admin"] is True


# --- Step 2: Invitation & member integrity ---


def _open_inv(email: str = "existing@acme.test") -> OrgInvitation:
    return OrgInvitation(
        id="inv-1",
        org_id="acme",
        email=email,
        role="member",
        expires_at=datetime.now(UTC) + timedelta(days=7),
        accepted_at=None,
        revoked_at=None,
        invited_by="admin-1",
    )


def test_step2_existing_account_invite_requires_signin_or_password() -> None:
    existing = SimpleNamespace(
        id="u-existing",
        email="existing@acme.test",
        is_platform_admin=False,
        is_active=True,
        password_login_enabled=True,
        password_hash=hash_password("existing-secret-passphrase-123"),
    )
    with (
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=_open_inv(), autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=existing, autospec=True),
        patch("api.services.org_invitation_service.password_login_blocked_for_org", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.upsert_user_org_grant", autospec=True) as grant_mock,
    ):
        with pytest.raises(org_invitation_service.InvitationRejected) as exc_info:
            org_invitation_service.accept_invitation("t" * 24)
        assert exc_info.value.status_code == 401
        grant_mock.assert_not_called()

    # Now succeed when authenticated as that user
    with (
        patch("api.services.org_invitation_service.get_invitation_by_token", return_value=_open_inv(), autospec=True),
        patch("api.services.org_invitation_service.get_user_by_email", return_value=existing, autospec=True),
        patch("api.services.org_invitation_service.get_user_by_id", return_value=existing, autospec=True),
        patch("api.services.org_invitation_service.password_login_blocked_for_org", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.org_sso_enabled", return_value=False, autospec=True),
        patch("api.services.org_invitation_service.upsert_user_org_grant", autospec=True) as grant_mock,
        patch("api.services.org_invitation_service.mark_invitation_accepted", return_value=True, autospec=True),
    ):
        res = org_invitation_service.accept_invitation("t" * 24, authenticated_user_id="u-existing")
        assert res["org_id"] == "acme"
        grant_mock.assert_called_once_with("u-existing", "acme", "member")


def test_step2_invitation_preview_rate_limited() -> None:
    app = FastAPI()
    app.include_router(auth_invitations.router)
    client = TestClient(app)
    with (
        patch("api.routes.auth_invitations.is_postgres_store_enabled", return_value=True, autospec=True),
        patch(
            "api.routes.auth_invitations.check_rate_limit",
            return_value=SimpleNamespace(
                limited=True, unavailable=False, remaining=0, retry_after_seconds=60, backend="memory"
            ),
            autospec=True,
        ),
    ):
        resp = client.post("/api/auth/invitations/preview", json={"token": "a" * 32})
    assert resp.status_code == 429
    assert "Too many invitation requests" in resp.json()["detail"]


def test_step2_put_members_blocks_last_admin_removal_and_uninvited_direct_add() -> None:
    app = FastAPI()
    app.include_router(organizations.router)
    client = TestClient(app)
    ws = SimpleNamespace(organization_by_id=lambda oid: SimpleNamespace(id=oid, display_name="Acme"))
    org_admin_principal = SimpleNamespace(user_id="u-admin", is_platform_admin=False)
    admin_user = SimpleNamespace(id="u-admin", email="admin@acme.test", display_name="Admin")
    stranger_user = SimpleNamespace(id="u-new", email="stranger@acme.test", display_name="Stranger")

    with (
        patch("api.routes.organizations.assert_caller_may_access_org", autospec=True),
        patch("api.routes.organizations.require_org_members_admin", autospec=True),
        patch("api.routes.organizations._require_postgres_for_org_members", autospec=True),
        patch("api.routes.organizations.load_workspace", return_value=ws, autospec=True),
        patch("api.routes.organizations.get_request_principal", return_value=org_admin_principal, autospec=True),
        patch(
            "local_rag.security.user_store.list_org_members",
            return_value=[{"user_id": "u-admin", "role": "org_admin"}],
            autospec=True,
        ),
        patch("local_rag.security.user_store.get_user_by_id", side_effect=lambda uid: admin_user if uid == "u-admin" else stranger_user, autospec=True),
        patch("local_rag.db.org_invitation_store.has_accepted_invitation", return_value=False, autospec=True),
    ):
        # 1. Removing / demoting last org_admin must fail with 400
        resp_demote = client.put(
            "/api/organizations/acme/members",
            json={"members": [{"user_id": "u-admin", "role": "member"}]},
        )
        assert resp_demote.status_code == 400
        assert "last organization administrator" in resp_demote.json()["detail"]

        # 2. Directly adding uninvited user as org_admin must fail with 403
        resp_direct = client.put(
            "/api/organizations/acme/members",
            json={
                "members": [
                    {"user_id": "u-admin", "role": "org_admin"},
                    {"user_id": "u-new", "role": "member"},
                ]
            },
        )
        assert resp_direct.status_code == 403
        assert "accept an invitation" in resp_direct.json()["detail"]


# --- Step 3: Stable SSO identity (issuer + subject, azp check) ---


def test_step3_sso_resolves_by_issuer_subject_even_when_email_changed() -> None:
    linked = SimpleNamespace(user_id="u-42", org_id="acme", issuer="https://idp.example", subject="sub-999")
    user = SimpleNamespace(id="u-42", email="old@acme.test", is_active=True)
    row = SimpleNamespace(jit_enabled=False)
    with (
        patch("api.routes.auth_sso.get_user_identity_by_issuer_subject", return_value=linked, autospec=True),
        patch("api.routes.auth_sso.get_user_by_id", return_value=user, autospec=True),
        patch("api.routes.auth_sso.get_user_org_grants", return_value=[SimpleNamespace(org_id="acme")], autospec=True),
    ):
        resolved = auth_sso._resolve_sso_user(
            org_id="acme",
            row=row,
            issuer="https://idp.example",
            subject="sub-999",
            email="new-email@acme.test",
            email_verified=True,
        )
    assert resolved.id == "u-42"


def test_step3_oidc_multi_audience_requires_matching_azp() -> None:
    discovery = OidcDiscovery(
        issuer="https://idp.example",
        authorization_endpoint="https://idp.example/auth",
        token_endpoint="https://idp.example/token",
        jwks_uri="https://idp.example/jwks",
        userinfo_endpoint=None,
    )
    fake_key = SimpleNamespace(key="dummy")
    with (
        patch("local_rag.security.oidc_client.require_allowed_egress_url", autospec=True),
        patch("local_rag.security.oidc_client.jwt.PyJWKClient", autospec=True) as jwk_cls,
        patch(
            "local_rag.security.oidc_client.jwt.decode",
            return_value={
                "iss": "https://idp.example",
                "sub": "s1",
                "aud": ["client-a", "client-b"],
                "azp": "client-b",
                "nonce": "n1",
                "exp": 9999999999,
            },
            autospec=True,
        ),
    ):
        jwk_cls.return_value.get_signing_key_from_jwt.return_value = fake_key
        with pytest.raises(ValueError, match="azp"):
            verify_oidc_id_token("tok", discovery=discovery, client_id="client-a", nonce="n1")


# --- Step 4: SSO & social hardening ---


def test_step4_sso_and_social_exchange_tokens_are_single_use(jwt_env: None) -> None:
    sso_app = FastAPI()
    sso_app.include_router(auth_sso.router)
    sso_client = TestClient(sso_app)
    token = create_sso_exchange_token(user_id="u-1", org_id="acme")
    user = SimpleNamespace(id="u-1", is_active=True)

    with (
        patch("api.routes.auth_sso._ensure_identity_ready", autospec=True),
        patch("api.routes.auth_sso.get_user_by_id", return_value=user, autospec=True),
        patch("api.routes.auth_sso.get_user_org_grants", return_value=[SimpleNamespace(org_id="acme")], autospec=True),
        patch("api.services.login_mfa.require_login_mfa", autospec=True),
        patch("api.routes.auth_sso.consume_exchange_token_jti", side_effect=[True, False], autospec=True),
        patch("api.routes.auth_sso._issue_token_pair", return_value={"access_token": "a", "refresh_token": "r", "token_type": "bearer", "expires_in": 900}, autospec=True),
    ):
        r1 = sso_client.post("/api/auth/sso/exchange", json={"exchange_token": token})
        r2 = sso_client.post("/api/auth/sso/exchange", json={"exchange_token": token})
    assert r1.status_code == 200
    assert r2.status_code == 401
    assert "already been used" in str(r2.json()["detail"])

    soc_app = FastAPI()
    soc_app.include_router(auth_social.router)
    soc_client = TestClient(soc_app)
    stoken = create_social_exchange_token(user_id="u-1")
    with (
        patch("api.routes.auth_social._ensure_identity_ready", autospec=True),
        patch("api.routes.auth_social.get_user_by_id", return_value=user, autospec=True),
        patch("api.services.login_mfa.require_login_mfa", autospec=True),
        patch("api.routes.auth_social.consume_exchange_token_jti", side_effect=[True, False], autospec=True),
        patch("api.routes.auth_social._issue_token_pair", return_value={"access_token": "a", "refresh_token": "r", "token_type": "bearer", "expires_in": 900}, autospec=True),
    ):
        s1 = soc_client.post("/api/auth/social/exchange", json={"exchange_token": stoken})
        s2 = soc_client.post("/api/auth/social/exchange", json={"exchange_token": stoken})
    assert s1.status_code == 200
    assert s2.status_code == 401


def test_step4_saml_pinned_metadata_and_rollover_and_wrapping_guards() -> None:
    # Pinned metadata works without calling live fetch_saml_metadata
    row = OrgSsoConfigRow(
        org_id="acme",
        provider="saml",
        discovery_url=None,
        client_id=None,
        client_secret_enc=None,
        saml_metadata_url="https://down-idp.example/metadata",
        saml_entity_id=None,
        enabled=True,
        force_sso=False,
        created_at=None,
        updated_at=None,
        pinned_idp_entity_id="https://idp.example",
        pinned_idp_sso_url="https://idp.example/sso",
        pinned_idp_certs_json='["CERT_NEW"]',
        pinned_idp_prev_certs_json='["CERT_OLD"]',
    )
    with patch("local_rag.security.saml_client.fetch_saml_metadata", side_effect=RuntimeError("metadata down"), autospec=True):
        meta, certs = _resolve_saml_metadata(row)
    assert meta.entity_id == "https://idp.example"
    assert certs == ["CERT_NEW", "CERT_OLD"]

    # EncryptedAssertion is clearly rejected
    enc_xml = ET.fromstring(
        '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" Destination="https://sp/acs" InResponseTo="_r1">'
        "<saml:EncryptedAssertion/></samlp:Response>"
    )
    with pytest.raises(ValueError, match="Encrypted SAML assertions are not supported"):
        validate_saml_assertion(
            enc_xml, idp_entity_id="https://idp", sp_entity_id="https://sp", acs_url="https://sp/acs", request_id="_r1"
        )

    # Signature wrapping: two Assertion elements in Response rejected
    wrapped_xml = ET.fromstring(
        '<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" Destination="https://sp/acs" InResponseTo="_r1">'
        '<saml:Assertion ID="a1"/><saml:Assertion ID="a2"/></samlp:Response>'
    )
    with pytest.raises(ValueError, match="exactly one direct Assertion"):
        validate_saml_assertion(
            wrapped_xml, idp_entity_id="https://idp", sp_entity_id="https://sp", acs_url="https://sp/acs", request_id="_r1"
        )


def test_step4_microsoft_email_verified_requires_edov_or_pinned_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MICROSOFT_OAUTH_TENANT", raising=False)
    monkeypatch.delenv("SOCIAL_MICROSOFT_TENANT", raising=False)
    assert _claim_email_verified({"email": "a@b.com", "tid": "tenant-1"}, provider="microsoft") is False
    assert _claim_email_verified({"email": "a@b.com", "xms_edov": 1}, provider="microsoft") is True
    monkeypatch.setenv("MICROSOFT_OAUTH_TENANT", "tenant-1")
    assert _claim_email_verified({"email": "a@b.com", "tid": "tenant-1"}, provider="microsoft") is True
    assert _claim_email_verified({"email": "a@b.com", "tid": "other-tenant"}, provider="microsoft") is False


def test_step4_egress_rejects_private_ip_before_request() -> None:
    with pytest.raises(ValueError):
        validate_and_resolve_egress_url("https://10.0.0.1/metadata")


# --- Step 5: Password & MFA policy ---


def test_step5_password_policy_15_char_blocklist_no_composition_and_admin_mfa() -> None:
    assert DEFAULT_PASSWORD_MIN_LENGTH == 15
    default_policy = OrgSecurityConfigRow(org_id="acme")
    # 14 chars rejected for single-factor
    with pytest.raises(ValueError, match="at least 15 characters"):
        validate_password_against_policy("shortpass12345", default_policy)
    # 15 chars lowercase passphrase accepted (no composition rules by default)
    validate_password_against_policy("purple-giraffe-river-stone", default_policy)
    # Common password rejected
    assert is_common_password("password1234567") is True
    with pytest.raises(ValueError, match="too common"):
        validate_password_against_policy("password1234567", default_policy)
    # 8 chars allowed when MFA is required
    mfa_policy = OrgSecurityConfigRow(org_id="acme", mfa_required=True)
    validate_password_against_policy("zebra-9k", mfa_policy)
    # Periodic expiry off by default
    assert default_policy.password_max_age_days is None

    # Platform admin MFA is required (exemption closed)
    admin_user = SimpleNamespace(id="admin-1", is_platform_admin=True)
    assert mfa_required_for_user(admin_user) is True
    with patch("local_rag.security.auth_policy.is_user_mfa_verified", return_value=False, autospec=True):
        assert mfa_enrollment_required(admin_user) is True

    # Existing short password flagged for change rather than silently locked out
    normal_user = SimpleNamespace(id="u-2", is_platform_admin=False)
    with patch("local_rag.security.auth_policy.get_user_org_grants", return_value=[], autospec=True):
        assert password_below_policy_minimum("oldpass123", normal_user) is True
        assert password_below_policy_minimum("long-enough-passphrase-here", normal_user) is False


def test_step5_totp_replay_rejected_and_recovery_codes_generated() -> None:
    secret = generate_totp_secret()
    now_unix = 1_700_000_010
    code = totp_code(secret, when=now_unix)
    step = verify_totp_code_with_step(secret, code, now_unix=now_unix)
    assert step is not None
    # Replay at same step rejected
    assert verify_totp_code_with_step(secret, code, last_accepted_step=step, now_unix=now_unix) is None
    # Recovery codes format
    codes = generate_recovery_codes(8)
    assert len(codes) == 8
    assert len(set(codes)) == 8
    assert all(len(c) == 14 and c[4] == "-" and c[9] == "-" for c in codes)


# --- Step 6: SSO administration & JIT rules ---


def test_step6_force_sso_requires_test_login_and_jit_requires_domains() -> None:
    untested = OrgSsoConfigRow(
        org_id="acme",
        provider="oidc",
        discovery_url="https://idp.example/.well-known/openid-configuration",
        client_id="cid",
        client_secret_enc="enc",
        saml_metadata_url=None,
        saml_entity_id=None,
        enabled=True,
        force_sso=False,
        created_at=None,
        updated_at=None,
        last_test_succeeded_at=None,
    )
    with (
        patch("api.services.org_sso_config_service.ensure_organization", autospec=True),
        patch("api.services.org_sso_config_service.get_org_sso_config", return_value=untested, autospec=True),
    ):
        with pytest.raises(ValueError, match="successful SSO test"):
            org_sso_config_service.put_org_sso("acme", force_sso=True)
        with pytest.raises(ValueError, match="allowed domain"):
            org_sso_config_service.put_org_sso("acme", jit_enabled=True, jit_allowed_domains=[])


def test_step6_jit_rejects_outside_domain_and_provisions_inside_domain() -> None:
    row = SimpleNamespace(jit_enabled=True, jit_allowed_domains_json='["acme.com"]', jit_default_role="member")
    with (
        patch("api.routes.auth_sso.get_user_identity_by_issuer_subject", return_value=None, autospec=True),
        patch("api.routes.auth_sso.get_user_by_email", return_value=None, autospec=True),
    ):
        with pytest.raises(ValueError, match="not allowed for just-in-time"):
            auth_sso._resolve_sso_user(
                org_id="acme",
                row=row,
                issuer="https://idp",
                subject="sub-1",
                email="outsider@evil.com",
                email_verified=True,
            )

    created = SimpleNamespace(id="u-jit", email="alice@acme.com", is_active=True)
    with (
        patch("api.routes.auth_sso.get_user_identity_by_issuer_subject", return_value=None, autospec=True),
        patch("api.routes.auth_sso.get_user_by_email", return_value=None, autospec=True),
        patch("api.routes.auth_sso.create_user_without_password", return_value=created, autospec=True) as create_mock,
        patch("api.routes.auth_sso.link_user_identity", autospec=True) as link_mock,
    ):
        user = auth_sso._resolve_sso_user(
            org_id="acme",
            row=row,
            issuer="https://idp",
            subject="sub-2",
            email="alice@acme.com",
            email_verified=True,
        )
    assert user.id == "u-jit"
    create_mock.assert_called_once()
    link_mock.assert_called_once()


# --- Step 7: Trial unified check ---


def test_step7_unified_trial_principal_check() -> None:
    trial_user = SimpleNamespace(
        email="trial-" + ("a" * 32) + "@trial.invalid",
        password_login_enabled=False,
    )
    non_trial = SimpleNamespace(
        email="trial-" + ("a" * 32) + "@trial.invalid",
        password_login_enabled=True,
    )
    assert is_trial_principal(trial_user) is True
    assert is_trial_principal(non_trial) is False


# --- Step 8: Bulk CSV invitations & housekeeping ---


def test_step8_bulk_csv_invitations_per_row_results() -> None:
    ws = SimpleNamespace(organization_by_id=lambda oid: SimpleNamespace(id=oid, display_name="Acme"))
    csv_text = "email,role\nalice@acme.test,member\nalice@acme.test,member\nnot-an-email,member\nbob@acme.test,org_admin\n"

    def _fake_create(oid, *, email, role, invited_by):
        return {
            "org_id": oid,
            "invitation": {"id": f"inv-{email}", "email": email, "role": role},
            "accept_url": f"https://ui/invite/accept#token=tok-{email}",
            "email_sent": False,
        }

    with (
        patch("api.services.org_invitation_service.load_workspace", return_value=ws, autospec=True),
        patch("api.services.org_invitation_service.create_org_invitation", side_effect=_fake_create, autospec=True),
    ):
        res = org_invitation_service.bulk_create_org_invitations(
            "acme", csv_text=csv_text, invited_by="admin-1"
        )
    assert res["total"] == 4
    assert res["created"] == 2
    assert res["failed"] == 2
    statuses = [r["status"] for r in res["results"]]
    assert statuses == ["invited", "duplicate", "invalid", "invited"]


def test_step8_identity_housekeeping_runs_all_purges() -> None:
    with (
        patch("local_rag.security.identity_housekeeping.purge_expired_invitations", return_value=3, autospec=True),
        patch(
            "local_rag.security.identity_housekeeping.purge_stale_sso_attempts",
            return_value={"sso_attempts": 2, "saml_assertions": 4},
            autospec=True,
        ),
        patch("local_rag.security.identity_housekeeping.purge_stale_social_attempts", return_value=1, autospec=True),
        patch("local_rag.security.identity_housekeeping.purge_consumed_exchange_tokens", return_value=5, autospec=True),
        patch("local_rag.security.identity_housekeeping.purge_expired_trial_users", return_value=2, autospec=True),
    ):
        summary = run_identity_housekeeping()
    assert summary == {
        "invitations": 3,
        "sso_attempts": 2,
        "saml_assertions": 4,
        "social_attempts": 1,
        "exchange_tokens": 5,
        "trial_users": 2,
    }


# --- Step 9: JWT algorithm allowlist & Redis revocation readiness ---


def test_step9_jwt_algorithm_allowlist_refuses_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "s" * 64)
    monkeypatch.setenv("JWT_ALGORITHM", "none")
    with pytest.raises(ValueError, match="Unsupported JWT_ALGORITHM"):
        create_access_token("u-1", token_version=1, is_platform_admin=False)

    monkeypatch.setenv("JWT_ALGORITHM", "RS256")
    with pytest.raises(ValueError, match="Unsupported JWT_ALGORITHM"):
        create_access_token("u-1", token_version=1, is_platform_admin=False)

    monkeypatch.setenv("JWT_ALGORITHM", "HS512")
    tok, jti = create_access_token("u-1", token_version=1, is_platform_admin=False)
    assert tok and jti


def test_step9_redis_revocation_readiness(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("SMARTD_REQUIRE_REDIS_REVOCATION", "1")
    with pytest.raises(RuntimeError, match="REDIS_URL is required"):
        check_production_revocation_readiness()

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    assert check_production_revocation_readiness() is True
