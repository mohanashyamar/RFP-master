"""MCP tools for organization ingest operations."""

from __future__ import annotations

import threading
from typing import Any

from services.mcp_gateway.rbac import assert_mcp_org_admin
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, resolve_org


def _get_ingest_status_impl(
    startup_done: threading.Event,
    org_id: str = "",
    dlq_limit: int = 50,
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    from api.jobs.ingest_queue import (
        count_org_active_jobs,
        ingest_queue_depth,
        ingest_webhook_retry_depth,
        list_dlq_entries,
    )

    capped = max(1, min(dlq_limit, 200))
    dlq_items = list_dlq_entries(org_id=oid, limit=capped)
    payload = {
        "org_id": oid,
        "active_jobs": count_org_active_jobs(oid),
        "queue_depth": ingest_queue_depth(org_id=oid),
        "dlq_depth": len(dlq_items),
        "webhook_retry_depth": ingest_webhook_retry_depth(),
        "dlq_items": dlq_items,
    }
    mcp_audit("mcp_get_ingest_status", oid, dlq_depth=payload["dlq_depth"])
    return format_json(payload)


def _requeue_ingest_job_impl(
    startup_done: threading.Event,
    org_id: str = "",
    job_id: str = "",
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    jid = (job_id or "").strip()
    if not jid:
        return "[ERROR] job_id is required"
    from api.jobs.ingest_queue import requeue_dlq_job

    if not requeue_dlq_job(jid, org_id=oid):
        return f"[ERROR] Ingest job {jid!r} not found in org DLQ."
    mcp_audit("mcp_requeue_ingest_job", oid, job_id=jid)
    return format_json({"status": "ok", "org_id": oid, "job_id": jid})


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def get_ingest_status(org_id: str = "", dlq_limit: int = 50) -> str:
        """Get ingest queue depth, active jobs, and DLQ entries for an organization."""
        return _get_ingest_status_impl(startup_done, org_id, dlq_limit)

    @mcp.tool()
    def requeue_ingest_job(org_id: str = "", job_id: str = "") -> str:
        """Requeue a failed ingest job from the organization DLQ."""
        return _requeue_ingest_job_impl(startup_done, org_id, job_id)
