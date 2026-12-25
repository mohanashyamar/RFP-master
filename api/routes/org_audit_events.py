"""Organization-scoped data audit log query."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps.org_request import require_org_path_settings_admin
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from local_rag.db.audit import query_data_audit_log
from local_rag.db.postgres import is_postgres_store_enabled

router = APIRouter(prefix="/api/organizations", tags=["organizations", "audit"])


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="Data audit log requires PROJECT_STORE=postgres.",
        )


@router.get("/{org_id}/audit-events", responses=RESPONSE_ORG_POSTGRES)
async def list_org_audit_events(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    user_id: Annotated[str | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    from_time: Annotated[datetime | None, Query(alias="from")] = None,
    to_time: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> dict[str, Any]:
    _require_postgres()
    events = await asyncio.to_thread(
        query_data_audit_log,
        org_id=org_id,
        user_id=user_id,
        action=action,
        from_time=from_time,
        to_time=to_time,
        limit=limit,
    )
    return {"org_id": org_id, "events": events, "count": len(events)}
