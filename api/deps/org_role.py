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
        from local_rag.security.org_role_permissions import normalize_user_org_role_for_org

        try:
            return normalize_user_org_role_for_org(role, oid)
        except ValueError:
            log.warning(
                "[security] Unknown or deleted custom org role user_id=%s org_id=%s role=%r",
                principal.user_id,
                oid,
                role,
            )
            return None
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


def _is_valid_custom_org_role(org_id: str, role: str) -> bool:
    if role in {USER_ORG_ROLE_MEMBER, USER_ORG_ROLE_ADMIN, API_KEY_ROLE_MEMBER, API_KEY_ROLE_READONLY}:
        return False
    from local_rag.db.org_custom_roles_store import get_org_custom_role

    return get_org_custom_role(org_id, role) is not None


def require_org_reader(org_id: str) -> None:
    """Allow org readers: member, org_admin, valid custom org roles, or readonly API keys."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        return
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise _forbidden("Organization membership required.")
    if role in {USER_ORG_ROLE_MEMBER, USER_ORG_ROLE_ADMIN, API_KEY_ROLE_MEMBER, API_KEY_ROLE_READONLY}:
        return
    if _is_valid_custom_org_role(org_id, role):
        return
    raise _forbidden("Read access denied for this organization.")


def require_org_member(org_id: str) -> None:
    """Allow write-capable org members and valid custom org roles (not readonly API keys)."""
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
    if _is_valid_custom_org_role(org_id, role):
        return
    raise _forbidden("Write access denied for this organization.")


def require_org_admin(org_id: str) -> None:
    """Allow org administrators, structure managers, and platform admins."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        return
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise _forbidden("Organization admin access required.")
    if user_role_is_admin(role):
        return
    from local_rag.security.org_role_permissions import role_can_manage_structure

    if role_can_manage_structure(org_id, role):
        return
    raise _forbidden("Organization admin access required.")


def require_org_settings_admin(org_id: str) -> None:
    """Allow org administrators and roles with settings:manage."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        return
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise _forbidden("Organization settings access required.")
    if user_role_is_admin(role):
        return
    from local_rag.security.org_role_permissions import role_can_manage_settings

    if role_can_manage_settings(org_id, role):
        return
    raise _forbidden("Organization settings access required.")


def require_org_ingest_admin(org_id: str) -> None:
    """Allow org administrators and roles with ingest:manage."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        return
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise _forbidden("Organization ingest configuration access required.")
    if user_role_is_admin(role):
        return
    from local_rag.security.org_role_permissions import role_can_manage_ingest

    if role_can_manage_ingest(org_id, role):
        return
    raise _forbidden("Organization ingest configuration access required.")


def require_platform_or_org_admin() -> None:
    """Allow a platform admin or a user who administers at least one organization."""
    require_api_authenticated()
    if not _role_checks_enabled():
        return
    if _is_platform_scope():
        return
    principal = get_request_principal()
    if principal is not None:
        if principal.is_platform_admin:
            return
        snapshot = load_user_scope_snapshot(principal.user_id)
        if snapshot is not None and any(
            user_role_is_admin(role) for role in snapshot.org_roles.values()
        ):
            return
    raise _forbidden("Organization admin access required.")


def require_org_members_admin(org_id: str) -> None:
    """Allow org administrators and roles with members:manage."""
    _enforce_authenticated_or_insecure_dev()
    if not _role_checks_enabled():
        return
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise _forbidden("Organization member management access required.")
    if user_role_is_admin(role):
        return
    from local_rag.security.org_role_permissions import role_can_manage_members

    if role_can_manage_members(org_id, role):
        return
    raise _forbidden("Organization member management access required.")


def assert_caller_may_assign_org_role(org_id: str, target_role: str) -> None:
    """Prevent non-org_admin callers (e.g. custom members:manage roles) from escalating privileges."""
    if not _role_checks_enabled():
        return
    caller_role = resolve_effective_org_role(org_id)
    if caller_role is None:
        raise _forbidden("Organization member management access required.")
    if user_role_is_admin(caller_role):
        return
    from local_rag.security.org_role_permissions import (
        normalize_user_org_role_for_org,
        resolve_role_permissions,
    )

    try:
        normalized_target = normalize_user_org_role_for_org(target_role, org_id)
    except ValueError:
        return  # Let route/service return standard 400 validation error.
    if user_role_is_admin(normalized_target):
        raise _forbidden("Only organization administrators may assign the org_admin role.")
    caller_perms = resolve_role_permissions(org_id, caller_role)
    target_perms = resolve_role_permissions(org_id, normalized_target)
    if not target_perms.issubset(caller_perms):
        raise _forbidden("Cannot assign a role with permissions you do not hold.")


def assert_caller_may_modify_org_member(
    org_id: str,
    *,
    target_user_id: str,
    current_role: str | None,
    desired_role: str | None,
) -> None:
    """Prevent non-org_admin callers from modifying org_admins, higher-privileged peers, or self-elevating."""
    if not _role_checks_enabled():
        return
    caller_role = resolve_effective_org_role(org_id)
    if caller_role is None:
        raise _forbidden("Organization member management access required.")
    if user_role_is_admin(caller_role):
        return
    from local_rag.security.org_role_permissions import resolve_role_permissions

    principal = get_request_principal()
    actor_id = getattr(principal, "user_id", None) if principal else None
    caller_perms = resolve_role_permissions(org_id, caller_role)

    if current_role is not None:
        norm_current = (current_role or "").strip().lower()
        if user_role_is_admin(norm_current):
            raise _forbidden("Only organization administrators may modify or remove an org_admin.")
        current_perms = resolve_role_permissions(org_id, norm_current)
        if not current_perms.issubset(caller_perms):
            raise _forbidden("Cannot modify a member with permissions you do not hold.")

    if desired_role is not None:
        assert_caller_may_assign_org_role(org_id, desired_role)
        if actor_id and target_user_id == actor_id:
            norm_current = (current_role or "").strip().lower()
            norm_desired = (desired_role or "").strip().lower()
            if norm_desired != norm_current:
                raise _forbidden("Cannot change your own organization role.")
