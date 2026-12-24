"""SAML SSO client tests."""

from __future__ import annotations

import pytest

from local_rag.db.org_sso_config_types import OrgSsoConfigRow, SSO_PROVIDER_SAML
from local_rag.security.saml_client import (
    build_saml_authorization_url,
    create_saml_state_token,
    fetch_saml_metadata,
    sp_entity_id,
)
from local_rag.security.sso_policy import org_sso_enabled


METADATA_XML = """<?xml version="1.0"?>
<EntityDescriptor xmlns="urn:oasis:names:tc:SAML:2.0:metadata"
  entityID="https://idp.example.com/metadata">
  <IDPSSODescriptor protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">
    <KeyDescriptor use="signing">
      <KeyInfo xmlns="http://www.w3.org/2000/09/xmldsig#">
        <X509Data>
          <X509Certificate>QUJD</X509Certificate>
        </X509Data>
      </KeyInfo>
    </KeyDescriptor>
    <SingleSignOnService
      Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
      Location="https://idp.example.com/sso"/>
  </IDPSSODescriptor>
</EntityDescriptor>
"""


def test_fetch_saml_metadata_parses_sso_url(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Response:
        text = METADATA_XML

        def raise_for_status(self) -> None:
            return None

    class _Client:
        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def get(self, url: str):
            return _Response()

    monkeypatch.setattr("local_rag.security.saml_client.httpx.Client", lambda **kwargs: _Client())
    monkeypatch.setattr("local_rag.security.saml_client.require_allowed_egress_url", lambda url: None)
    metadata = fetch_saml_metadata("https://idp.example.com/metadata.xml")
    assert metadata.entity_id == "https://idp.example.com/metadata"
    assert metadata.sso_url == "https://idp.example.com/sso"


def test_build_saml_authorization_url(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.security.saml_client import SamlIdpMetadata

    monkeypatch.setenv("JWT_SECRET_KEY", "t" * 32)
    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "https://api.example.com")
    monkeypatch.setattr(
        "local_rag.security.saml_client.fetch_saml_metadata",
        lambda url: SamlIdpMetadata(
            entity_id="idp",
            sso_url="https://idp.example.com/sso",
            certificate_pem=None,
        ),
    )
    row = OrgSsoConfigRow(
        org_id="acme",
        provider=SSO_PROVIDER_SAML,
        discovery_url=None,
        client_id=None,
        client_secret_enc=None,
        saml_metadata_url="https://idp.example.com/metadata.xml",
        saml_entity_id=None,
        enabled=True,
        force_sso=False,
        created_at=None,
        updated_at=None,
    )
    state = create_saml_state_token(org_id="acme")
    url, request_id = build_saml_authorization_url(row, state=state)
    assert url.startswith("https://idp.example.com/sso?")
    assert "SAMLRequest=" in url
    assert "RelayState=" in url
    assert request_id.startswith("_")


def test_org_sso_enabled_for_saml(monkeypatch: pytest.MonkeyPatch) -> None:
    row = OrgSsoConfigRow(
        org_id="acme",
        provider=SSO_PROVIDER_SAML,
        discovery_url=None,
        client_id=None,
        client_secret_enc=None,
        saml_metadata_url="https://idp.example.com/metadata.xml",
        saml_entity_id=None,
        enabled=True,
        force_sso=False,
        created_at=None,
        updated_at=None,
    )
    monkeypatch.setattr("local_rag.security.sso_policy.get_org_sso_config", lambda org_id: row)
    assert org_sso_enabled("acme") is True


def test_sp_entity_id_defaults_to_api_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "https://api.example.com")
    row = OrgSsoConfigRow(
        org_id="acme",
        provider=SSO_PROVIDER_SAML,
        discovery_url=None,
        client_id=None,
        client_secret_enc=None,
        saml_metadata_url="https://idp.example.com/metadata.xml",
        saml_entity_id=None,
        enabled=True,
        force_sso=False,
        created_at=None,
        updated_at=None,
    )
    assert sp_entity_id(row) == "https://api.example.com/api/auth/sso/acme/metadata"
