"""
api/routes/ingest.py
--------------------
Product library ingestion — requires active project (set via Libraries → Operate → Apply).

Lifecycle:
  upload -> projects/<id>/uploads -> Index -> projects/<id>/vector_db
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel

from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_500,
    RESPONSE_503,
)
from api.ingest_dispatch import dispatch_ingest, get_job_snapshot
from api.deps.org_scope import resolve_authorized_org_id
from api.upload_limits import MAX_UPLOAD_BYTES
from api.ingest_jobs import job_store
from api.services.upload import resolve_unique_dest, resolve_upload_name
from api.ingest_runtime import (
    list_ingest_files,
    merge_product_ingest_env,
    run_ingest_job,
    run_ingest_job_inprocess,
)
from local_rag.logger import log, log_context

router = APIRouter(prefix="/api/ingest", tags=["ingest"])

ROOT = Path(__file__).parent.parent.parent

_job, _lock = job_store.namespace("product")


def _assert_project_access(project_id: str, org_id: str) -> str:
    from local_rag.org.context import set_active_org_id
    from local_rag.org.isolation import OrgIsolationError, assert_project_in_org

    try:
        assert_project_in_org(project_id, org_id)
        set_active_org_id(org_id)
    except OrgIsolationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return project_id


def _uploads_dir(project_id: str | None = None) -> Path:
    from local_rag.project.context import project_uploads_dir, resolve_uploads_dir

    if project_id:
        return project_uploads_dir(project_id)
    return resolve_uploads_dir()


def _max_upload_label() -> str:
    if MAX_UPLOAD_BYTES >= 1024 * 1024:
        return f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
    return f"{MAX_UPLOAD_BYTES // 1024} KB"


def _upload_too_large_detail(size_bytes: int) -> str | None:
    if size_bytes > MAX_UPLOAD_BYTES:
        return f"File too large. Maximum allowed: {_max_upload_label()}."
    return None


def on_product_ingest_success() -> None:
    from local_rag.project.loader import finalize_ingest_for_project

    from local_rag.index import operations as index_ops
    index_ops.reload_store()
    with _lock:
        _job["logs"].append("Vectorstore reloaded — new chunks are searchable.")
    project_id = _job.get("project_id")
    if isinstance(project_id, str) and project_id:
        finalize_ingest_for_project(project_id)
    with _lock:
        _job["logs"].append("Project index status updated.")


def _run_job(
    clean_first: bool,
    formats: list[str] | None,
    staged_paths: list[str],
    sweep_removed_sources: bool,
    project_id: str,
) -> None:
    run_ingest_job(
        job=_job,
        lock=_lock,
        staged_paths=staged_paths,
        clean_first=clean_first,
        formats=formats,
        merge_env=lambda env: merge_product_ingest_env(env, project_id),
        on_success=on_product_ingest_success,
        project_id=project_id,
        phase="ingest",
        sweep_removed_sources=sweep_removed_sources,
    )


def _run_job_inprocess(
    clean_first: bool,
    formats: list[str] | None,
    staged_paths: list[str],
    sweep_removed_sources: bool,
    project_id: str,
) -> None:
    run_ingest_job_inprocess(
        job=_job,
        lock=_lock,
        staged_paths=staged_paths,
        clean_first=clean_first,
        formats=formats,
        on_success=on_product_ingest_success,
        project_id=project_id,
        phase="ingest",
        job_namespace="product",
        sweep_removed_sources=sweep_removed_sources,
    )


@router.post(
    "/upload",
    responses=merge_responses(RESPONSE_400, RESPONSE_413),
)
async def upload_files(
    files: Annotated[list[UploadFile], File()],
    project_id: Annotated[str, Query()],
    org_id: Annotated[str, Depends(resolve_authorized_org_id)],
):
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    target_project_id = _assert_project_access(project_id, org_id)
    uploads = _uploads_dir(target_project_id)
    uploads.mkdir(parents=True, exist_ok=True)
    saved = []
    rejected = []
    for upload in files:
        safe_name, reject_reason = resolve_upload_name(upload.filename, SUPPORTED_EXTENSIONS)
        if reject_reason:
            rejected.append(reject_reason)
            continue
        dest = resolve_unique_dest(uploads, safe_name)
        from api.services.streaming_upload import write_upload_stream

        size = await write_upload_stream(upload, dest)
        too_large = _upload_too_large_detail(size)
        if too_large:
            raise HTTPException(status_code=413, detail=too_large)
        with log_context(phase="ingest"):
            log.info("Ingest: upload received — %s (%d bytes)", dest.name, size)
        saved.append({"original_filename": upload.filename, "saved_as": dest.name})
    return {
        "flow": "product_library",
        "uploaded": saved,
        "rejected": rejected,
        "staged_count": len(saved),
    }


@router.get("/files")
def list_files(
    project_id: Annotated[str, Query()],
    org_id: Annotated[str, Depends(resolve_authorized_org_id)],
):
    scoped_project_id = _assert_project_access(project_id, org_id)
    return list_ingest_files(_uploads_dir(scoped_project_id), project_id=scoped_project_id)


class StartRequest(BaseModel):
    project_id: str | None = None
    org_id: str | None = None
    formats: Optional[list[str]] = None
    clean_first: bool = False
    use_inprocess: bool = True
    sweep_removed_sources: bool = False
    dry_run: bool = False


@router.post("/start", responses=merge_responses(RESPONSE_400, RESPONSE_409))
def start_ingest(req: StartRequest):
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    if not req.project_id:
        raise HTTPException(status_code=400, detail="project_id is required.")
    if not req.org_id:
        raise HTTPException(status_code=400, detail="org_id is required.")
    project_id = _assert_project_access(req.project_id, req.org_id)
    with _lock:
        if _job["running"]:
            raise HTTPException(status_code=409, detail="Ingestion already running.")
    uploads = _uploads_dir(project_id)
    uploads.mkdir(parents=True, exist_ok=True)
    staged = [
        str(f) for f in sorted(_uploads_dir(project_id).rglob("*"))
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    if not staged and not req.clean_first:
        raise HTTPException(
            status_code=400,
            detail="No files are staged for ingestion. Upload files first.",
        )
    with log_context(phase="ingest", project_id=project_id):
        log.info(
            "Ingest: job started, project=%s, staged=%d files, clean_first=%s sweep=%s",
            project_id,
            len(staged),
            req.clean_first,
            req.sweep_removed_sources,
        )
    from api.middleware.usage_metering import emit_usage_event

    emit_usage_event(
        org_id=req.org_id,
        event_type="ingest",
        metadata={"project_id": project_id, "file_count": len(staged)},
    )
    with _lock:
        _job["project_id"] = project_id
    target = _run_job_inprocess if req.use_inprocess else _run_job
    from api.ingest_hooks import HOOK_PRODUCT

    result = dispatch_ingest(
        namespace="product",
        thread_target=target,
        thread_args=(req.clean_first, req.formats, staged, req.sweep_removed_sources, project_id),
        thread_name="product-ingest",
        queue_payload={
            "project_id": project_id,
            "org_id": req.org_id,
            "staged_paths": staged,
            "clean_first": req.clean_first,
            "formats": req.formats,
            "sweep_removed_sources": req.sweep_removed_sources,
            "phase": "ingest",
            "success_hook": HOOK_PRODUCT,
        },
    )
    return {
        "status": result.get("status", "started"),
        "flow": "product_library",
        "inprocess": req.use_inprocess and not result.get("queue", False),
        "file_count": len(staged),
        "job_id": result.get("job_id"),
        "sweep_removed_sources": req.sweep_removed_sources,
        "cleanup_on_success": True,
        "keep_on_failure": True,
    }


@router.get("/job")
def job_status(
    project_id: Annotated[str, Query()],
    org_id: Annotated[str, Depends(resolve_authorized_org_id)],
):
    scoped_project_id = _assert_project_access(project_id, org_id)
    with _lock:
        running_project = _job.get("project_id")
        if _job.get("running") and running_project and running_project != scoped_project_id:
            raise HTTPException(status_code=403, detail="Ingest job belongs to a different project.")
        return dict(_job)


@router.post("/dry-run")
def dry_run_ingest(req: StartRequest):
    """Parse and diff staged files without writing to Chroma or BM25."""
    from local_rag.ingest.build_db import build_database
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    if not req.project_id:
        raise HTTPException(status_code=400, detail="project_id is required.")
    if not req.org_id:
        raise HTTPException(status_code=400, detail="org_id is required.")
    project_id = _assert_project_access(req.project_id, req.org_id)
    uploads = _uploads_dir(project_id)
    staged = [
        str(f) for f in sorted(uploads.rglob("*"))
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    if not staged and not req.clean_first:
        raise HTTPException(status_code=400, detail="No files are staged for ingestion.")
    from local_rag.core.active_context import get_active_context

    ctx = get_active_context()
    result = build_database(
        staged,
        clean_first=req.clean_first,
        formats=req.formats,
        ctx=ctx,
        sweep_removed_sources_flag=req.sweep_removed_sources,
        staging_roots=[uploads.resolve()],
        dry_run=True,
    )
    return {
        "dry_run": True,
        "added": result.added,
        "deleted": result.deleted,
        "unchanged": result.unchanged,
        "quarantined": result.quarantined,
        "errors": result.errors,
        "elapsed_ms": result.elapsed_ms,
    }


@router.post("/cancel", responses=merge_responses(RESPONSE_409))
def cancel_ingest(
    project_id: Annotated[str, Query()],
    org_id: Annotated[str, Depends(resolve_authorized_org_id)],
):
    scoped_project_id = _assert_project_access(project_id, org_id)
    with _lock:
        running_project = _job.get("project_id")
        if _job.get("running") and running_project and running_project != scoped_project_id:
            raise HTTPException(status_code=403, detail="Ingest job belongs to a different project.")
    if not job_store.request_cancel("product"):
        raise HTTPException(
            status_code=409,
            detail="No ingest job is running for the product namespace.",
        )
    return {"status": "cancelling"}


@router.delete(
    "/files/{filename}",
    responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_409, RESPONSE_503, RESPONSE_500),
)
def delete_file(
    filename: str,
    project_id: Annotated[str, Query(description="Collection project id")],
    org_id: Annotated[str, Depends(resolve_authorized_org_id)],
):
    from api.services.ingest_file_delete import delete_ingest_file

    scoped_project_id = _assert_project_access(project_id, org_id)
    return delete_ingest_file(project_id=scoped_project_id, filename=filename)


@router.post("/clean", responses=merge_responses(RESPONSE_409))
def clean_database(
    project_id: Annotated[str, Query()],
    org_id: Annotated[str, Depends(resolve_authorized_org_id)],
):
    scoped_project_id = _assert_project_access(project_id, org_id)
    with _lock:
        if _job["running"]:
            raise HTTPException(
                status_code=409,
                detail="Ingestion is running — wait for it to finish first.",
            )
    from local_rag.index import operations as index_ops
    from local_rag.index.wipe import wipe_vector_index
    from local_rag.vectorstore import bump_kb_revision_marker

    uploads = _uploads_dir(scoped_project_id)
    wipe_vector_index(uploads_dir=uploads)
    bump_kb_revision_marker()
    index_ops.reset_store_binding()
    index_ops.reload_store()
    with _lock:
        _job.update(status="idle", logs=[], started_at=None, finished_at=None)
    log.info("INGEST clean done — vector DB, BM25 index, and staging area wiped")
    return {"status": "cleaned"}


@router.post("/reload")
def reload_vectorstore(
    project_id: Annotated[str, Query()],
    org_id: Annotated[str, Depends(resolve_authorized_org_id)],
):
    _assert_project_access(project_id, org_id)
    from local_rag.index import operations as index_ops

    ok = index_ops.reload_store()
    return {
        "status": "ok" if ok else "error",
        "chunks": index_ops.get_chunk_count(),
    }
