"""MCP tools for org security policy and SSO configuration."""

from __future__ import annotations

import threading
from typing import Any

from api.services import org_security_config_service as security_svc
from api.services import org_sso_config_service as sso_svc
from services.mcp_gateway.rbac import assert_mcp_org_admin, assert_mcp_org_reader
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, require_postgres, resolve_org


def _opt_str(raw: str) -> str | None:
    return raw if (raw or "").strip() else None


def _opt_bool(raw: str) -> bool | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    if value in {"1", "true", "yes"}:
        return True
    if value in {"0", "false", "no"}:
        return False
    return None


def _opt_int(raw: int) -> int | None:
    return raw if raw > 0 else None


def _sso_opt_bool(raw: str) -> bool | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    return value in {"1", "true", "yes"}


def _get_org_security_policy_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_reader(oid):
        return deny
    if msg := require_postgres():
        return msg
    payload = security_svc.get_org_security(oid)
    mcp_audit("mcp_get_org_security", oid)
    return format_json(payload)


def _set_org_security_policy_impl(
    startup_done: threading.Event,
    org_id: str = "",
    password_min_length: int = 0,
    password_require_numbers: str = "",
    password_require_uppercase: str = "",
    password_require_special: str = "",
    password_max_age_days: int = 0,
    mfa_required: str = "",
    session_timeout_minutes: int = 0,
    reset_to_platform_defaults: bool = False,
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = security_svc.patch_org_security(
            oid,
            password_min_length=_opt_int(password_min_length),
            password_require_numbers=_opt_bool(password_require_numbers),
            password_require_uppercase=_opt_bool(password_require_uppercase),
            password_require_special=_opt_bool(password_require_special),
            password_max_age_days=_opt_int(password_max_age_days),
            mfa_required=_opt_bool(mfa_required),
            session_timeout_minutes=_opt_int(session_timeout_minutes),
            reset_to_platform_defaults=reset_to_platform_defaults,
        )
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_set_org_security", oid)
    return format_json(payload)


def _get_org_sso_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_reader(oid):
        return deny
    if msg := require_postgres():
        return msg
    payload = sso_svc.get_org_sso(oid)
    mcp_audit("mcp_get_org_sso", oid)
    return format_json(payload)


def _configure_org_sso_impl(
    startup_done: threading.Event,
    org_id: str = "",
    provider: str = "",
    discovery_url: str = "",
    client_id: str = "",
    client_secret: str = "",
    clear_client_secret: bool = False,
    saml_metadata_url: str = "",
    saml_entity_id: str = "",
    enabled: str = "",
    force_sso: str = "",
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = sso_svc.put_org_sso(
            oid,
            provider=_opt_str(provider),
            discovery_url=_opt_str(discovery_url),
            client_id=_opt_str(client_id),
            client_secret=_opt_str(client_secret),
            clear_client_secret=clear_client_secret,
            saml_metadata_url=_opt_str(saml_metadata_url),
            saml_entity_id=_opt_str(saml_entity_id),
            enabled=_sso_opt_bool(enabled),
            force_sso=_sso_opt_bool(force_sso),
        )
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_configure_org_sso", oid)
    return format_json(payload)


def _delete_org_sso_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    payload = sso_svc.delete_org_sso(oid)
    mcp_audit("mcp_delete_org_sso", oid)
    return format_json(payload)


def _test_org_sso_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = sso_svc.test_org_sso(oid)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_test_org_sso", oid)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def get_org_security_policy(org_id: str = "") -> str:
        """Get effective security policy for an organization."""
        return _get_org_security_policy_impl(startup_done, org_id)

    @mcp.tool()
    def set_org_security_policy(
        org_id: str = "",
        password_min_length: int = 0,
        password_require_numbers: str = "",
        password_require_uppercase: str = "",
        password_require_special: str = "",
        password_max_age_days: int = 0,
        mfa_required: str = "",
        session_timeout_minutes: int = 0,
        reset_to_platform_defaults: bool = False,
    ) -> str:
        """Patch org security policy (org admin). Use empty strings to leave fields unchanged."""
        return _set_org_security_policy_impl(
            startup_done,
            org_id,
            password_min_length,
            password_require_numbers,
            password_require_uppercase,
            password_require_special,
            password_max_age_days,
            mfa_required,
            session_timeout_minutes,
            reset_to_platform_defaults,
        )

    @mcp.tool()
    def get_org_sso(org_id: str = "") -> str:
        """Get SSO configuration for an organization (secrets redacted)."""
        return _get_org_sso_impl(startup_done, org_id)

    @mcp.tool()
    def configure_org_sso(
        org_id: str = "",
        provider: str = "",
        discovery_url: str = "",
        client_id: str = "",
        client_secret: str = "",
        clear_client_secret: bool = False,
        saml_metadata_url: str = "",
        saml_entity_id: str = "",
        enabled: str = "",
        force_sso: str = "",
    ) -> str:
        """Create or update org SSO settings (org admin). Empty strings leave fields unchanged."""
        return _configure_org_sso_impl(
            startup_done,
            org_id,
            provider,
            discovery_url,
            client_id,
            client_secret,
            clear_client_secret,
            saml_metadata_url,
            saml_entity_id,
            enabled,
            force_sso,
        )

    @mcp.tool()
    def delete_org_sso(org_id: str = "") -> str:
        """Remove org SSO configuration (org admin)."""
        return _delete_org_sso_impl(startup_done, org_id)

    @mcp.tool()
    def test_org_sso(org_id: str = "") -> str:
        """Test org SSO provider connectivity (org admin)."""
        return _test_org_sso_impl(startup_done, org_id)
