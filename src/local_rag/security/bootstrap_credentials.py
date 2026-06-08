"""Default vendor and org bootstrap login identifiers."""

from __future__ import annotations

from local_rag.security.messages import INVALID_CREDENTIALS_DETAIL

BOOTSTRAP_USERNAME = "admin"
BOOTSTRAP_DEFAULT_SECRET = "admin"
VENDOR_BOOTSTRAP_EMAIL = "admin@vendor.local"


def org_bootstrap_email(org_id: str) -> str:
    normalized = org_id.strip().lower()
    if not normalized:
        raise ValueError("org_id is required for org bootstrap login.")
    return f"admin@org.{normalized}.local"


def resolve_portal_login_email(*, portal: str, username: str, org_id: str | None = None) -> str:
    normalized_username = username.strip().lower()
    if normalized_username != BOOTSTRAP_USERNAME:
        raise ValueError(INVALID_CREDENTIALS_DETAIL)
    if portal == "vendor":
        return VENDOR_BOOTSTRAP_EMAIL
    if portal == "org":
        if not org_id or not org_id.strip():
            raise ValueError("org_id is required.")
        return org_bootstrap_email(org_id)
    raise ValueError(f"Unknown portal: {portal}")
