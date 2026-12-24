"""Map a verified social identity onto a local account."""

from __future__ import annotations

from dataclasses import dataclass

from local_rag.db.social_login_store import (
    get_social_identity,
    link_social_identity,
    user_has_social_provider,
)
from local_rag.security.sso_policy import org_force_sso
from local_rag.security.user_store import (
    User,
    create_user_without_password,
    get_user_by_email,
    get_user_by_id,
    get_user_org_grants,
)


@dataclass(frozen=True)
class SocialLoginError(Exception):
    code: str

    def __str__(self) -> str:
        return self.code


def _reject_force_sso(user: User) -> None:
    if user.is_platform_admin:
        return
    for grant in get_user_org_grants(user.id):
        if org_force_sso(grant.org_id):
            raise SocialLoginError("force_sso")


def resolve_social_user(
    *,
    provider: str,
    subject: str,
    email: str,
    email_verified: bool,
    display_name: str,
) -> User:
    """Return the local user for a verified social identity.

    A matching email never attaches a social login to an existing password
    account. The person must sign in with that account first.
    """
    if not email_verified or "@" not in (email or ""):
        raise SocialLoginError("unverified_email")
    linked = get_social_identity(provider, subject)
    if linked is not None:
        user = get_user_by_id(linked.user_id)
        if user is None or not user.is_active:
            raise SocialLoginError("failed")
        _reject_force_sso(user)
        return user

    existing = get_user_by_email(email)
    if existing is None:
        user = create_user_without_password(email, display_name=display_name or None)
        link_social_identity(provider=provider, subject=subject, user_id=user.id, email=email)
        return user
    if not existing.is_active:
        raise SocialLoginError("failed")
    _reject_force_sso(existing)
    if existing.password_login_enabled or user_has_social_provider(existing.id, provider):
        raise SocialLoginError("account_exists")
    link_social_identity(provider=provider, subject=subject, user_id=existing.id, email=email)
    return existing
