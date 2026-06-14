"""Types for per-organization SSO configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

SSO_PROVIDER_OIDC = "oidc"
SSO_PROVIDER_SAML = "saml"
SUPPORTED_SSO_PROVIDERS = frozenset({SSO_PROVIDER_OIDC, SSO_PROVIDER_SAML})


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
