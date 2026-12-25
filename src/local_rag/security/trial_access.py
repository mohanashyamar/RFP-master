"""Trial-login identity and session limits.

Trial users are passwordless accounts whose email ends with the reserved
domain below. They are created only by the trial login endpoint.
"""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime

TRIAL_EMAIL_DOMAIN = "trial.invalid"
_TRIAL_EMAIL_RE = re.compile(rf"^trial-[0-9a-f]{{32}}@{re.escape(TRIAL_EMAIL_DOMAIN)}$")

DEFAULT_DEMO_ORG_ID = "rag-studio-demo"
DEFAULT_DEMO_PROJECT_ID = "rag-studio-demo"
DEFAULT_SESSION_MINUTES = 60


def trial_login_enabled() -> bool:
    return os.getenv("TRIAL_LOGIN_ENABLED", "").strip().lower() in {"1", "true", "yes"}


def demo_org_id() -> str:
    raw = os.getenv("TRIAL_DEMO_ORG_ID", DEFAULT_DEMO_ORG_ID).strip().lower()
    return raw or DEFAULT_DEMO_ORG_ID


def demo_project_id() -> str:
    raw = os.getenv("TRIAL_DEMO_PROJECT_ID", DEFAULT_DEMO_PROJECT_ID).strip().lower()
    return raw or DEFAULT_DEMO_PROJECT_ID


def trial_session_minutes() -> int:
    raw = os.getenv("TRIAL_SESSION_MINUTES", str(DEFAULT_SESSION_MINUTES)).strip()
    try:
        return max(5, int(raw))
    except ValueError:
        return DEFAULT_SESSION_MINUTES


def is_trial_email(email: str | None) -> bool:
    return bool(_TRIAL_EMAIL_RE.fullmatch(str(email or "").strip().lower()))


def is_trial_user(user: object | None) -> bool:
    if user is None:
        return False
    email = getattr(user, "email", None)
    password_login = getattr(user, "password_login_enabled", True)
    return is_trial_email(email) and not bool(password_login)


def trial_minutes_remaining(expires_at: datetime, *, now: datetime | None = None) -> int:
    """Whole minutes left before a trial refresh deadline. Zero means the trial has ended."""
    deadline = expires_at if expires_at.tzinfo is not None else expires_at.replace(tzinfo=UTC)
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    remaining = (deadline - current).total_seconds()
    if remaining < 60:
        return 0
    return int(remaining // 60)


def is_trial_principal(principal: object | None) -> bool:
    """Unified check for RequestPrincipal or User objects in middleware and services."""
    if principal is None:
        return False
    if hasattr(principal, "password_login_enabled"):
        return is_trial_user(principal)
    email = getattr(principal, "email", None)
    if not is_trial_email(email):
        return False
    user_id = getattr(principal, "user_id", None)
    if user_id:
        from local_rag.security.user_store import get_user_by_id

        user = get_user_by_id(str(user_id))
        if user is not None:
            return is_trial_user(user)
    return True
