"""Business logic for org SSO configuration."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_config_patch import patch_optional
from local_rag.db.org_sso_config_store import (
    delete_org_sso_config,
    effective_org_sso_payload,
    get_org_sso_config,
    upsert_org_sso_config,
)
from local_rag.db.org_sso_config_types import SSO_PROVIDER_OIDC, SSO_PROVIDER_SAML, SUPPORTED_SSO_PROVIDERS
from local_rag.db.organization_store import ensure_organization
from local_rag.security.oidc_client import test_oidc_config
from local_rag.security.saml_client import test_saml_config


def get_org_sso(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return effective_org_sso_payload(org_id)


def _assert_sso_enable_requirements(
    *,
    enabled: bool | None,
    provider_value: str,
    discovery_url: str | None,
    saml_metadata_url: str | None,
    existing,
) -> None:
    if not enabled:
        return
    if provider_value == SSO_PROVIDER_OIDC:
        if not (discovery_url or "").strip() and not existing:
            raise ValueError("discovery_url is required to enable OIDC SSO.")
        return
    if provider_value == SSO_PROVIDER_SAML:
        meta = patch_optional(saml_metadata_url, existing, "saml_metadata_url") or ""
        if not str(meta).strip():
            raise ValueError("saml_metadata_url is required to enable SAML SSO.")


def put_org_sso(
    org_id: str,
    *,
    provider: str | None = None,
    discovery_url: str | None = None,
    client_id: str | None = None,
    client_secret: str | None = None,
    clear_client_secret: bool = False,
    saml_metadata_url: str | None = None,
    saml_entity_id: str | None = None,
    enabled: bool | None = None,
    force_sso: bool | None = None,
) -> dict[str, Any]:
    ensure_organization(org_id)
    provider_value = (provider or SSO_PROVIDER_OIDC).strip().lower()
    if provider_value not in SUPPORTED_SSO_PROVIDERS:
        raise ValueError(f"Unsupported provider: {provider}")
    _assert_sso_enable_requirements(
        enabled=enabled,
        provider_value=provider_value,
        discovery_url=discovery_url,
        saml_metadata_url=saml_metadata_url,
        existing=get_org_sso_config(org_id),
    )
    upsert_org_sso_config(
        org_id,
        provider=provider_value,
        discovery_url=discovery_url,
        client_id=client_id,
        client_secret_plain=client_secret,
        clear_client_secret=clear_client_secret,
        saml_metadata_url=saml_metadata_url,
        saml_entity_id=saml_entity_id,
        enabled=enabled,
        force_sso=force_sso,
    )
    return get_org_sso(org_id)


def delete_org_sso(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_sso_config(org_id)
    return get_org_sso(org_id)


def test_org_sso(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    row = get_org_sso_config(org_id)
    if row is None or not row.enabled:
        raise ValueError("Enable SSO before testing.")
    if row.provider == SSO_PROVIDER_OIDC:
        return test_oidc_config(row)
    if row.provider == SSO_PROVIDER_SAML:
        return test_saml_config(row)
    raise ValueError(f"Unsupported SSO provider: {row.provider}")
