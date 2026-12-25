"""Business logic for org SSO configuration."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_config_patch import patch_optional
from local_rag.db.org_sso_config_store import (
    delete_org_sso_config,
    effective_org_sso_payload,
    get_org_sso_config,
    normalize_jit_domains,
    parse_json_str_list,
    record_sso_test_success,
    upsert_org_sso_config,
)
from local_rag.db.org_sso_config_types import (
    SSO_PROVIDER_OIDC,
    SSO_PROVIDER_PRESETS,
    SSO_PROVIDER_SAML,
    SUPPORTED_SSO_PROVIDERS,
)
from local_rag.db.organization_store import ensure_organization
from local_rag.db.user_identity_store import list_org_linked_user_ids
from local_rag.security.oidc_client import test_oidc_config
from local_rag.security.org_roles import USER_ORG_ROLE_ADMIN
from local_rag.security.saml_client import pin_saml_metadata, test_saml_config
from local_rag.security.user_store import list_org_members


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


def _assert_force_sso_requirements(org_id: str, existing) -> None:
    if existing is None or not existing.enabled:
        raise ValueError("Enable and test SSO before turning on Force SSO.")
    if getattr(existing, "last_test_succeeded_at", None) is None:
        raise ValueError("Run a successful SSO test before enabling Force SSO.")
    members = list_org_members(org_id)
    org_admins = [m for m in members if str(m.get("role") or "") == USER_ORG_ROLE_ADMIN]
    if not org_admins:
        raise ValueError("At least one organization administrator must exist before enabling Force SSO.")
    linked_ids = list_org_linked_user_ids(org_id)
    if linked_ids:
        admin_ids = {str(m.get("user_id") or "") for m in org_admins}
        if not (admin_ids & linked_ids):
            raise ValueError(
                "At least one organization administrator must have a verified SSO identity before enabling Force SSO."
            )


def put_org_sso(
    org_id: str,
    *,
    provider: str | None = None,
    provider_preset: str | None = None,
    discovery_url: str | None = None,
    client_id: str | None = None,
    client_secret: str | None = None,
    clear_client_secret: bool = False,
    saml_metadata_url: str | None = None,
    saml_entity_id: str | None = None,
    enabled: bool | None = None,
    force_sso: bool | None = None,
    jit_enabled: bool | None = None,
    jit_allowed_domains: list[str] | None = None,
    jit_default_role: str | None = None,
) -> dict[str, Any]:
    ensure_organization(org_id)
    existing = get_org_sso_config(org_id)
    preset_key = (provider_preset or "").strip().lower() or None
    if preset_key is not None:
        if preset_key not in SSO_PROVIDER_PRESETS:
            raise ValueError(f"Unsupported SSO provider preset: {provider_preset}")
        if not provider:
            provider = SSO_PROVIDER_PRESETS[preset_key]["provider"]
    provider_value = (provider or (existing.provider if existing else SSO_PROVIDER_OIDC)).strip().lower()
    if provider_value not in SUPPORTED_SSO_PROVIDERS:
        raise ValueError(f"Unsupported provider: {provider}")
    _assert_sso_enable_requirements(
        enabled=enabled,
        provider_value=provider_value,
        discovery_url=discovery_url,
        saml_metadata_url=saml_metadata_url,
        existing=existing,
    )
    if force_sso is True:
        _assert_force_sso_requirements(org_id, existing)
    effective_jit = jit_enabled if jit_enabled is not None else (existing.jit_enabled if existing else False)
    effective_domains = (
        normalize_jit_domains(jit_allowed_domains)
        if jit_allowed_domains is not None
        else parse_json_str_list(existing.jit_allowed_domains_json if existing else None)
    )
    if effective_jit and not effective_domains:
        raise ValueError("At least one verified allowed domain is required to enable just-in-time provisioning.")
    upsert_org_sso_config(
        org_id,
        provider=provider_value,
        provider_preset=preset_key,
        discovery_url=discovery_url,
        client_id=client_id,
        client_secret_plain=client_secret,
        clear_client_secret=clear_client_secret,
        saml_metadata_url=saml_metadata_url,
        saml_entity_id=saml_entity_id,
        enabled=enabled,
        force_sso=force_sso,
        jit_enabled=jit_enabled,
        jit_allowed_domains=jit_allowed_domains,
        jit_default_role=jit_default_role,
    )
    return get_org_sso(org_id)


def delete_org_sso(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_sso_config(org_id)
    return get_org_sso(org_id)


def test_org_sso(org_id: str, *, actor_user_id: str | None = None) -> dict[str, Any]:
    ensure_organization(org_id)
    row = get_org_sso_config(org_id)
    if row is None or not row.enabled:
        raise ValueError("Enable SSO before testing.")
    if row.provider == SSO_PROVIDER_OIDC:
        result = test_oidc_config(row)
        record_sso_test_success(org_id, actor_user_id=actor_user_id)
        return result
    if row.provider == SSO_PROVIDER_SAML:
        result = test_saml_config(row)
        record_sso_test_success(org_id, actor_user_id=actor_user_id)
        return result
    raise ValueError(f"Unsupported SSO provider: {row.provider}")


def refresh_org_saml_metadata(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    row = get_org_sso_config(org_id)
    if row is None or row.provider != SSO_PROVIDER_SAML:
        raise ValueError("SAML SSO is not configured for this organization.")
    return pin_saml_metadata(row)
