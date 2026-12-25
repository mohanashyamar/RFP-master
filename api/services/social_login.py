"""Map a verified social identity onto a local account."""

from __future__ import annotations

from dataclasses import dataclass

from api.routes.auth_self_service import CURRENT_TERMS_VERSION
from api.services.personal_workspace_service import (
    is_self_signup_enabled,
    provision_personal_workspace,
)
from local_rag.db.org_invitation_store import (
    OrgInvitation,
    get_invitation_by_id,
    get_invitation_by_token,
    invitation_is_open,
    mark_invitation_accepted,
)
from local_rag.db.social_login_store import (
    get_social_identity,
    link_social_identity,
    user_has_social_provider,
)
from local_rag.security.sso_policy import org_force_sso
from local_rag.security.user_store import (
    OrgGrant,
    User,
    create_user_without_password,
    delete_user_by_id,
    get_user_by_email,
    get_user_by_id,
    get_user_org_grants,
    record_terms_acceptance,
    upsert_user_org_grant,
)

_VALID_INTENTS = frozenset({"login", "signup"})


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


def _resolve_matching_invitation(
    *,
    email: str,
    invite_token: str | None = None,
    invitation_id: str | None = None,
) -> OrgInvitation | None:
    invitation: OrgInvitation | None = None
    cleaned_token = (invite_token or "").strip()
    cleaned_id = (invitation_id or "").strip()
    if cleaned_token:
        invitation = get_invitation_by_token(cleaned_token)
    elif cleaned_id:
        invitation = get_invitation_by_id(cleaned_id)
    if invitation is None or not invitation_is_open(invitation):
        return None
    if invitation.email.strip().lower() != email.strip().lower():
        return None
    if org_force_sso(invitation.org_id):
        raise SocialLoginError("force_sso")
    return invitation


def resolve_social_user(
    *,
    provider: str,
    subject: str,
    email: str,
    email_verified: bool,
    display_name: str,
    invite_token: str | None = None,
    invitation_id: str | None = None,
    intent: str = "login",
    terms_version: str | None = None,
) -> User:
    """Return the local user for a verified social identity.

    Security contract:
    - On intent="login", unregistered users without a matching open invitation
      are rejected with SocialLoginError("account_not_found") — zero DB rows created.
    - On intent="signup", new users are created only when AUTH_SELF_SIGNUP_ENABLED
      is true (or a matching open invitation exists), and Terms acceptance is recorded.
    - A matching email never silently attaches a social login to an existing
      password account; the caller must verify the password via /login/social/link.
    """
    if not email_verified or "@" not in (email or ""):
        raise SocialLoginError("unverified_email")

    normalized_intent = (intent or "login").strip().lower()
    if normalized_intent not in _VALID_INTENTS:
        raise SocialLoginError("state_invalid")

    invitation = _resolve_matching_invitation(
        email=email,
        invite_token=invite_token,
        invitation_id=invitation_id,
    )

    linked = get_social_identity(provider, subject)
    if linked is not None:
        user = get_user_by_id(linked.user_id)
        if user is None or not user.is_active:
            raise SocialLoginError("failed")
        _reject_force_sso(user)
        if invitation is not None and not user.is_platform_admin:
            upsert_user_org_grant(user.id, invitation.org_id, invitation.role)
            mark_invitation_accepted(invitation.id)
        return user

    existing = get_user_by_email(email)
    if existing is None:
        if normalized_intent != "signup" and invitation is None:
            raise SocialLoginError("account_not_found")
        if invitation is None and not is_self_signup_enabled():
            raise SocialLoginError("signup_disabled")

        org_ids = (
            [OrgGrant(org_id=invitation.org_id, role=invitation.role)]
            if invitation is not None
            else None
        )
        user = create_user_without_password(
            email,
            display_name=display_name or None,
            org_ids=org_ids,
        )
        try:
            link_social_identity(provider=provider, subject=subject, user_id=user.id, email=email)
            resolved_terms = (terms_version or "").strip() or (
                CURRENT_TERMS_VERSION if normalized_intent == "signup" else ""
            )
            if resolved_terms:
                record_terms_acceptance(user.id, resolved_terms)
            if invitation is not None:
                mark_invitation_accepted(invitation.id)
            else:
                provision_personal_workspace(
                    user_id=user.id,
                    email=email,
                    display_name=display_name or None,
                )
        except Exception:
            try:
                delete_user_by_id(user.id)
            except Exception:
                pass
            raise
        return user

    if not existing.is_active:
        raise SocialLoginError("failed")
    _reject_force_sso(existing)
    if existing.password_login_enabled or user_has_social_provider(existing.id, provider):
        raise SocialLoginError("account_exists")
    link_social_identity(provider=provider, subject=subject, user_id=existing.id, email=email)
    if invitation is not None and not existing.is_platform_admin:
        upsert_user_org_grant(existing.id, invitation.org_id, invitation.role)
        mark_invitation_accepted(invitation.id)
    return existing
