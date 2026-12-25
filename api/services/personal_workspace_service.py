"""Auto-provision an isolated personal or team workspace for self-signup and social sign-in."""

from __future__ import annotations

import os
import re
import secrets

from local_rag.logger import log
from local_rag.security.org_roles import USER_ORG_ROLE_ADMIN
from local_rag.security.user_store import upsert_user_org_grant
from local_rag.workspace.org import create_organization, rollback_created_organization

_SLUG_CLEAN = re.compile(r"[^a-z0-9]+")
_MAX_SLUG_ATTEMPTS = 6


def is_self_signup_enabled() -> bool:
    """Return True unless AUTH_SELF_SIGNUP_ENABLED is explicitly disabled."""
    raw = os.getenv("AUTH_SELF_SIGNUP_ENABLED", "true").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def default_workspace_name(*, display_name: str | None, email: str) -> str:
    cleaned_name = (display_name or "").strip()
    if cleaned_name:
        first_token = cleaned_name.split()[0].strip()
        if first_token:
            return f"{first_token}'s Workspace"
    local_part = (email or "").split("@", 1)[0].strip()
    if local_part:
        label = re.sub(r"[._-]+", " ", local_part).strip().title()
        if label:
            return f"{label}'s Workspace"
    return "Personal Workspace"


def _slug_base(workspace_name: str, email: str) -> str:
    raw = _SLUG_CLEAN.sub("-", (workspace_name or "").strip().lower()).strip("-")
    if not raw:
        raw = _SLUG_CLEAN.sub("-", (email or "workspace").split("@", 1)[0].lower()).strip("-")
    raw = (raw or "workspace")[:40].strip("-")
    if len(raw) < 2:
        raw = f"{raw or 'ws'}-org"
    return raw


def _candidate_slug(base: str, attempt: int) -> str:
    suffix = secrets.token_hex(3 if attempt == 0 else 4)
    trimmed = base[: max(2, 54 - len(suffix))].strip("-")
    return f"{trimmed}-{suffix}"


def resolve_workspace_display_name(
    *,
    workspace_type: str = "personal",
    company_name: str | None = None,
    workspace_name: str | None = None,
    display_name: str | None = None,
    email: str = "",
) -> str:
    cleaned_type = (workspace_type or "personal").strip().lower()
    if cleaned_type == "team":
        chosen = (company_name or "").strip() or (workspace_name or "").strip()
        if chosen:
            return chosen[:80]
    chosen_ws = (workspace_name or "").strip()
    if chosen_ws:
        return chosen_ws[:80]
    return default_workspace_name(display_name=display_name, email=email)[:80]


def provision_workspace(
    *,
    user_id: str,
    email: str,
    display_name: str | None = None,
    workspace_name: str | None = None,
    workspace_type: str = "personal",
    company_name: str | None = None,
) -> tuple[str, str]:
    """Create an isolated personal or company/team org and grant the creator org_admin."""
    ws_name = resolve_workspace_display_name(
        workspace_type=workspace_type,
        company_name=company_name,
        workspace_name=workspace_name,
        display_name=display_name,
        email=email,
    )
    base = _slug_base(ws_name, email)

    last_error: Exception | None = None
    record_id: str | None = None
    record_name: str = ws_name

    for attempt in range(_MAX_SLUG_ATTEMPTS):
        candidate_id = _candidate_slug(base, attempt)
        try:
            _manifest, record, _root = create_organization(
                display_name=ws_name,
                org_id=candidate_id,
            )
            record_id = record.id
            record_name = record.display_name
            break
        except ValueError as exc:
            if "already exists" in str(exc).lower():
                last_error = exc
                continue
            raise

    if record_id is None:
        raise RuntimeError(f"Could not allocate a unique workspace slug: {last_error}")

    try:
        upsert_user_org_grant(user_id, record_id, USER_ORG_ROLE_ADMIN)
    except Exception:
        log.error(
            "[auth_signup] Failed granting org_admin for user_id=%s org_id=%s; rolling back workspace",
            user_id,
            record_id,
        )
        rollback_created_organization(
            record_id,
            remove_workspace=True,
            remove_db_row=True,
            remove_disk=True,
        )
        raise

    log.info(
        "[auth_signup] Provisioned %s workspace user_id=%s org_id=%s",
        (workspace_type or "personal").strip().lower(),
        user_id,
        record_id,
    )
    return record_id, record_name


def provision_personal_workspace(
    *,
    user_id: str,
    email: str,
    display_name: str | None = None,
    workspace_name: str | None = None,
) -> tuple[str, str]:
    """Backwards-compatible wrapper that provisions a personal workspace."""
    return provision_workspace(
        user_id=user_id,
        email=email,
        display_name=display_name,
        workspace_name=workspace_name,
        workspace_type="personal",
    )
