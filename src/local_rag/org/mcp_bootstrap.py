"""MCP startup: enforce organization binding when required."""

from __future__ import annotations

import os
import sys

from local_rag.logger import log
from local_rag.org.context import set_active_org_id
from local_rag.workspace.loader import load_workspace


def enforce_mcp_org_binding() -> str | None:
    """
    Validate MCP org context from environment.

    Returns resolved ``org_id`` or ``None`` for legacy single-tenant mode.
    Exits the process when multi-org workspace requires ``ORG_ID``.
    """
    org_id = (os.environ.get("ORG_ID") or "").strip() or None
    project_id = (os.environ.get("PROJECT_ID") or "").strip() or None
    ws = load_workspace(create_if_missing=False)
    org_count = len(ws.organizations) if ws else 0
    require_org = os.environ.get("MCP_REQUIRE_ORG_ID", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    if org_id:
        if ws and ws.organization_by_id(org_id) is None:
            log.error("ORG_ID=%s is not a known organization.", org_id)
            sys.exit(1)
        set_active_org_id(org_id)
        if project_id:
            from local_rag.org.isolation import assert_project_in_org
            try:
                assert_project_in_org(project_id, org_id)
            except Exception as exc:
                log.error("MCP PROJECT_ID is outside ORG_ID: %s", exc)
                sys.exit(1)
        return org_id
    if org_count > 1 or require_org:
        log.error(
            "ORG_ID environment variable is required for MCP when multiple organizations "
            "exist on this instance. Set ORG_ID (and optionally PROJECT_ID / SCOPE_NODE_ID)."
        )
        sys.exit(1)
    if org_count == 1:
        single = ws.organizations[0].id
        set_active_org_id(single)
        log.info("MCP defaulting to sole organization: %s", single)
        return single
    return None


def log_mcp_index_hint(org_id: str | None, project_id: str | None) -> None:
    """Log when MCP will use legacy per-project storage instead of the org index."""
    if not org_id or not project_id:
        return
    from local_rag.workspace.org import project_ids_for_org

    if project_id in project_ids_for_org(org_id):
        return
    log.warning(
        "MCP: project %r is not attached to organization %r in workspace.yaml. "
        "Link it via Dashboard → Sync projects, then "
        "POST /api/organizations/%s/migrate-legacy-index (or local-rag workspace migrate-org %s).",
        project_id,
        org_id,
        org_id,
        org_id,
    )
