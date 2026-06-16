"""MCP tools for organization cloud model catalog."""

from __future__ import annotations

import threading
from typing import Any

from api.services import model_catalog_service as catalog_svc
from local_rag.db.model_catalog_store import is_model_catalog_enabled
from local_rag.db.model_catalog_types import ModelCatalogError
from services.mcp_gateway.rbac import assert_mcp_org_admin, assert_mcp_org_reader
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, resolve_org


def _require_catalog() -> str | None:
    if not is_model_catalog_enabled():
        return "[ERROR] Model catalog requires PROJECT_STORE=postgres and DATABASE_URL."
    return None


def _list_org_models_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_reader(oid):
        return deny
    if msg := _require_catalog():
        return msg
    try:
        payload = {
            "connectable": catalog_svc.list_org_connectable_models(oid),
            "connected": catalog_svc.list_org_connected_models(oid),
        }
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_list_org_models", oid)
    return format_json(payload)


def _connect_org_model_impl(
    startup_done: threading.Event,
    org_id: str = "",
    platform_model_id: str = "",
    api_key: str = "",
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := _require_catalog():
        return msg
    model_id = (platform_model_id or "").strip()
    if not model_id:
        return "[ERROR] platform_model_id is required"
    if not (api_key or "").strip():
        return "[ERROR] api_key is required"
    try:
        payload = catalog_svc.connect_org_model(oid, platform_model_id=model_id, api_key=api_key)
    except ModelCatalogError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_connect_org_model", oid, platform_model_id=model_id)
    return format_json(payload)


def _disconnect_org_model_impl(
    startup_done: threading.Event,
    org_id: str = "",
    org_model_id: str = "",
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := _require_catalog():
        return msg
    mid = (org_model_id or "").strip()
    if not mid:
        return "[ERROR] org_model_id is required"
    try:
        removed = catalog_svc.disconnect_org_model(oid, mid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    if not removed:
        return "[ERROR] Organization model not found."
    mcp_audit("mcp_disconnect_org_model", oid, org_model_id=mid)
    return format_json({"deleted": True, "id": mid})


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def list_org_models(org_id: str = "") -> str:
        """List connectable and connected cloud inference models for an organization."""
        return _list_org_models_impl(startup_done, org_id)

    @mcp.tool()
    def connect_org_model(org_id: str = "", platform_model_id: str = "", api_key: str = "") -> str:
        """Connect an organization to a platform cloud inference model."""
        return _connect_org_model_impl(startup_done, org_id, platform_model_id, api_key)

    @mcp.tool()
    def disconnect_org_model(org_id: str = "", org_model_id: str = "") -> str:
        """Disconnect an organization from a connected cloud inference model."""
        return _disconnect_org_model_impl(startup_done, org_id, org_model_id)
