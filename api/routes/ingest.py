"""
api/routes/ingest.py
--------------------
Product library ingestion — requires active project (set via Libraries → Operate → Apply).

Lifecycle:
  upload -> projects/<id>/uploads -> Index -> projects/<id>/vector_db
"""

from __future__ import annotations

import shutil
import threading
from pathlib import Path
from typing import List, Optional

import chromadb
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
from api.upload_limits import MAX_UPLOAD_BYTES
from api.ingest_runtime import (
    list_ingest_files,
    merge_product_ingest_env,
    new_job_state,
    run_ingest_job,
    run_ingest_job_inprocess,
)
from local_rag.logger import log, log_context

router = APIRouter(prefix="/api/ingest", tags=["ingest"])

ROOT = Path(__file__).parent.parent.parent

_lock = threading.Lock()
_job = new_job_state()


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


def _run_job(clean_first: bool, formats: list[str] | None, staged_paths: list[str]) -> None:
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
    )


def _run_job_inprocess(clean_first: bool, formats: list[str] | None, staged_paths: list[str]) -> None:
    run_ingest_job_inprocess(
        job=_job,
        lock=_lock,
        staged_paths=staged_paths,
        clean_first=clean_first,
        formats=formats,
        on_success=_on_product_ingest_success,
        project_id=_active_project_id(),
        phase="ingest",
    )


@router.post(
    "/upload",
    responses=merge_responses(RESPONSE_400, RESPONSE_413),
)
async def upload_files(
    files: List[UploadFile] = File(...),
    project_id: str | None = Query(None),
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
        ext = Path(upload.filename).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            rejected.append(upload.filename)
            continue
        safe_name = Path(upload.filename).name
        dest = uploads / safe_name
        if dest.exists():
            stem, suffix = dest.stem, dest.suffix
            i = 1
            while dest.exists():
                dest = uploads / f"{stem}_{i}{suffix}"
                i += 1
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
def list_files(project_id: str | None = Query(None)):
    return list_ingest_files(_uploads_dir(project_id))


class StartRequest(BaseModel):
    formats: Optional[list[str]] = None
    clean_first: bool = False
    use_inprocess: bool = True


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
            "Ingest: job started, project=%s, staged=%d files, clean_first=%s",
            project_id,
            len(staged),
            req.clean_first,
        )
    target = _run_job_inprocess if req.use_inprocess else _run_job
    threading.Thread(
        target=target,
        args=(req.clean_first, req.formats, staged),
        daemon=True,
    ).start()
    return {
        "status": "started",
        "flow": "product_library",
        "inprocess": req.use_inprocess,
        "file_count": len(staged),
        "cleanup_on_success": True,
        "keep_on_failure": True,
    }


@router.get("/job")
def job_status():
    with _lock:
        return dict(_job)


@router.delete(
    "/files/{filename}",
    responses=merge_responses(RESPONSE_409, RESPONSE_503, RESPONSE_500),
)
def delete_file(filename: str):
    with _lock:
        if _job["running"]:
            raise HTTPException(
                status_code=409,
                detail="Ingestion is running — wait for it to finish first.",
            )
    staged_file = _uploads_dir() / filename
    if staged_file.exists():
        staged_file.unlink()
        log.info(f"INGEST delete staged: {filename}")
        return {"status": "deleted", "from": "staging"}
    from local_rag import vectorstore
    from local_rag.index import operations as index_ops

    if not vectorstore.is_ready():
        raise HTTPException(status_code=503, detail="Vector store not ready.")
    try:
        index_ops.delete_chunks_by_source(filename)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Index delete failed: {exc}") from exc
    log.info(f"INGEST delete indexed: {filename}")
    return {"status": "deleted", "from": "index"}


@router.post("/clean", responses=merge_responses(RESPONSE_409))
def clean_database():
    with _lock:
        if _job["running"]:
            raise HTTPException(
                status_code=409,
                detail="Ingestion is running — wait for it to finish first.",
            )
    import chromadb
    from local_rag import config, vectorstore
    from local_rag.index import operations as index_ops
    from local_rag.vectorstore import bump_kb_revision_marker

    client = chromadb.PersistentClient(path=str(config.active_vector_db_path()))
    try:
        client.delete_collection(config.active_collection_name())
    except Exception:
        pass
    bm25_path = config.active_vector_db_path() / "bm25_index.pkl"
    if bm25_path.exists():
        bm25_path.unlink()
    uploads = _uploads_dir()
    if uploads.exists():
        shutil.rmtree(uploads, ignore_errors=True)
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
