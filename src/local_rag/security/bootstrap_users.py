"""Idempotent vendor and per-org bootstrap users (admin / admin, must change password)."""

from __future__ import annotations

from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log
from local_rag.security.bootstrap_credentials import (
    BOOTSTRAP_DEFAULT_SECRET,
    VENDOR_BOOTSTRAP_EMAIL,
    org_bootstrap_email,
)
from local_rag.security.user_store import create_user, get_user_by_email, set_user_org_grants
from local_rag.workspace.migrate import DEFAULT_ORG_ID


def _bootstrap_org_ids() -> list[str]:
    try:
        from local_rag.workspace.loader import load_workspace

        manifest = load_workspace(create_if_missing=False)
        if manifest.organizations:
            return sorted({org.id for org in manifest.organizations if org.id.strip()})
    except Exception:
        pass
    return [DEFAULT_ORG_ID]


def _ensure_bootstrap_user(
    email: str,
    *,
    is_platform_admin: bool,
    org_ids: list[str] | None = None,
) -> None:
    existing = get_user_by_email(email)
    if existing is not None:
        if org_ids and not existing.is_platform_admin:
            set_user_org_grants(existing.id, org_ids)
        return
    user = create_user(
        email,
        BOOTSTRAP_DEFAULT_SECRET,
        display_name="Administrator",
        is_platform_admin=is_platform_admin,
        org_ids=org_ids or [],
        must_change_password=True,
    )
    log.info("[auth] bootstrapped default user %s (%s)", user.email, user.id)


def ensure_bootstrap_users() -> None:
    """Create vendor and per-org default admins when missing."""
    if not is_postgres_store_enabled():
        return
    _ensure_bootstrap_user(VENDOR_BOOTSTRAP_EMAIL, is_platform_admin=True)
    for org_id in _bootstrap_org_ids():
        _ensure_bootstrap_user(
            org_bootstrap_email(org_id),
            is_platform_admin=False,
            org_ids=[org_id],
        )
