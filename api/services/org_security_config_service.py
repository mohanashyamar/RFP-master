"""Business logic for org security configuration."""

from __future__ import annotations

from typing import Any

from local_rag.db.org_security_config_store import delete_org_security_config, upsert_org_security_config
from local_rag.db.organization_store import ensure_organization
from local_rag.security.org_security_policy import effective_org_security_payload


def get_org_security(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    return effective_org_security_payload(org_id)


def patch_org_security(
    org_id: str,
    *,
    password_min_length: int | None = None,
    password_require_numbers: bool | None = None,
    password_require_uppercase: bool | None = None,
    password_require_special: bool | None = None,
    password_max_age_days: int | None = None,
    clear_password_max_age_days: bool = False,
    mfa_required: bool | None = None,
    session_timeout_minutes: int | None = None,
    reset_to_platform_defaults: bool = False,
) -> dict[str, Any]:
    ensure_organization(org_id)
    if reset_to_platform_defaults:
        delete_org_security_config(org_id)
        return get_org_security(org_id)
    upsert_org_security_config(
        org_id,
        password_min_length=password_min_length,
        password_require_numbers=password_require_numbers,
        password_require_uppercase=password_require_uppercase,
        password_require_special=password_require_special,
        password_max_age_days=password_max_age_days,
        clear_password_max_age_days=clear_password_max_age_days,
        mfa_required=mfa_required,
        session_timeout_minutes=session_timeout_minutes,
    )
    return get_org_security(org_id)
