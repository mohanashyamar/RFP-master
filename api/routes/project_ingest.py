"""Per-project ingest job routes (namespace = project_id)."""

from __future__ import annotations

from typing import Annotated, List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from api.constants import PROJECT_NOT_FOUND_DETAIL
from api.deps.org_scope import require_project_in_org
from api.ingest_jobs import job_store
from api.ingest_runtime import list_ingest_files, run_ingest_job_inprocess
from api.ingest_dispatch import dispatch_ingest, get_job_snapshot
from api.openapi_responses import (
    RESPONSE_400,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_500,
    RESPONSE_503,
    merge_responses,
)
from api.routes.ingest import StartRequest, _upload_too_large_detail
from api.services.upload import assert_safe_filename, resolve_unique_dest, resolve_upload_name
from api.upload_limits import MAX_UPLOAD_BYTES
from local_rag.logger import log, log_context
from local_rag.project.context import project_uploads_dir
from local_rag.project.loader import finalize_ingest_for_project, load_manifest

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _job_namespace(project_id: str) -> str:
    return project_id


def on_project_ingest_success(project_id: str):
    def _hook() -> None:
        from local_rag.index import operations as index_ops
        from local_rag.project_scope import project_runtime_scope
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        manifest = load_manifest(project_id)
        if manifest is None:
            return
        snapshot = RuntimeSnapshot.from_manifest(manifest)
        with project_runtime_scope(manifest, snapshot):
            index_ops.reload_store()
        finalize_ingest_for_project(project_id)

    return _hook


@router.post(
    "/{project_id}/ingest/upload",
    responses=merge_responses(RESPONSE_409),
)
async def upload_project_files(
    project_id: Annotated[str, Depends(require_project_in_org)],
    files: Annotated[List[UploadFile], File(...)],
):
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    ns = _job_namespace(project_id)
    job, lock = job_store.namespace(ns)
    with lock:
        if job["running"]:
            raise HTTPException(status_code=409, detail="Ingestion already running for this project.")
    uploads = project_uploads_dir(project_id)
    uploads.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    for upload in files:
        safe_name = assert_safe_filename(upload.filename or "upload")
        dest = resolve_unique_dest(uploads, safe_name)
        from api.services.streaming_upload import write_upload_stream

        size = await write_upload_stream(upload, dest)
        if detail := _upload_too_large_detail(size):
            raise HTTPException(status_code=413, detail=detail)
        saved.append(resolve_upload_name(dest))
    return {"status": "ok", "files": saved, "project_id": project_id}


@router.get("/{project_id}/ingest/files")
def list_project_ingest_files(
    project_id: Annotated[str, Depends(require_project_in_org)],
):
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    return list_ingest_files(project_uploads_dir(project_id), project_id=project_id)


@router.post(
    "/{project_id}/ingest/start",
    responses=merge_responses(RESPONSE_400, RESPONSE_409),
)
def start_project_ingest(
    project_id: Annotated[str, Depends(require_project_in_org)],
    req: StartRequest,
):
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    ns = _job_namespace(project_id)
    job, lock = job_store.namespace(ns)
    with lock:
        if job["running"]:
            raise HTTPException(status_code=409, detail="Ingestion already running for this project.")
    uploads = project_uploads_dir(project_id)
    uploads.mkdir(parents=True, exist_ok=True)
    staged = [
        str(f) for f in sorted(uploads.rglob("*"))
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    if not staged and not req.clean_first:
        raise HTTPException(
            status_code=400,
            detail="No files are staged for ingestion. Upload files first.",
        )

    def _run(
        clean_first: bool,
        formats: list[str] | None,
        paths: list[str],
        sweep_removed_sources: bool,
    ) -> None:
        run_ingest_job_inprocess(
            job=job,
            lock=lock,
            staged_paths=paths,
            clean_first=clean_first,
            formats=formats,
            on_success=on_project_ingest_success(project_id),
            project_id=project_id,
            phase=f"ingest:{project_id}",
            job_namespace=project_id,
            sweep_removed_sources=sweep_removed_sources,
        )

    with log_context(phase="ingest", project_id=project_id):
        log.info(
            "Project ingest started: project=%s staged=%d clean_first=%s sweep=%s",
            project_id,
            len(staged),
            req.clean_first,
            req.sweep_removed_sources,
        )
    from api.ingest_hooks import HOOK_PROJECT

    result = dispatch_ingest(
        namespace=ns,
        thread_target=_run,
        thread_args=(req.clean_first, req.formats, staged, req.sweep_removed_sources),
        thread_name=f"ingest-{project_id}",
        queue_payload={
            "project_id": project_id,
            "staged_paths": staged,
            "clean_first": req.clean_first,
            "formats": req.formats,
            "sweep_removed_sources": req.sweep_removed_sources,
            "phase": f"ingest:{project_id}",
            "success_hook": HOOK_PROJECT,
        },
    )
    return {
        "status": result.get("status", "started"),
        "project_id": project_id,
        "file_count": len(staged),
        "inprocess": not result.get("queue", False),
        "job_id": result.get("job_id"),
        "sweep_removed_sources": req.sweep_removed_sources,
    }


@router.post(
    "/{project_id}/ingest/dry-run",
    responses=merge_responses(RESPONSE_400, RESPONSE_404),
)
def dry_run_project_ingest(
    project_id: Annotated[str, Depends(require_project_in_org)],
    req: StartRequest,
):
    """Parse and diff staged files without writing to Chroma or BM25."""
    from local_rag.ingest.build_db import build_database
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    uploads = project_uploads_dir(project_id)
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
        "project_id": project_id,
        "added": result.added,
        "deleted": result.deleted,
        "unchanged": result.unchanged,
        "quarantined": result.quarantined,
        "errors": result.errors,
        "elapsed_ms": result.elapsed_ms,
    }


@router.post(
    "/{project_id}/ingest/cancel",
    responses=merge_responses(RESPONSE_409),
)
def cancel_project_ingest(
    project_id: Annotated[str, Depends(require_project_in_org)],
):
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    if not job_store.request_cancel(project_id):
        raise HTTPException(
            status_code=409,
            detail="No ingest job is running for this project.",
        )
    return {"status": "cancelling", "project_id": project_id}


@router.get("/{project_id}/ingest/job")
def project_ingest_job_status(
    project_id: Annotated[str, Depends(require_project_in_org)],
):
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    job, lock = job_store.namespace(_job_namespace(project_id))
    return get_job_snapshot(_job_namespace(project_id), job, lock)


@router.delete(
    "/{project_id}/ingest/files/{filename}",
    responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_409, RESPONSE_503, RESPONSE_500),
)
def delete_project_ingest_file(
    project_id: Annotated[str, Depends(require_project_in_org)],
    filename: str,
):
    """Remove a staged upload before ingest, or drop an indexed document from the org index."""
    from api.services.ingest_file_delete import delete_ingest_file

    return delete_ingest_file(project_id=project_id, filename=filename)
