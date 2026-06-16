"""MCP tools for organization API key management."""

from __future__ import annotations

import os
import secrets
import threading
from typing import Any

from local_rag.logger import log
from local_rag.security.org_roles import API_KEY_ROLES, normalize_api_key_role
from local_rag.security.request_principal import get_request_principal
from services.mcp_gateway.rbac import assert_mcp_org_admin
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, resolve_org


def _require_postgres_keys() -> str | None:
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        return "[ERROR] PROJECT_STORE=postgres is required for org API keys."
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        return "[ERROR] DATABASE_URL not configured."
    return None


def _list_org_api_keys_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := _require_postgres_keys():
        return msg
    from local_rag.security.postgres_api_keys import list_org_api_key_rows

    keys = list_org_api_key_rows(oid)
    mcp_audit("mcp_list_org_api_keys", oid, count=len(keys))
    return format_json({"org_id": oid, "keys": keys})


def _create_org_api_key_impl(
    startup_done: threading.Event,
    org_id: str = "",
    label: str = "",
    role: str = "member",
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := _require_postgres_keys():
        return msg
    normalized_role = normalize_api_key_role(role)
    if normalized_role not in API_KEY_ROLES:
        return f"[ERROR] role must be one of: {sorted(API_KEY_ROLES)}"
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import insert_org_api_key

    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    key_secret = secrets.token_urlsafe(32)
    try:
        key_id, _key_hash = insert_org_api_key(
            key_secret,
            oid,
            role=normalized_role,
            label=label or None,
            actor_user_id=actor,
        )
    except ValueError as exc:
        return f"[ERROR] {exc}"
    invalidate_api_key_cache()
    log.info("MCP org API key created org=%s key_id=%s", oid, key_id)
    mcp_audit("mcp_create_org_api_key", oid, key_id=key_id)
    return format_json(
        {"status": "ok", "id": key_id, "key_secret": key_secret, "role": normalized_role}
    )


def _revoke_org_api_key_impl(startup_done: threading.Event, org_id: str = "", key_id: int = 0) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := _require_postgres_keys():
        return msg
    if key_id <= 0:
        return "[ERROR] key_id is required"
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import revoke_org_api_key_by_id

    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    if not revoke_org_api_key_by_id(int(key_id), oid, actor_user_id=actor):
        return "[ERROR] API key not found for this organization."
    invalidate_api_key_cache()
    mcp_audit("mcp_revoke_org_api_key", oid, key_id=key_id)
    return format_json({"status": "revoked", "id": key_id})


def _rotate_org_api_key_impl(startup_done: threading.Event, org_id: str = "", key_id: int = 0) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := _require_postgres_keys():
        return msg
    if key_id <= 0:
        return "[ERROR] key_id is required"
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import list_org_api_key_rows, rotate_org_api_key_by_id

    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    rotated = rotate_org_api_key_by_id(int(key_id), oid, actor_user_id=actor)
    if rotated is None:
        return "[ERROR] API key not found for this organization."
    new_id, new_secret, _new_hash = rotated
    out_role = "member"
    for row in list_org_api_key_rows(oid):
        if int(row["id"]) == int(new_id):
            out_role = str(row.get("role") or "member")
            break
    invalidate_api_key_cache()
    mcp_audit("mcp_rotate_org_api_key", oid, old_key_id=key_id, new_key_id=new_id)
    return format_json(
        {"status": "rotated", "id": new_id, "key_secret": new_secret, "role": out_role}
    )


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def list_org_api_keys(org_id: str = "") -> str:
        """List org-scoped API keys (org admin). Secrets are never returned."""
        return _list_org_api_keys_impl(startup_done, org_id)

    @mcp.tool()
    def create_org_api_key(
        org_id: str = "",
        label: str = "",
        role: str = "member",
    ) -> str:
        """Create an org API key (org admin). Returns one-time key_secret."""
        return _create_org_api_key_impl(startup_done, org_id, label, role)

    @mcp.tool()
    def revoke_org_api_key(org_id: str = "", key_id: int = 0) -> str:
        """Revoke an org API key by id (org admin)."""
        return _revoke_org_api_key_impl(startup_done, org_id, key_id)

    @mcp.tool()
    def rotate_org_api_key(org_id: str = "", key_id: int = 0) -> str:
        """Rotate an org API key (org admin). Returns one-time new key_secret."""
        return _rotate_org_api_key_impl(startup_done, org_id, key_id)
