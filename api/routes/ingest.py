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

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel

from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_500,
    RESPONSE_503,
)
from api.ingest_threads import start_ingest_thread
from api.upload_limits import MAX_UPLOAD_BYTES
from api.ingest_jobs import job_store
from api.services.upload import assert_safe_filename, resolve_unique_dest, resolve_upload_name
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


def _uploads_dir(project_id: str | None = None) -> Path:
    from local_rag.project.context import project_uploads_dir, resolve_uploads_dir

    if project_id:
        return project_uploads_dir(project_id)
    return resolve_uploads_dir()


def _active_project_id() -> str | None:
    from local_rag.project.context import get_active_project_id
    return get_active_project_id()


def _max_upload_label() -> str:
    if MAX_UPLOAD_BYTES >= 1024 * 1024:
        return f"{MAX_UPLOAD_BYTES // (1024 * 1024)} MB"
    return f"{MAX_UPLOAD_BYTES // 1024} KB"


def _upload_too_large_detail(size_bytes: int) -> str | None:
    if size_bytes > MAX_UPLOAD_BYTES:
        return f"File too large. Maximum allowed: {_max_upload_label()}."
    return None


def _on_product_ingest_success() -> None:
    from local_rag import vectorstore
    from local_rag.project.loader import finalize_ingest_for_active_project

    from local_rag.index import operations as index_ops
    index_ops.reload_store()
    with _lock:
        _job["logs"].append("Vectorstore reloaded — new chunks are searchable.")
    finalize_ingest_for_active_project()
    with _lock:
        _job["logs"].append("Project index status updated.")


def _run_job(
    clean_first: bool,
    formats: list[str] | None,
    staged_paths: list[str],
    sweep_removed_sources: bool,
) -> None:
    run_ingest_job(
        job=_job,
        lock=_lock,
        staged_paths=staged_paths,
        clean_first=clean_first,
        formats=formats,
        merge_env=merge_product_ingest_env,
        on_success=_on_product_ingest_success,
        project_id=_active_project_id(),
        phase="ingest",
        sweep_removed_sources=sweep_removed_sources,
    )


def _run_job_inprocess(
    clean_first: bool,
    formats: list[str] | None,
    staged_paths: list[str],
    sweep_removed_sources: bool,
) -> None:
    run_ingest_job_inprocess(
        job=_job,
        lock=_lock,
        staged_paths=staged_paths,
        clean_first=clean_first,
        formats=formats,
        on_success=_on_product_ingest_success,
        project_id=_active_project_id(),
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
    project_id: Annotated[str | None, Query()] = None,
):
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    target_project_id = project_id or _active_project_id()
    if not target_project_id:
        raise HTTPException(
            status_code=400,
            detail="No active library. Apply a project in Libraries → Operate first.",
        )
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
        content = await upload.read()
        too_large = _upload_too_large_detail(len(content))
        if too_large:
            raise HTTPException(status_code=413, detail=too_large)
        dest.write_bytes(content)
        with log_context(phase="ingest"):
            log.info("Ingest: upload received — %s (%d bytes)", dest.name, len(content))
        saved.append({"original_filename": upload.filename, "saved_as": dest.name})
    return {
        "flow": "product_library",
        "uploaded": saved,
        "rejected": rejected,
        "staged_count": len(saved),
    }


@router.get("/files")
def list_files(project_id: Annotated[str | None, Query()] = None):
    return list_ingest_files(_uploads_dir(project_id))


class StartRequest(BaseModel):
    formats: Optional[list[str]] = None
    clean_first: bool = False
    use_inprocess: bool = True
    sweep_removed_sources: bool = False
    dry_run: bool = False


@router.post("/start", responses=merge_responses(RESPONSE_400, RESPONSE_409))
def start_ingest(req: StartRequest):
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    if not _active_project_id():
        raise HTTPException(
            status_code=400,
            detail="No active library. Apply a project in Libraries → Operate before indexing.",
        )
    with _lock:
        if _job["running"]:
            raise HTTPException(status_code=409, detail="Ingestion already running.")
    uploads = _uploads_dir()
    uploads.mkdir(parents=True, exist_ok=True)
    staged = [
        str(f) for f in sorted(_uploads_dir().rglob("*"))
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    if not staged and not req.clean_first:
        raise HTTPException(
            status_code=400,
            detail="No files are staged for ingestion. Upload files first.",
        )
    project_id = _active_project_id()
    with log_context(phase="ingest", project_id=project_id):
        log.info(
            "Ingest: job started, project=%s, staged=%d files, clean_first=%s sweep=%s",
            project_id,
            len(staged),
            req.clean_first,
            req.sweep_removed_sources,
        )
    target = _run_job_inprocess if req.use_inprocess else _run_job
    start_ingest_thread(
        target,
        (req.clean_first, req.formats, staged, req.sweep_removed_sources),
        name="product-ingest",
    )
    return {
        "status": "started",
        "flow": "product_library",
        "inprocess": req.use_inprocess,
        "file_count": len(staged),
        "sweep_removed_sources": req.sweep_removed_sources,
        "cleanup_on_success": True,
        "keep_on_failure": True,
    }


@router.get("/job")
def job_status():
    with _lock:
        return dict(_job)


@router.post("/dry-run")
def dry_run_ingest(req: StartRequest):
    """Parse and diff staged files without writing to Chroma or BM25."""
    from local_rag.ingest.build_db import build_database
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    if not _active_project_id():
        raise HTTPException(
            status_code=400,
            detail="No active library. Apply a project in Libraries → Operate before indexing.",
        )
    uploads = _uploads_dir()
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
def cancel_ingest():
    if not job_store.request_cancel("product"):
        raise HTTPException(
            status_code=409,
            detail="No ingest job is running for the product namespace.",
        )
    return {"status": "cancelling"}


@router.delete(
    "/files/{filename}",
    responses=merge_responses(RESPONSE_409, RESPONSE_503, RESPONSE_500),
)
def delete_file(filename: str):
    safe_name = assert_safe_filename(filename)
    with _lock:
        if _job["running"]:
            raise HTTPException(
                status_code=409,
                detail="Ingestion is running — wait for it to finish first.",
            )
    staged_file = _uploads_dir() / safe_name
    if staged_file.exists():
        staged_file.unlink()
        log.info("INGEST delete staged: %s", safe_name)
        return {"status": "deleted", "from": "staging"}
    from local_rag import vectorstore
    from local_rag.index import operations as index_ops

    if not vectorstore.is_ready():
        raise HTTPException(status_code=503, detail="Vector store not ready.")
    try:
        index_ops.delete_chunks_by_source(safe_name)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Index delete failed: {exc}") from exc
    log.info("INGEST delete indexed: %s", safe_name)
    return {"status": "deleted", "from": "index"}


@router.post("/clean", responses=merge_responses(RESPONSE_409))
def clean_database():
    with _lock:
        if _job["running"]:
            raise HTTPException(
                status_code=409,
                detail="Ingestion is running — wait for it to finish first.",
            )
    from local_rag import vectorstore
    from local_rag.index import operations as index_ops
    from local_rag.index.wipe import wipe_vector_index
    from local_rag.vectorstore import bump_kb_revision_marker

    uploads = _uploads_dir()
    wipe_vector_index(uploads_dir=uploads)
    bump_kb_revision_marker()
    index_ops.reset_store_binding()
    index_ops.reload_store()
    with _lock:
        _job.update(status="idle", logs=[], started_at=None, finished_at=None)
    log.info("INGEST clean done — vector DB, BM25 index, and staging area wiped")
    return {"status": "cleaned"}


@router.post("/reload")
def reload_vectorstore():
    from local_rag.index import operations as index_ops

    ok = index_ops.reload_store()
    return {
        "status": "ok" if ok else "error",
        "chunks": index_ops.get_chunk_count(),
    }
