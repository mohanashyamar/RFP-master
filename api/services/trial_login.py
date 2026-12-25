"""Start a short-lived, read-only trial session."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, Request

from api.deps.client_ip import resolve_client_ip
from api.services.demo_workspace import ensure_demo_workspace
from local_rag.logger import log
from local_rag.security.rate_limit.policy import RateLimitPolicyKind
from local_rag.security.rate_limit.service import check_rate_limit
from local_rag.security.trial_access import (
    TRIAL_EMAIL_DOMAIN,
    demo_org_id,
    trial_login_enabled,
)
from local_rag.security.user_store import OrgGrant, create_user_without_password

TRIAL_DISABLED_DETAIL = "Trial login is not enabled."
TRIAL_RATE_LIMIT_DETAIL = "Too many trial sessions were started from this network. Wait a minute and try again."
TRIAL_NOT_READY_DETAIL = "The demo workspace is not ready yet. Try again in a moment."


def trial_status() -> dict[str, object]:
    enabled = trial_login_enabled()
    return {
        "enabled": enabled,
        "org_id": demo_org_id() if enabled else None,
    }


def start_trial_session(request: Request):
    from api.routes.auth import TokenResponse, _ensure_identity_ready, _issue_token_pair
    from local_rag.security.org_roles import USER_ORG_ROLE_MEMBER

    if not trial_login_enabled():
        raise HTTPException(status_code=404, detail=TRIAL_DISABLED_DETAIL)
    _ensure_identity_ready()
    client_ip = resolve_client_ip(request)
    limit = check_rate_limit(
        kind=RateLimitPolicyKind.TRIAL_START,
        bucket_key=f"trial-ip:{client_ip}",
    )
    if limit.unavailable:
        raise HTTPException(
            status_code=503,
            detail="Trial login is temporarily unavailable. Try again later.",
        )
    if limit.limited:
        log.warning("[trial] Trial start rate limit hit ip=%s", client_ip)
        raise HTTPException(status_code=429, detail=TRIAL_RATE_LIMIT_DETAIL)
    try:
        ensure_demo_workspace()
    except Exception as exc:
        log.warning("[trial] Trial start blocked: demo workspace unavailable: %s", exc)
        raise HTTPException(status_code=503, detail=TRIAL_NOT_READY_DETAIL) from exc

    email = f"trial-{uuid.uuid4().hex}@{TRIAL_EMAIL_DOMAIN}"
    user = create_user_without_password(
        email,
        display_name="Trial visitor",
        org_ids=[OrgGrant(org_id=demo_org_id(), role=USER_ORG_ROLE_MEMBER)],
    )
    tokens: TokenResponse = _issue_token_pair(user, explicit_org_id=demo_org_id())
    log.info("[trial] Trial session started user_id=%s ip=%s", user.id, client_ip)
    return {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "token_type": tokens.token_type,
        "expires_in": tokens.expires_in,
        "org_id": demo_org_id(),
        "is_trial": True,
    }


def purge_expired_trial_users() -> int:
    """Remove expired passwordless trial accounts and cascade their org grants and refresh tokens."""
    from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
    from local_rag.security.trial_access import TRIAL_EMAIL_DOMAIN, trial_session_minutes

    if not is_postgres_store_enabled():
        return 0
    grace_minutes = trial_session_minutes() + 15
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            DELETE FROM users u
            WHERE u.password_login_enabled = false
              AND u.email LIKE %s
              AND NOT EXISTS (
                  SELECT 1 FROM refresh_tokens rt
                  WHERE rt.user_id = u.id
                    AND rt.revoked_at IS NULL
                    AND rt.expires_at > now()
              )
              AND u.created_at < now() - (%s || ' minutes')::interval
            RETURNING u.id
            """,
            (f"trial-%@{TRIAL_EMAIL_DOMAIN}", str(grace_minutes)),
        ).fetchall()
        conn.commit()
    count = len(rows)
    if count:
        log.info("[trial] Purged expired trial users count=%d", count)
    return count
