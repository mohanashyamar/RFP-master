"""Org-admin ingest operations (DLQ, reindex flags)."""

from __future__ import annotations

import inspect
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from api.deps.org_request import require_org_path_admin
from api.errors import ErrorCode, problem_detail
from api.openapi_responses import RESPONSE_403, RESPONSE_404, merge_responses


router = APIRouter(prefix="/api/organizations", tags=["organizations", "ingest"])


def _scoped_webhook_retry_depth(fn, org_id: str) -> int:
    try:
        sig = inspect.signature(fn)
        if "org_id" in sig.parameters:
            return int(fn(org_id=org_id))
    except (TypeError, ValueError):
        pass
    return int(fn())


@router.get("/{org_id}/ingest/ops")
def get_org_ingest_ops(
    org_id: Annotated[str, Depends(require_org_path_admin)],
) -> dict[str, Any]:
    from api.jobs.ingest_queue import (
        count_org_active_jobs,
        ingest_queue_depth,
        ingest_webhook_retry_depth,
        list_dlq_entries,
    )

    return {
        "org_id": org_id,
        "active_jobs": count_org_active_jobs(org_id),
        "queue_depth": ingest_queue_depth(org_id=org_id),
        "dlq_depth": len(list_dlq_entries(org_id=org_id, limit=200)),
        "webhook_retry_depth": _scoped_webhook_retry_depth(ingest_webhook_retry_depth, org_id),
    }


@router.get("/{org_id}/ingest/dlq")
def list_org_ingest_dlq(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    limit: int = 50,
) -> dict[str, Any]:
    from api.jobs.ingest_queue import list_dlq_entries

    capped = max(1, min(limit, 200))
    return {"org_id": org_id, "items": list_dlq_entries(limit=capped, org_id=org_id)}


@router.post("/{org_id}/ingest/dlq/{job_id}/requeue", responses=RESPONSE_404)
def requeue_org_ingest_dlq(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    job_id: str,
) -> dict[str, Any]:
    from api.jobs.ingest_queue import requeue_dlq_job

    if not requeue_dlq_job(job_id, org_id=org_id):
        raise HTTPException(
            status_code=404,
            detail=problem_detail(
                code=ErrorCode.NOT_FOUND,
                detail=f"Ingest job {job_id!r} not found in org DLQ.",
            ),
        )
    return {"status": "ok", "org_id": org_id, "job_id": job_id}


@router.get(
    "/{org_id}/projects/{project_id}/ingest/reindex-required",
    responses=merge_responses(RESPONSE_403),
)
def get_project_reindex_required(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    project_id: str,
) -> dict[str, Any]:
    from api.services.ingest_reindex_flag import is_reindex_required
    from local_rag.org.isolation import OrgIsolationError, assert_project_in_org

    try:
        assert_project_in_org(project_id, org_id)
    except OrgIsolationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {
        "org_id": org_id,
        "project_id": project_id,
        "reindex_required": is_reindex_required(project_id),
    }
