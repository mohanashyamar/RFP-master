"""Login-time security policy resolution (org_security_config + MFA)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from local_rag.security.org_security_policy import (
    effective_password_min_length,
    merge_strictest_security_policies,
    resolve_org_security_policy,
)
from local_rag.security.user_mfa_store import is_user_mfa_verified
from local_rag.security.user_store import User, get_user_org_grants


def _org_ids_for_user(user: User, explicit_org_id: str | None = None) -> list[str]:
    explicit = (explicit_org_id or "").strip()
    if explicit:
        return [explicit]
    return [grant.org_id for grant in get_user_org_grants(user.id)]


def resolve_login_security_policy(user: User, *, explicit_org_id: str | None = None):
    org_ids = _org_ids_for_user(user, explicit_org_id)
    if not org_ids:
        return resolve_org_security_policy(None)
    policies = [resolve_org_security_policy(org_id) for org_id in org_ids]
    return merge_strictest_security_policies(policies)


def resolve_session_timeout_minutes(user: User, *, explicit_org_id: str | None = None) -> int:
    policy = resolve_login_security_policy(user, explicit_org_id=explicit_org_id)
    return max(5, int(policy.session_timeout_minutes))


def resolve_access_expire_minutes(user: User, *, explicit_org_id: str | None = None) -> int:
    from local_rag.security.jwt_auth import access_expire_minutes

    session_minutes = resolve_session_timeout_minutes(user, explicit_org_id=explicit_org_id)
    return max(1, min(access_expire_minutes(), session_minutes))


def password_change_required_for_age(user: User, *, explicit_org_id: str | None = None) -> bool:
    if user.must_change_password:
        return True
    policy = resolve_login_security_policy(user, explicit_org_id=explicit_org_id)
    max_age_days = policy.password_max_age_days
    if max_age_days is None:
        return False
    changed_at = getattr(user, "password_changed_at", None)
    if changed_at is None:
        return False
    if changed_at.tzinfo is None:
        changed_at = changed_at.replace(tzinfo=UTC)
    expires_at = changed_at + timedelta(days=int(max_age_days))
    return datetime.now(UTC) >= expires_at


def mfa_required_for_user(user: User, *, explicit_org_id: str | None = None) -> bool:
    """Platform admins always require MFA; org members follow the strictest org policy."""
    if user.is_platform_admin:
        return True
    policy = resolve_login_security_policy(user, explicit_org_id=explicit_org_id)
    return bool(policy.mfa_required)


def mfa_enrollment_required(user: User, *, explicit_org_id: str | None = None) -> bool:
    return mfa_required_for_user(user, explicit_org_id=explicit_org_id) and not is_user_mfa_verified(user.id)


def password_below_policy_minimum(
    plain_password: str,
    user: User,
    *,
    explicit_org_id: str | None = None,
) -> bool:
    """Return True when an existing user's valid password is shorter than the current minimum."""
    policy = resolve_login_security_policy(user, explicit_org_id=explicit_org_id)
    min_len = effective_password_min_length(
        policy,
        mfa_enforced=mfa_required_for_user(user, explicit_org_id=explicit_org_id),
    )
    return len(plain_password or "") < min_len
