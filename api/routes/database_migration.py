"""Vector backend switch and migration progress streaming."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from api.deps.api_key_scope import assert_caller_may_access_org
from api.deps.org_role import require_org_admin, require_org_reader
from api.services.vector_migration import (
    VectorDatabaseMigrator,
    activate_backend_direct,
    resolve_org_collection_name,
    resolve_org_source_backend,
    start_migration_job,
)
from api.services.vector_migration_state import (
    clear_subscription,
    get_progress,
    subscribe_progress,
)
from local_rag.index.vector_engine import get_vector_engine, resolve_active_vector_backend
from local_rag.logger import log
from api.openapi_responses import RESPONSE_403, RESPONSE_404, RESPONSE_409, RESPONSE_422, merge_responses

router = APIRouter(prefix="/api/database", tags=["database-migration"])

_VALID_TARGETS = frozenset({"pgvector", "chroma", "qdrant"})
_active_tasks: dict[str, asyncio.Task[Any]] = {}


class BackendSwitchRequest(BaseModel):
    org_id: str = Field(min_length=1)
    target_backend: str = Field(min_length=1)
    collection_name: str | None = None


class BackendSwitchResponse(BaseModel):
    job_id: str
    status: str
    source_backend: str
    target_backend: str
    collection_name: str


def _validate_target_backend(name: str) -> str:
    backend = (name or "").strip().lower()
    if backend not in _VALID_TARGETS:
        raise HTTPException(status_code=422, detail=f"Invalid target_backend: {name!r}")
    return backend


@router.post(
    "/backend/switch",
    responses=merge_responses(RESPONSE_422, RESPONSE_409),
)
async def switch_vector_backend(body: BackendSwitchRequest) -> BackendSwitchResponse:
    org_id = body.org_id.strip()
    assert_caller_may_access_org(org_id)
    require_org_admin(org_id)
    target = _validate_target_backend(body.target_backend)
    source = resolve_org_source_backend(org_id)
    if source == target:
        raise HTTPException(status_code=409, detail=f"Organization already uses backend {target!r}")
    collection_name = (body.collection_name or resolve_org_collection_name(org_id)).strip()

    # Check whether the source has any data to migrate.
    # An empty org (first login, no ingested documents) needs no data movement —
    # just activate the chosen backend directly and return COMPLETE immediately.
    source_engine = get_vector_engine(source, org_id=org_id)
    source_count = await asyncio.to_thread(source_engine.count, collection_name, org_id)
    if source_count == 0:
        await asyncio.to_thread(
            activate_backend_direct,
            org_id=org_id,
            target_backend=target,
        )
        log.info(
            "[database_migration] direct activation (no data) org_id=%s source=%s target=%s",
            org_id,
            source,
            target,
        )
        return BackendSwitchResponse(
            job_id="",
            status="COMPLETE",
            source_backend=source,
            target_backend=target,
            collection_name=collection_name,
        )

    job_id = start_migration_job(
        org_id=org_id,
        target_backend=target,
        collection_name=collection_name,
    )
    migrator = VectorDatabaseMigrator(
        job_id=job_id,
        org_id=org_id,
        source_backend=source,
        target_backend=target,
        collection_name=collection_name,
    )
    task = asyncio.create_task(migrator.run())
    _active_tasks[job_id] = task

    def _cleanup(fut: asyncio.Task[Any]) -> None:
        _active_tasks.pop(job_id, None)
        try:
            fut.result()
        except Exception as exc:
            log.error("[database_migration] background task failed job_id=%s error=%s", job_id, exc)

    task.add_done_callback(_cleanup)
    log.info(
        "[database_migration] migration started job_id=%s org_id=%s source=%s target=%s chunks=%d",
        job_id,
        org_id,
        source,
        target,
        source_count,
    )
    return BackendSwitchResponse(
        job_id=job_id,
        status="STARTED",
        source_backend=source,
        target_backend=target,
        collection_name=collection_name,
    )


_TERMINAL_MIGRATION_STATUSES = frozenset({"COMPLETE", "FAILED"})


def _require_migration_job_for_org(job_id: str, org_id: str) -> dict[str, Any]:
    progress = get_progress(job_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Migration job not found")
    if progress.get("org_id") != org_id:
        raise HTTPException(status_code=403, detail="Job does not belong to this organization")
    return progress


def _is_terminal_migration_status(status: str) -> bool:
    return status in _TERMINAL_MIGRATION_STATUSES


async def _migration_progress_event_stream(
    job_id: str,
    queue: Any,
    initial_progress: dict[str, Any],
):
    try:
        while True:
            try:
                payload = await asyncio.wait_for(queue.get(), timeout=30.0)
            except asyncio.TimeoutError:
                heartbeat = get_progress(job_id) or initial_progress
                yield f"data: {json.dumps(heartbeat)}\n\n"
                if _is_terminal_migration_status(str(heartbeat.get("status") or "")):
                    break
                continue
            yield f"data: {json.dumps(payload)}\n\n"
            if _is_terminal_migration_status(str(payload.get("status") or "")):
                break
    finally:
        clear_subscription(job_id)


@router.get("/migration/status", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def migration_status(
    job_id: Annotated[str, Query(min_length=1)],
    org_id: Annotated[str, Query(min_length=1)],
) -> dict[str, Any]:
    require_org_reader(org_id)
    assert_caller_may_access_org(org_id)
    return _require_migration_job_for_org(job_id, org_id)


@router.get("/migration/stream", responses=merge_responses(RESPONSE_403, RESPONSE_404))
async def migration_stream(
    job_id: Annotated[str, Query(min_length=1)],
    org_id: Annotated[str, Query(min_length=1)],
) -> StreamingResponse:
    require_org_reader(org_id)
    assert_caller_may_access_org(org_id)
    progress = _require_migration_job_for_org(job_id, org_id)

    queue = subscribe_progress(job_id)

    return StreamingResponse(
        _migration_progress_event_stream(job_id, queue, progress),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/backend/active")
async def active_vector_backend(org_id: Annotated[str, Query(min_length=1)]) -> dict[str, str | None]:
    require_org_reader(org_id)
    assert_caller_may_access_org(org_id)
    from local_rag.db.vector_backend_config_store import get_vector_backend_config
    from local_rag.db.vector_db_catalog_resolve import resolve_active_vector_db_config

    config_row = get_vector_backend_config(org_id)
    catalog = resolve_active_vector_db_config(org_id)
    if config_row is not None and config_row.status == "COMPLETE":
        backend = config_row.backend
        status = config_row.status
    else:
        backend = resolve_active_vector_backend(None, org_id=org_id)
        status = config_row.status if config_row is not None else "NONE"
    return {
        "backend": backend,
        "status": status,
        "catalog_id": catalog.id if catalog is not None else None,
        "catalog_db_type": catalog.db_type.value if catalog is not None else None,
        "catalog_hosting": catalog.hosting.value if catalog is not None else None,
        "catalog_display_name": catalog.display_name if catalog is not None else None,
    }
