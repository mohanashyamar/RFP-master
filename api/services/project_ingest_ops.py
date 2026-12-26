"""Service operations for project ingest dry-run, clean, reload, and upload staging limits."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import HTTPException

from api.deps.ingest_guards import assert_wipe_index_matches_org_storage
from local_rag.logger import log
from local_rag.security.request_principal import get_request_principal


def existing_staged_bytes(uploads: Path) -> int:
    """Sum bytes of currently staged user uploads (excluding connector subtrees)."""
    if not uploads.is_dir():
        return 0
    connectors_dir = (uploads / "connectors").resolve()
    total = 0
    for path in uploads.rglob("*"):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.resolve().is_relative_to(connectors_dir):
            continue
        try:
            total += path.stat().st_size
        except OSError:
            continue
    return total


def run_project_dry_run(
    *,
    project_id: str,
    org_id: str,
    manifest: Any,
    uploads: Path,
    clean_first: bool,
    formats: list[str] | None,
    sweep_removed_sources: bool,
) -> dict[str, Any]:
    from api.services.ingest_start import collect_staged_paths
    from local_rag.core.context import RAGContext
    from local_rag.db.audit import audit_log
    from local_rag.db.org_ingest_config_resolve import resolve_allowed_extensions
    from local_rag.ingest.build_db import build_database
    from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    allowed_extensions = resolve_allowed_extensions(org_id) or SUPPORTED_EXTENSIONS
    staged = collect_staged_paths(uploads, allowed_extensions)
    if not staged and not clean_first:
        raise HTTPException(status_code=400, detail="No files are staged for ingestion.")
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    ctx = RAGContext.for_snapshot(snapshot, manifest.to_dict())
    org_token = set_active_org_id(org_id)
    try:
        with project_runtime_scope(manifest, snapshot):
            result = build_database(
                staged,
                clean_first=clean_first,
                formats=formats,
                ctx=ctx,
                sweep_removed_sources_flag=sweep_removed_sources,
                staging_roots=[uploads.resolve()],
                dry_run=True,
            )
    finally:
        reset_active_org_id(org_token)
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
            "clean_first": clean_first,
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


def run_project_clean(
    *,
    project_id: str,
    org_id: str,
    manifest: Any,
    uploads: Path,
    job: dict,
    lock,
) -> dict[str, Any]:
    from local_rag.db.audit import audit_log
    from local_rag.db.ingest_document_store import soft_delete_all_for_project
    from local_rag.index import operations as index_ops
    from local_rag.index.wipe import wipe_vector_index
    from local_rag.org.context import reset_active_org_id, set_active_org_id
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
    org_token = set_active_org_id(org_id)
    try:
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
            soft_delete_all_for_project(org_id, project_id)
            bump_kb_revision_marker()
            index_ops.reset_store_binding()
            index_ops.reload_store()
    finally:
        reset_active_org_id(org_token)
    with lock:
        job.update(status="idle", logs=[], started_at=None, finished_at=None)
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


def run_project_reload(
    *,
    project_id: str,
    org_id: str,
    manifest: Any,
) -> dict[str, Any]:
    from local_rag.db.audit import audit_log
    from local_rag.index import operations as index_ops
    from local_rag.org.context import reset_active_org_id, set_active_org_id
    from local_rag.project_scope import project_runtime_scope
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    snapshot = RuntimeSnapshot.from_manifest(manifest)
    org_token = set_active_org_id(org_id)
    try:
        with project_runtime_scope(manifest, snapshot):
            ok = index_ops.reload_store()
            chunks = index_ops.get_chunk_count()
    finally:
        reset_active_org_id(org_token)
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
