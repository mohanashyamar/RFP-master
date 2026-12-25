"""Per-project ingest job routes (namespace = project_id)."""

from __future__ import annotations

import time
from typing import Annotated, List

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, UploadFile

from api.constants import PROJECT_NOT_FOUND_DETAIL
from api.deps.ingest_guards import (
    assert_wipe_index_matches_org_storage,
    assert_wipe_org_matches_validated_org,
    require_ingest_mutation_gates,
)
from api.deps.org_scope import (
    ProjectOrgScope,
    require_project_org_scope_for_member,
    require_project_org_scope_for_reader,
)
from api.ingest_jobs import job_store
from api.ingest_runtime import list_ingest_files, run_ingest_job_inprocess
from api.ingest_dispatch import dispatch_ingest, get_job_snapshot, ingest_job_is_running
from api.services.ingest_readiness import require_embedding_ready_for_ingest
from api.openapi_responses import (
    RESPONSE_400,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_500,
    RESPONSE_503,
    merge_responses,
)
from api.ingest_contract import DryRunRequest, StartRequest, upload_too_large_detail
from api.services.upload import resolve_unique_dest, resolve_upload_name
from local_rag.logger import log, log_context, log_request_id
from local_rag.security.request_principal import get_request_principal
from local_rag.project.context import project_uploads_dir
from local_rag.project.loader import finalize_ingest_for_project, load_manifest

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _job_namespace(project_id: str) -> str:
    return project_id


def project_folder_ingest_runner(project_id: str, *, org_id: str):
    """Return (job, lock, run_ingest) for folder connector staging + ingest."""
    if not org_id:
        raise ValueError("org_id is required for project_folder_ingest_runner")
    resolved_org = org_id
    ns = _job_namespace(project_id)
    job, lock = job_store.namespace(ns)

    def _run(
        clean_first: bool,
        formats: list[str] | None,
        staged_paths: list[str],
        sweep_removed_sources: bool,
    ) -> None:
        run_ingest_job_inprocess(
            job=job,
            lock=lock,
            staged_paths=staged_paths,
            clean_first=clean_first,
            formats=formats,
            on_success=on_project_ingest_success(project_id, org_id=resolved_org),
            project_id=project_id,
            phase=f"ingest:{project_id}",
            job_namespace=project_id,
            sweep_removed_sources=sweep_removed_sources,
            org_id=resolved_org,
        )

    return job, lock, _run


def on_project_ingest_success(project_id: str, *, org_id: str | None = None):
    def _hook() -> None:
        from local_rag.index import operations as index_ops
        from local_rag.org.context import reset_active_org_id, set_active_org_id
        from local_rag.project_scope import project_runtime_scope
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        manifest = load_manifest(project_id)
        if manifest is None:
            return
        snapshot = RuntimeSnapshot.from_manifest(manifest)
        org_token = None
        if org_id:
            org_token = set_active_org_id(org_id)
        try:
            with project_runtime_scope(manifest, snapshot):
                index_ops.reset_store_binding()
                index_ops.reload_store()
            finalize_ingest_for_project(project_id)
            from api.services.ingest_reindex_flag import clear_reindex_required

            clear_reindex_required(project_id)
        finally:
            if org_token is not None:
                reset_active_org_id(org_token)

    return _hook


@router.post(
    "/{project_id}/ingest/upload",
    responses=merge_responses(RESPONSE_409),
)
async def upload_project_files(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    files: Annotated[List[UploadFile], File(...)],
):
    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    ns = _job_namespace(project_id)
    job, lock = job_store.namespace(ns)
    if ingest_job_is_running(ns, job, lock, org_id=org_id):
        raise HTTPException(status_code=409, detail="Ingestion already running for this project.")
    from local_rag.db.org_ingest_config_resolve import resolve_allowed_extensions
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    allowed_extensions = resolve_allowed_extensions(org_id) or SUPPORTED_EXTENSIONS
    uploads = project_uploads_dir(project_id)
    uploads.mkdir(parents=True, exist_ok=True)
    saved: list[str] = []
    rejected: list[str] = []
    for upload in files:
        safe_name, reject_reason = resolve_upload_name(
            upload.filename,
            allowed_extensions,
        )
        if reject_reason:
            rejected.append(reject_reason)
            continue
        dest = resolve_unique_dest(uploads, safe_name)
        from api.services.streaming_upload import write_upload_stream

        try:
            size = await write_upload_stream(upload, dest)
        except ValueError as exc:
            rejected.append(str(exc))
            continue
        if detail := upload_too_large_detail(size):
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=413, detail=detail)
        saved.append(dest.name)
    from local_rag.db.audit import audit_log

    audit_log(
        action="ingest_upload",
        org_id=org_id,
        resource_type="project",
        resource_id=project_id,
        metadata={"file_count": len(saved), "files": saved, "rejected": rejected},
    )
    return {
        "status": "ok",
        "files": saved,
        "rejected": rejected,
        "project_id": project_id,
    }


@router.get("/{project_id}/ingest/files", responses=merge_responses(RESPONSE_404))
def list_project_ingest_files(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
):
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    from local_rag.org.context import reset_active_org_id, set_active_org_id

    token = set_active_org_id(scope.org_id)
    try:
        return list_ingest_files(project_uploads_dir(project_id), project_id=project_id)
    finally:
        reset_active_org_id(token)


@router.post(
    "/{project_id}/ingest/start",
    responses=merge_responses(RESPONSE_400, RESPONSE_409, RESPONSE_503),
)
def start_project_ingest(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    req: StartRequest,
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    from api.ingest_hooks import HOOK_PROJECT
    from api.services.ingest_start import (
        IngestStartDispatchRequest,
        collect_staged_paths,
        dispatch_project_ingest_start,
        enforce_staged_start_limits,
        resolve_idempotent_start,
    )
    from local_rag.db.org_ingest_config_resolve import resolve_allowed_extensions
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    if req.clean_first:
        manifest = load_manifest(project_id)
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        snapshot = RuntimeSnapshot.from_manifest(manifest)
        assert_wipe_index_matches_org_storage(
            project_id,
            collection_name=snapshot.active_collection_name(),
            tenant=snapshot.active_tenant(),
            database=snapshot.active_database(),
        )
    prior = resolve_idempotent_start(
        org_id=org_id,
        project_id=project_id,
        idempotency_key=idempotency_key,
    )
    if prior is not None:
        return prior
    require_embedding_ready_for_ingest(project_id)
    ns = _job_namespace(project_id)
    job, lock = job_store.namespace(ns)
    uploads = project_uploads_dir(project_id)
    uploads.mkdir(parents=True, exist_ok=True)
    allowed = resolve_allowed_extensions(org_id) or SUPPORTED_EXTENSIONS
    staged = collect_staged_paths(uploads, allowed)
    if not staged and not req.clean_first:
        raise HTTPException(
            status_code=400,
            detail="No files are staged for ingestion. Upload files first.",
        )
    enforce_staged_start_limits(staged, org_id=org_id)
    correlation_id = getattr(request.state, "correlation_id", None) or log_request_id.get()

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
            on_success=on_project_ingest_success(project_id, org_id=org_id),
            project_id=project_id,
            phase=f"ingest:{project_id}",
            job_namespace=project_id,
            sweep_removed_sources=sweep_removed_sources,
            org_id=org_id,
            trace_id=correlation_id,
        )

    log.info(
        "Project ingest starting project_id=%s org=%s staged=%d clean_first=%s sweep=%s",
        project_id,
        org_id,
        len(staged),
        req.clean_first,
        req.sweep_removed_sources,
    )
    result = dispatch_project_ingest_start(
        IngestStartDispatchRequest(
            project_id=project_id,
            org_id=org_id,
            namespace=ns,
            job=job,
            lock=lock,
            staged_paths=staged,
            clean_first=req.clean_first,
            formats=req.formats,
            sweep_removed_sources=req.sweep_removed_sources,
            thread_target=_run,
            thread_args=(req.clean_first, req.formats, staged, req.sweep_removed_sources),
            idempotency_key=idempotency_key,
            success_hook=HOOK_PROJECT,
            correlation_id=correlation_id,
            webhook_url=req.webhook_url,
            run_after_utc=req.run_after_utc,
            priority=req.priority,
        ),
    )
    if result.get("status") == "error":
        log.error("Project ingest dispatch failed project_id=%s org=%s result=%s", project_id, org_id, result)
    from local_rag.db.audit import audit_log

    audit_log(
        action="ingest",
        org_id=org_id,
        resource_type="project",
        resource_id=project_id,
        metadata={
            "file_count": len(staged),
            "status": result.get("status", "started"),
            "clean_first": req.clean_first,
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
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    req: DryRunRequest,
):
    """Parse and diff staged files without writing to Chroma or BM25."""
    from local_rag.core.context import RAGContext
    from local_rag.db.org_ingest_config_resolve import resolve_allowed_extensions
    from local_rag.ingest.build_db import build_database
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    allowed_extensions = resolve_allowed_extensions(org_id) or SUPPORTED_EXTENSIONS
    uploads = project_uploads_dir(project_id)
    staged = [
        str(f) for f in sorted(uploads.rglob("*"))
        if f.is_file() and f.suffix.lower() in allowed_extensions
    ]
    if not staged and not req.clean_first:
        raise HTTPException(status_code=400, detail="No files are staged for ingestion.")
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    ctx = RAGContext.for_snapshot(snapshot, manifest.to_dict())
    org_token = set_active_org_id(org_id)
    try:
        with project_runtime_scope(manifest, snapshot):
            result = build_database(
                staged,
                clean_first=req.clean_first,
                formats=req.formats,
                ctx=ctx,
                sweep_removed_sources_flag=req.sweep_removed_sources,
                staging_roots=[uploads.resolve()],
                dry_run=True,
            )
    finally:
        reset_active_org_id(org_token)
    from local_rag.db.audit import audit_log

    audit_log(
        action="ingest_dry_run",
        org_id=org_id,
        resource_type="project",
        resource_id=project_id,
        metadata={
            "file_count": len(staged),
            "added": result.added,
            "deleted": result.deleted,
            "unchanged": result.unchanged,
            "clean_first": req.clean_first,
        },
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
    "/{project_id}/ingest/clean",
    responses=merge_responses(RESPONSE_409),
)
def clean_project_ingest(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
):
    """Wipe vector index, BM25 artifacts, and staging for this project."""
    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    assert_wipe_org_matches_validated_org(project_id, org_id)
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    ns = _job_namespace(project_id)
    job, lock = job_store.namespace(ns)
    if ingest_job_is_running(ns, job, lock, org_id=org_id):
        raise HTTPException(
            status_code=409,
            detail="Ingestion is running — wait for it to finish first.",
        )
    from local_rag.index import operations as index_ops
    from local_rag.index.wipe import wipe_vector_index
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.paths import active_project_root
    from local_rag.runtime_config.snapshot import RuntimeSnapshot
    from local_rag.vectorstore import bump_kb_revision_marker

    snapshot = RuntimeSnapshot.from_manifest(manifest)
    assert_wipe_index_matches_org_storage(
        project_id,
        collection_name=snapshot.active_collection_name(),
        tenant=snapshot.active_tenant(),
        database=snapshot.active_database(),
    )
    uploads = project_uploads_dir(project_id)
    with project_runtime_scope(manifest, snapshot):
        db_path = snapshot.active_vector_db_path(active_project_root())
        wipe_vector_index(
            uploads_dir=uploads,
            db_path=db_path,
            collection_name=snapshot.active_collection_name(),
            tenant=snapshot.active_tenant(),
            database=snapshot.active_database(),
            org_id=org_id,
        )
        bump_kb_revision_marker()
        index_ops.reset_store_binding()
        index_ops.reload_store()
    with lock:
        job.update(status="idle", logs=[], started_at=None, finished_at=None)
    from local_rag.db.audit import audit_log

    audit_log(
        action="ingest_clean",
        org_id=org_id,
        resource_type="project",
        resource_id=project_id,
        metadata={"status": "cleaned"},
    )
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    log.info("Project ingest clean done project_id=%s org=%s actor=%s", project_id, org_id, actor or "api-key")
    return {"status": "cleaned", "project_id": project_id}


@router.post("/{project_id}/ingest/reload", responses=merge_responses(RESPONSE_404))
def reload_project_vectorstore(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
):
    """Reload the vectorstore binding for the active project context."""
    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    from local_rag.db.audit import audit_log
    from local_rag.index import operations as index_ops
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    snapshot = RuntimeSnapshot.from_manifest(manifest)
    with project_runtime_scope(manifest, snapshot):
        ok = index_ops.reload_store()
        chunks = index_ops.get_chunk_count()
    if not ok:
        log.warning("Project vectorstore reload failed project_id=%s org=%s chunks=%d", project_id, org_id, chunks)
    audit_log(
        action="ingest_reload",
        org_id=org_id,
        resource_type="project",
        resource_id=project_id,
        metadata={"status": "ok" if ok else "error", "chunks": chunks},
    )
    return {
        "status": "ok" if ok else "error",
        "chunks": chunks,
        "project_id": project_id,
    }


@router.post(
    "/{project_id}/ingest/cancel",
    responses=merge_responses(RESPONSE_409),
)
def cancel_project_ingest(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
):
    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    from api.jobs.ingest_queue import request_ingest_cancel

    cancel_result = request_ingest_cancel(project_id, org_id=org_id)
    if cancel_result == "signal_failed":
        raise HTTPException(
            status_code=502,
            detail="Failed to deliver ingest cancel signal. Try again.",
        )
    if cancel_result == "not_active":
        raise HTTPException(
            status_code=409,
            detail="No ingest job is running for this project.",
        )
    from local_rag.db.audit import audit_log

    audit_log(
        action="ingest_cancel",
        org_id=org_id,
        resource_type="project",
        resource_id=project_id,
        metadata={"status": "cancelling"},
    )
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    log.info("Project ingest cancel requested project_id=%s org=%s actor=%s", project_id, org_id, actor or "api-key")
    return {"status": "cancelling", "project_id": project_id}


@router.post(
    "/{project_id}/ingest/pause",
    responses=merge_responses(RESPONSE_409),
)
def pause_project_ingest(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
):
    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    from api.jobs.ingest_checkpoints import request_ingest_pause

    if not request_ingest_pause(project_id, org_id=org_id):
        raise HTTPException(
            status_code=409,
            detail="No ingest job is running for this project.",
        )
    from local_rag.db.audit import audit_log

    audit_log(
        action="ingest_pause",
        org_id=org_id,
        resource_type="project",
        resource_id=project_id,
        metadata={"status": "pausing"},
    )
    return {"status": "pausing", "project_id": project_id}


@router.post(
    "/{project_id}/ingest/resume",
    responses=merge_responses(RESPONSE_404, RESPONSE_409),
)
def resume_project_ingest(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    job_id: str,
):
    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    from api.jobs.ingest_checkpoints import clear_ingest_checkpoint, clear_ingest_pause, load_ingest_checkpoint
    from api.services.ingest_start import IngestStartDispatchRequest, dispatch_project_ingest_start

    checkpoint = load_ingest_checkpoint(job_id)
    if checkpoint is None:
        raise HTTPException(status_code=404, detail="No resumable ingest checkpoint found.")
    if str(checkpoint.get("project_id") or "") != project_id:
        raise HTTPException(status_code=404, detail="Checkpoint does not match this project.")
    checkpoint_org = str(checkpoint.get("org_id") or "").strip()
    if not checkpoint_org or checkpoint_org != org_id:
        raise HTTPException(status_code=404, detail="Checkpoint does not match this organization.")
    remaining = list(checkpoint.get("remaining_paths") or [])
    if not remaining:
        raise HTTPException(status_code=409, detail="Checkpoint has no remaining files to ingest.")
    payload = dict(checkpoint.get("payload") or {})
    require_embedding_ready_for_ingest(project_id)
    if bool(payload.get("clean_first")):
        manifest = load_manifest(project_id)
        from local_rag.runtime_config.snapshot import RuntimeSnapshot

        snapshot = RuntimeSnapshot.from_manifest(manifest)
        assert_wipe_index_matches_org_storage(
            project_id,
            collection_name=snapshot.active_collection_name(),
            tenant=snapshot.active_tenant(),
            database=snapshot.active_database(),
        )
    ns = _job_namespace(project_id)
    job, lock = job_store.namespace(ns)

    def _run(clean_first, formats, paths, sweep_removed_sources) -> None:
        run_ingest_job_inprocess(
            job=job,
            lock=lock,
            staged_paths=paths,
            clean_first=clean_first,
            formats=formats,
            on_success=on_project_ingest_success(project_id, org_id=org_id),
            project_id=project_id,
            phase=f"ingest:{project_id}",
            job_namespace=project_id,
            sweep_removed_sources=sweep_removed_sources,
            org_id=org_id,
        )

    result = dispatch_project_ingest_start(
        IngestStartDispatchRequest(
            project_id=project_id,
            org_id=org_id,
            namespace=ns,
            job=job,
            lock=lock,
            staged_paths=remaining,
            clean_first=bool(payload.get("clean_first")),
            formats=payload.get("formats"),
            sweep_removed_sources=bool(payload.get("sweep_removed_sources")),
            thread_target=_run,
            thread_args=(
                bool(payload.get("clean_first")),
                payload.get("formats"),
                remaining,
                bool(payload.get("sweep_removed_sources")),
            ),
            idempotency_key=None,
            success_hook=str(payload.get("success_hook") or "project"),
            correlation_id=str(payload.get("correlation_id") or "") or None,
            webhook_url=payload.get("webhook_url"),
            priority=str(payload.get("priority") or "standard"),
        ),
    )
    clear_ingest_pause(project_id)
    clear_ingest_checkpoint(job_id)
    return {
        "status": result.get("status", "started"),
        "project_id": project_id,
        "file_count": len(remaining),
        "job_id": result.get("job_id"),
    }


@router.get("/{project_id}/ingest/job", responses=merge_responses(RESPONSE_404))
def project_ingest_job_status(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_reader)],
):
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND_DETAIL)
    job, lock = job_store.namespace(_job_namespace(project_id))
    return get_job_snapshot(_job_namespace(project_id), job, lock, org_id=scope.org_id)


@router.delete(
    "/{project_id}/ingest/files/{filename}",
    responses=merge_responses(RESPONSE_400, RESPONSE_404, RESPONSE_409, RESPONSE_503, RESPONSE_500),
)
def delete_project_ingest_file(
    project_id: str,
    scope: Annotated[ProjectOrgScope, Depends(require_project_org_scope_for_member)],
    filename: str,
):
    """Remove a staged upload before ingest, or drop an indexed document from the org index."""
    org_id = require_ingest_mutation_gates(project_id, scope.org_id)
    from api.services.ingest_file_delete import delete_ingest_file

    return delete_ingest_file(project_id=project_id, filename=filename, org_id=org_id)
