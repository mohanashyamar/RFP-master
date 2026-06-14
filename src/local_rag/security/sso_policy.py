"""SSO policy helpers."""

from __future__ import annotations

from local_rag.db.org_sso_config_store import get_org_sso_config
from local_rag.db.org_sso_config_types import SSO_PROVIDER_OIDC, SSO_PROVIDER_SAML


def _sso_config_ready(row) -> bool:
    if row is None or not row.enabled:
        return False
    if row.provider == SSO_PROVIDER_OIDC:
        return bool((row.discovery_url or "").strip() and (row.client_id or "").strip())
    if row.provider == SSO_PROVIDER_SAML:
        return bool((row.saml_metadata_url or "").strip())
    return False


def org_sso_enabled(org_id: str) -> bool:
    return _sso_config_ready(get_org_sso_config(org_id))


def org_force_sso(org_id: str) -> bool:
    row = get_org_sso_config(org_id)
    return bool(row and row.enabled and row.force_sso and _sso_config_ready(row))


def password_login_blocked_for_org(org_id: str) -> bool:
    return org_force_sso(org_id)
