"""MCP tools for organization lifecycle and statistics."""

from __future__ import annotations

import threading
from typing import Any

from api.services.org_runtime import get_org_registry_service
from local_rag.org.chunk_stats import org_chunk_stats
from local_rag.workspace.loader import load_workspace
from services.mcp_gateway.rbac import assert_mcp_org_admin, assert_mcp_org_reader
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, resolve_org


def _org_exists(org_id: str) -> bool:
    manifest = load_workspace(create_if_missing=False)
    return manifest is not None and manifest.organization_by_id(org_id) is not None


def _start_org_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if not _org_exists(oid):
        return f"[ERROR] Organization not found: {oid}"
    registry = get_org_registry_service()
    try:
        status = registry.start_org(oid)
    except KeyError:
        return f"[ERROR] Organization not found: {oid}"
    except RuntimeError as exc:
        from local_rag.ingest.errors import DimensionMismatch

        if isinstance(exc, DimensionMismatch):
            registry.set_runtime_error(oid, str(exc))
            return f"[ERROR] {exc}"
        return f"[ERROR] {exc}"
    registry.clear_runtime_error(oid)
    mcp_audit("mcp_start_org", oid)
    return format_json(status.to_dict())


def _stop_org_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if not _org_exists(oid):
        return f"[ERROR] Organization not found: {oid}"
    registry = get_org_registry_service()
    try:
        status = registry.stop_org(oid)
    except KeyError:
        return f"[ERROR] Organization not found: {oid}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_stop_org", oid)
    return format_json(status.to_dict())


def _get_org_stats_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_reader(oid):
        return deny
    if not _org_exists(oid):
        return f"[ERROR] Organization not found: {oid}"
    payload = {"org_id": oid, **org_chunk_stats(oid)}
    mcp_audit("mcp_get_org_stats", oid)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def start_org(org_id: str = "") -> str:
        """Start an organization's runtime (org admin)."""
        return _start_org_impl(startup_done, org_id)

    @mcp.tool()
    def stop_org(org_id: str = "") -> str:
        """Stop an organization's runtime (org admin)."""
        return _stop_org_impl(startup_done, org_id)

    @mcp.tool()
    def get_org_stats(org_id: str = "") -> str:
        """Get indexed chunk statistics for an organization."""
        return _get_org_stats_impl(startup_done, org_id)
