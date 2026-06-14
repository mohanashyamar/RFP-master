"""Org SSO policy and OIDC helper tests."""

from __future__ import annotations

import pytest

from local_rag.db.org_sso_config_types import OrgSsoConfigRow, SSO_PROVIDER_OIDC
from local_rag.security.oidc_client import create_sso_state_token, parse_sso_state_token
from local_rag.security.sso_policy import org_force_sso, org_sso_enabled, password_login_blocked_for_org


def test_sso_state_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "t" * 32)
    token = create_sso_state_token(org_id="acme", nonce="abc")
    org_id, nonce = parse_sso_state_token(token)
    assert org_id == "acme"
    assert nonce == "abc"


def test_org_sso_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgSsoConfigRow(
        org_id="acme",
        provider=SSO_PROVIDER_OIDC,
        discovery_url="https://idp.example.com",
        client_id="client",
        client_secret_enc="enc",
        saml_metadata_url=None,
        saml_entity_id=None,
        enabled=True,
        force_sso=False,
        created_at=None,
        updated_at=None,
    )
    monkeypatch.setattr("local_rag.security.sso_policy.get_org_sso_config", lambda org_id: row)
    assert org_sso_enabled("acme") is True
    assert org_force_sso("acme") is False
    assert password_login_blocked_for_org("acme") is False


def test_org_force_sso(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgSsoConfigRow(
        org_id="acme",
        provider=SSO_PROVIDER_OIDC,
        discovery_url="https://idp.example.com",
        client_id="client",
        client_secret_enc="enc",
        saml_metadata_url=None,
        saml_entity_id=None,
        enabled=True,
        force_sso=True,
        created_at=None,
        updated_at=None,
    )
    monkeypatch.setattr("local_rag.security.sso_policy.get_org_sso_config", lambda org_id: row)
    assert password_login_blocked_for_org("acme") is True
