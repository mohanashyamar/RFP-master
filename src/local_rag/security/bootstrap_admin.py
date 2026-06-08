"""Optional first-run admin bootstrap from environment variables."""

from __future__ import annotations

import os

from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log
from local_rag.security.jwt_auth import is_jwt_configured
from local_rag.security.user_store import create_user, get_user_by_email


def maybe_bootstrap_admin_from_env() -> None:
    """Create platform admin when bootstrap env vars are set and no users exist."""
    if not is_postgres_store_enabled() or not is_jwt_configured():
        return
    email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip()
    password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "").strip()
    if not email or not password:
        return
    if get_user_by_email(email) is not None:
        return
    user = create_user(
        email,
        password,
        display_name=os.getenv("BOOTSTRAP_ADMIN_DISPLAY_NAME", "").strip() or None,
        is_platform_admin=True,
    )
    log.info("[auth] bootstrapped platform admin %s (%s)", user.email, user.id)
