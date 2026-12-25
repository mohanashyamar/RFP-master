"""Types for per-organization SSO configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

SSO_PROVIDER_OIDC = "oidc"
SSO_PROVIDER_SAML = "saml"
SUPPORTED_SSO_PROVIDERS = frozenset({SSO_PROVIDER_OIDC, SSO_PROVIDER_SAML})

SSO_PROVIDER_PRESETS: dict[str, dict[str, str]] = {
    "entra_id": {
        "label": "Microsoft Entra ID (Azure AD)",
        "provider": SSO_PROVIDER_OIDC,
        "discovery_url_template": "https://login.microsoftonline.com/{tenant_id}/v2.0/.well-known/openid-configuration",
        "docs_hint": "Replace {tenant_id} with your Entra directory (tenant) ID.",
    },
    "google_workspace": {
        "label": "Google Workspace",
        "provider": SSO_PROVIDER_OIDC,
        "discovery_url_template": "https://accounts.google.com/.well-known/openid-configuration",
        "docs_hint": "Create an OAuth 2.0 Web Client in Google Cloud Console and restrict to your Workspace domain.",
    },
    "aws_iam_identity_center": {
        "label": "AWS IAM Identity Center",
        "provider": SSO_PROVIDER_SAML,
        "saml_metadata_url_template": "https://portal.sso.{region}.amazonaws.com/saml/metadata/{application_id}",
        "docs_hint": "Copy the IAM Identity Center SAML metadata URL from your custom SAML 2.0 application.",
    },
}


@dataclass(frozen=True)
class OrgSsoConfigRow:
    org_id: str
    provider: str
    discovery_url: str | None
    client_id: str | None
    client_secret_enc: str | None
    saml_metadata_url: str | None
    saml_entity_id: str | None
    enabled: bool
    force_sso: bool
    created_at: datetime | None
    updated_at: datetime | None
    provider_preset: str | None = None
    pinned_idp_entity_id: str | None = None
    pinned_idp_sso_url: str | None = None
    pinned_idp_certs_json: str | None = None
    pinned_idp_prev_certs_json: str | None = None
    metadata_pinned_at: datetime | None = None
    metadata_refreshed_at: datetime | None = None
    cert_change_alert: str | None = None
    last_test_succeeded_at: datetime | None = None
    last_test_user_id: str | None = None
    jit_enabled: bool = False
    jit_allowed_domains_json: str | None = None
    jit_default_role: str = "member"
