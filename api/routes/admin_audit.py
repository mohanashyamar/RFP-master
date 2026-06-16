"""Platform admin data-plane audit log query."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps.admin import require_platform_admin
from api.openapi_responses import RESPONSE_501, RESPONSE_503, merge_responses
from local_rag.db.audit import query_data_audit_log
from local_rag.db.postgres import is_postgres_store_enabled

router = APIRouter(prefix="/api/admin/audit", tags=["admin"])


@router.get("", responses=merge_responses(RESPONSE_501, RESPONSE_503))
def list_data_audit_log(
    _: Annotated[None, Depends(require_platform_admin)],
    org_id: Annotated[str | None, Query()] = None,
    user_id: Annotated[str | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    from_time: Annotated[datetime | None, Query(alias="from")] = None,
    to_time: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> dict[str, Any]:
    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="Data audit log requires PROJECT_STORE=postgres.",
        )
    events = query_data_audit_log(
        org_id=org_id,
        user_id=user_id,
        action=action,
        from_time=from_time,
        to_time=to_time,
        limit=limit,
    )
    return {"events": events, "count": len(events)}
