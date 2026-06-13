"""Org-level role enforcement for JWT users and API keys."""

from __future__ import annotations

from fastapi import HTTPException

from api.errors import ErrorCode, problem_detail
from local_rag.security.api_key_registry import (
    get_request_api_key_org_roles,
    get_request_api_key_scope,
)
from local_rag.security.org_roles import (
    API_KEY_ROLE_MEMBER,
    API_KEY_ROLE_READONLY,
    USER_ORG_ROLE_ADMIN,
    USER_ORG_ROLE_MEMBER,
    api_key_role_can_write,
    normalize_api_key_role,
    normalize_user_org_role,
    user_role_is_admin,
)
from local_rag.logger import log
from local_rag.runtime.security_flags import get_runtime_security_flags
from local_rag.security.request_principal import get_request_principal
from local_rag.security.user_scope_cache import load_user_scope_snapshot


def _role_checks_enabled() -> bool:
    """True when middleware attached API key scope or JWT principal."""
    return get_request_api_key_scope() is not None or get_request_principal() is not None


def _enforce_authenticated_or_insecure_dev() -> None:
    """Fail closed at route layer unless explicit insecure dev bypass is enabled."""
    if _role_checks_enabled():
        return
    if get_runtime_security_flags().allow_insecure_api:
        return
    raise _forbidden("Authentication required.")


def _is_platform_scope() -> bool:
    scope = get_request_api_key_scope()
    return scope is not None and "*" in scope


def require_api_authenticated() -> None:
    """Require middleware-bound JWT principal or API key (fail closed in secure mode)."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        raise _forbidden("Authentication required.")


def resolve_effective_org_role(org_id: str) -> str | None:
    """Return the caller's role in ``org_id``, or None when unauthenticated."""
    oid = (org_id or "").strip()
    if not oid:
        return None
    if _is_platform_scope():
        return USER_ORG_ROLE_ADMIN
    principal = get_request_principal()
    if principal is not None:
        if principal.is_platform_admin:
            return USER_ORG_ROLE_ADMIN
        snapshot = load_user_scope_snapshot(principal.user_id)
        if snapshot is None:
            return None
        role = snapshot.org_roles.get(oid)
        if role is None:
            return None
        return normalize_user_org_role(role)
    api_roles = get_request_api_key_org_roles()
    if api_roles is not None and oid in api_roles:
        return normalize_api_key_role(api_roles.get(oid))
    scope = get_request_api_key_scope()
    if scope is not None and oid in scope:
        return API_KEY_ROLE_MEMBER
    return None


def _forbidden(detail: str) -> HTTPException:
    principal = get_request_principal()
    user_id = getattr(principal, "user_id", None) if principal else None
    log.warning("[security] Org role access denied user_id=%s detail=%s", user_id or "anonymous", detail)
    return HTTPException(
        status_code=403,
        detail=problem_detail(code=ErrorCode.FORBIDDEN, detail=detail),
    )


def require_org_reader(org_id: str) -> None:
    """Allow org readers: member, org_admin, or readonly API keys."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        return
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise _forbidden("Organization membership required.")
    if role in {USER_ORG_ROLE_MEMBER, USER_ORG_ROLE_ADMIN, API_KEY_ROLE_MEMBER}:
        return
    if role == API_KEY_ROLE_READONLY:
        return
    raise _forbidden("Read access denied for this organization.")


def require_org_member(org_id: str) -> None:
    """Allow write-capable org members (not readonly API keys)."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        return
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise _forbidden("Organization membership required.")
    if user_role_is_admin(role) or role == USER_ORG_ROLE_MEMBER:
        return
    if api_key_role_can_write(role):
        return
    raise _forbidden("Write access denied for this organization.")


def require_org_admin(org_id: str) -> None:
    """Allow org administrators and platform admins only."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        return
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise _forbidden("Organization admin access required.")
    if user_role_is_admin(role):
        return
    raise _forbidden("Organization admin access required.")
